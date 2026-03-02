"""Main orchestrator — ties all modules together into the processing pipeline."""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

from reddit_moderator.ai_providers.base import BaseAIProvider
from reddit_moderator.ai_providers.factory import create_ai_provider
from reddit_moderator.audit import AuditStore
from reddit_moderator.config import AppConfig
from reddit_moderator.decision_engine import DecisionEngine
from reddit_moderator.enforcement import Enforcer
from reddit_moderator.logger import get_logger
from reddit_moderator.media_handler import extract_media
from reddit_moderator.models.schemas import (
    AuditRecord,
    ModerationResult,
    ModerationVerdict,
    SubmissionData,
)
from reddit_moderator.pre_filter import PreFilter
from reddit_moderator.rate_limiter import AsyncRateLimiter
from reddit_moderator.reddit_client import RedditClient

log = get_logger(__name__)


class Orchestrator:
    """Runs the full moderation pipeline: stream → filter → scan → decide → enforce → audit."""

    def __init__(self, config: AppConfig) -> None:
        self._config = config
        self._reddit = RedditClient(config)
        self._pre_filter = PreFilter(config)
        self._decision = DecisionEngine(config)
        self._enforcer = Enforcer(config, self._reddit)
        self._audit = AuditStore(config.logging.audit_db_path)
        self._ai: BaseAIProvider = create_ai_provider(config)
        self._ai_limiter = AsyncRateLimiter(
            max_calls=config.rate_limiting.ai_calls_per_minute,
            period=60.0,
        )
        self._http = httpx.AsyncClient(timeout=30, follow_redirects=True)
        self._shutdown = asyncio.Event()

    # ── Lifecycle ──────────────────────────────────────────────────────

    async def start(self) -> None:
        log.info("orchestrator.starting")
        await self._audit.initialize()
        await self._reddit.connect()
        log.info("orchestrator.ready", provider=self._ai.name)

        try:
            await self._run_stream()
        except asyncio.CancelledError:
            log.info("orchestrator.cancelled")
        finally:
            await self.shutdown()

    async def shutdown(self) -> None:
        self._shutdown.set()
        log.info("orchestrator.shutting_down")
        await self._ai.close()
        await self._reddit.close()
        await self._audit.close()
        await self._http.aclose()
        log.info("orchestrator.stopped")

    # ── Main loop ─────────────────────────────────────────────────────

    async def _run_stream(self) -> None:
        async for submission in self._reddit.stream_submissions():
            if self._shutdown.is_set():
                break
            asyncio.create_task(self._process_submission(submission))

    async def _process_submission(self, submission: SubmissionData) -> None:
        start = time.monotonic()
        log.info(
            "pipeline.start",
            post_id=submission.post_id,
            author=submission.author,
            title=submission.title[:80],
        )

        try:
            # 1. Duplicate check
            if await self._audit.is_already_processed(submission.post_id):
                log.debug("pipeline.skip_duplicate", post_id=submission.post_id)
                return

            # 2. Pre-filter
            skip_reason = self._pre_filter.should_skip(submission)
            if skip_reason is not None:
                log.info("pipeline.filtered", post_id=submission.post_id, reason=skip_reason.value)
                await self._record_audit(
                    submission, verdict=ModerationVerdict.ALLOW,
                    action=f"skipped:{skip_reason.value}",
                    elapsed_ms=(time.monotonic() - start) * 1000,
                )
                return

            # 3. Extract media
            media_items = await extract_media(submission, self._http)
            if not media_items:
                log.info("pipeline.no_media_extracted", post_id=submission.post_id)
                await self._record_audit(
                    submission, verdict=ModerationVerdict.ALLOW,
                    action="skipped:no_media_extracted",
                    elapsed_ms=(time.monotonic() - start) * 1000,
                )
                return

            submission.media_items = media_items

            # 4. AI moderation (with rate limiting + retries)
            results: list[ModerationResult] = []
            for item in media_items:
                await self._ai_limiter.acquire()
                result = await self._analyze_with_retry(item.url)
                results.append(result)

            # 5. Decision
            verdict, flagged = self._decision.evaluate_multiple(results)

            # 6. Enforcement
            scores_summary = {
                r.media_url: {s.category.value: s.likelihood.value for s in r.scores}
                for r in results
            }
            action = await self._enforcer.enforce(submission, verdict, flagged, scores_summary)

            # 7. Audit
            elapsed_ms = (time.monotonic() - start) * 1000
            await self._record_audit(
                submission,
                verdict=verdict,
                action=action,
                elapsed_ms=elapsed_ms,
                provider=self._ai.name,
                scores=scores_summary,
                media_url=media_items[0].url if media_items else "",
            )

            log.info(
                "pipeline.complete",
                post_id=submission.post_id,
                verdict=verdict.value,
                action=action,
                elapsed_ms=round(elapsed_ms, 1),
            )

        except Exception as exc:
            elapsed_ms = (time.monotonic() - start) * 1000
            log.error("pipeline.error", post_id=submission.post_id, error=str(exc), exc_info=True)
            await self._record_audit(
                submission, verdict=ModerationVerdict.ALLOW,
                action="error", error=str(exc),
                elapsed_ms=elapsed_ms,
            )

    # ── Helpers ────────────────────────────────────────────────────────

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        retry=retry_if_exception_type((httpx.HTTPError, TimeoutError, ConnectionError)),
        reraise=True,
    )
    async def _analyze_with_retry(self, image_url: str) -> ModerationResult:
        return await self._ai.analyze_image(image_url)

    async def _record_audit(
        self,
        submission: SubmissionData,
        *,
        verdict: ModerationVerdict,
        action: str,
        elapsed_ms: float,
        provider: str = "",
        scores: dict | None = None,
        media_url: str = "",
        error: str | None = None,
    ) -> None:
        record = AuditRecord(
            post_id=submission.post_id,
            author=submission.author,
            subreddit=submission.subreddit,
            timestamp=datetime.now(timezone.utc),
            media_url=media_url,
            ai_provider=provider,
            ai_scores=scores or {},
            verdict=verdict,
            action_taken=action,
            error=error,
            processing_time_ms=elapsed_ms,
        )
        await self._audit.log_record(record)

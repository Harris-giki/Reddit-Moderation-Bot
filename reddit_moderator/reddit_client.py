"""Reddit API client — streams new submissions with persistence."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import AsyncIterator

import asyncpraw  # type: ignore[import-untyped]
import asyncpraw.models  # type: ignore[import-untyped]

from reddit_moderator.config import AppConfig
from reddit_moderator.logger import get_logger
from reddit_moderator.models.schemas import SubmissionData

log = get_logger(__name__)


class PersistenceStore:
    """Tracks the last-seen submission ID so restarts don't re-process."""

    def __init__(self, state_file: str) -> None:
        self._path = Path(state_file)
        self._path.parent.mkdir(parents=True, exist_ok=True)

    def load_last_seen(self) -> str | None:
        if not self._path.exists():
            return None
        try:
            data = json.loads(self._path.read_text())
            return data.get("last_seen_id")
        except (json.JSONDecodeError, OSError):
            return None

    def save_last_seen(self, post_id: str) -> None:
        self._path.write_text(json.dumps({"last_seen_id": post_id}))


class RedditClient:
    """Async Reddit client that streams new submissions."""

    def __init__(self, config: AppConfig) -> None:
        self._config = config
        self._reddit: asyncpraw.Reddit | None = None
        self._persistence = PersistenceStore(config.persistence.state_file)

    async def connect(self) -> None:
        rc = self._config.reddit
        self._reddit = asyncpraw.Reddit(
            client_id=rc.client_id,
            client_secret=rc.client_secret,
            username=rc.username,
            password=rc.password,
            user_agent=rc.user_agent,
        )
        log.info("reddit.connected", subreddit=rc.subreddit)

    async def close(self) -> None:
        if self._reddit:
            await self._reddit.close()

    def _submission_to_data(self, submission: asyncpraw.models.Submission) -> SubmissionData:
        return SubmissionData(
            post_id=submission.id,
            subreddit=str(submission.subreddit),
            author=str(submission.author) if submission.author else "[deleted]",
            title=submission.title,
            url=submission.url,
            selftext=submission.selftext or "",
            created_utc=submission.created_utc,
            is_self=submission.is_self,
            domain=submission.domain,
            permalink=f"https://reddit.com{submission.permalink}",
            over_18=submission.over_18,
        )

    async def stream_submissions(self) -> AsyncIterator[SubmissionData]:
        """Yield new submissions, resuming from last-seen ID after restarts."""
        assert self._reddit is not None, "Call connect() first"

        subreddit = await self._reddit.subreddit(self._config.reddit.subreddit)
        last_seen = self._persistence.load_last_seen()

        if last_seen:
            log.info("reddit.resuming", last_seen_id=last_seen)

        seen_ids: set[str] = set()

        # Phase 1: Catch-up — fetch recent posts and yield any after last_seen
        async for submission in subreddit.new(limit=self._config.reddit.initial_fetch_limit):
            if submission.id in seen_ids:
                continue
            seen_ids.add(submission.id)

            if last_seen and submission.id == last_seen:
                break

            data = self._submission_to_data(submission)
            self._persistence.save_last_seen(data.post_id)
            yield data

        # Phase 2: Continuous stream
        log.info("reddit.streaming", subreddit=self._config.reddit.subreddit)
        async for submission in subreddit.stream.submissions(skip_existing=True, pause_after=-1):
            if submission is None:
                await asyncio.sleep(self._config.reddit.poll_interval)
                continue

            if submission.id in seen_ids:
                continue
            seen_ids.add(submission.id)

            # Prevent unbounded memory growth
            if len(seen_ids) > 10_000:
                seen_ids = set(list(seen_ids)[-5_000:])

            data = self._submission_to_data(submission)
            self._persistence.save_last_seen(data.post_id)
            yield data

    async def remove_submission(self, post_id: str) -> None:
        assert self._reddit is not None
        submission = await self._reddit.submission(id=post_id)
        await submission.mod.remove()
        log.info("reddit.removed", post_id=post_id)

    async def lock_submission(self, post_id: str) -> None:
        assert self._reddit is not None
        submission = await self._reddit.submission(id=post_id)
        await submission.mod.lock()
        log.info("reddit.locked", post_id=post_id)

    async def leave_comment(self, post_id: str, body: str) -> None:
        assert self._reddit is not None
        submission = await self._reddit.submission(id=post_id)
        comment = await submission.reply(body)
        await comment.mod.distinguish(sticky=True)
        log.info("reddit.commented", post_id=post_id)

    async def send_modmail(self, subreddit: str, subject: str, body: str) -> None:
        assert self._reddit is not None
        sub = await self._reddit.subreddit(subreddit)
        await sub.message(subject, body)
        log.info("reddit.modmail_sent", subreddit=subreddit)

    async def send_user_message(self, username: str, subject: str, body: str) -> None:
        assert self._reddit is not None
        redditor = await self._reddit.redditor(username)
        await redditor.message(subject=subject, message=body)
        log.info("reddit.user_message_sent", username=username)

    async def report_to_mod_queue(self, post_id: str, reason: str) -> None:
        assert self._reddit is not None
        submission = await self._reddit.submission(id=post_id)
        await submission.report(reason)
        log.info("reddit.reported", post_id=post_id)

"""Decision engine — maps AI scores to moderation verdicts using configurable thresholds."""

from __future__ import annotations

from reddit_moderator.config import AppConfig, ThresholdConfig
from reddit_moderator.logger import get_logger
from reddit_moderator.models.schemas import (
    ModerationResult,
    ModerationVerdict,
    SafetyScore,
)

log = get_logger(__name__)

_DEFAULT_THRESHOLD = ThresholdConfig(remove_threshold=5, queue_threshold=4)


class DecisionEngine:
    """Evaluates AI moderation results against configurable thresholds.

    For each safety category, if the numeric score meets or exceeds
    ``remove_threshold`` the post is removed. If it meets or exceeds
    ``queue_threshold`` (but is below remove), it goes to the mod queue.
    Otherwise the post is allowed.

    The worst (most severe) verdict across all categories wins.
    """

    def __init__(self, config: AppConfig) -> None:
        self._thresholds = config.decision.thresholds

    def _get_threshold(self, category_name: str) -> ThresholdConfig:
        return self._thresholds.get(category_name, _DEFAULT_THRESHOLD)

    def evaluate(self, result: ModerationResult) -> tuple[ModerationVerdict, list[str]]:
        """Return (verdict, list_of_flagged_category_names)."""
        if result.error:
            log.warning("decision.ai_error_passthrough", error=result.error)
            return ModerationVerdict.ALLOW, []

        worst = ModerationVerdict.ALLOW
        flagged: list[str] = []

        for score in result.scores:
            cat_name = score.category.value
            threshold = self._get_threshold(cat_name)
            level = score.numeric_level

            if level >= threshold.remove_threshold:
                flagged.append(f"{cat_name}={score.likelihood.value}")
                worst = ModerationVerdict.REMOVE
            elif level >= threshold.queue_threshold:
                flagged.append(f"{cat_name}={score.likelihood.value}")
                if worst != ModerationVerdict.REMOVE:
                    worst = ModerationVerdict.QUEUE

        log.info(
            "decision.evaluated",
            media_url=result.media_url,
            verdict=worst.value,
            flagged=flagged,
        )
        return worst, flagged

    def evaluate_multiple(self, results: list[ModerationResult]) -> tuple[ModerationVerdict, list[str]]:
        """Evaluate multiple results (e.g. from a gallery) and return the worst verdict."""
        overall_verdict = ModerationVerdict.ALLOW
        all_flagged: list[str] = []

        for result in results:
            verdict, flagged = self.evaluate(result)
            all_flagged.extend(flagged)
            if verdict == ModerationVerdict.REMOVE:
                overall_verdict = ModerationVerdict.REMOVE
            elif verdict == ModerationVerdict.QUEUE and overall_verdict != ModerationVerdict.REMOVE:
                overall_verdict = ModerationVerdict.QUEUE

        return overall_verdict, all_flagged

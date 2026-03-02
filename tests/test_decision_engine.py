"""Tests for the decision engine."""

import pytest

from reddit_moderator.config import AppConfig, DecisionConfig, ThresholdConfig
from reddit_moderator.decision_engine import DecisionEngine
from reddit_moderator.models.schemas import (
    Likelihood,
    ModerationResult,
    ModerationVerdict,
    SafetyCategory,
    SafetyScore,
)


def _engine(thresholds: dict[str, ThresholdConfig] | None = None) -> DecisionEngine:
    config = AppConfig(decision=DecisionConfig(thresholds=thresholds or {}))
    return DecisionEngine(config)


def _result(scores: list[SafetyScore], error: str | None = None) -> ModerationResult:
    return ModerationResult(provider="test", media_url="http://example.com/img.jpg", scores=scores, error=error)


class TestDecisionEngine:
    def test_allow_when_all_low(self):
        engine = _engine()
        result = _result([
            SafetyScore(category=SafetyCategory.ADULT, likelihood=Likelihood.VERY_UNLIKELY),
            SafetyScore(category=SafetyCategory.VIOLENCE, likelihood=Likelihood.UNLIKELY),
        ])
        verdict, flagged = engine.evaluate(result)
        assert verdict == ModerationVerdict.ALLOW
        assert flagged == []

    def test_remove_on_very_likely(self):
        engine = _engine({"adult": ThresholdConfig(remove_threshold=5, queue_threshold=4)})
        result = _result([
            SafetyScore(category=SafetyCategory.ADULT, likelihood=Likelihood.VERY_LIKELY),
        ])
        verdict, flagged = engine.evaluate(result)
        assert verdict == ModerationVerdict.REMOVE
        assert len(flagged) == 1

    def test_queue_on_likely(self):
        engine = _engine({"adult": ThresholdConfig(remove_threshold=5, queue_threshold=4)})
        result = _result([
            SafetyScore(category=SafetyCategory.ADULT, likelihood=Likelihood.LIKELY),
        ])
        verdict, flagged = engine.evaluate(result)
        assert verdict == ModerationVerdict.QUEUE

    def test_remove_wins_over_queue(self):
        engine = _engine({
            "adult": ThresholdConfig(remove_threshold=5, queue_threshold=4),
            "violence": ThresholdConfig(remove_threshold=5, queue_threshold=4),
        })
        result = _result([
            SafetyScore(category=SafetyCategory.ADULT, likelihood=Likelihood.VERY_LIKELY),
            SafetyScore(category=SafetyCategory.VIOLENCE, likelihood=Likelihood.LIKELY),
        ])
        verdict, flagged = engine.evaluate(result)
        assert verdict == ModerationVerdict.REMOVE
        assert len(flagged) == 2

    def test_error_result_allows(self):
        engine = _engine()
        result = _result([], error="API timeout")
        verdict, _ = engine.evaluate(result)
        assert verdict == ModerationVerdict.ALLOW

    def test_evaluate_multiple_worst_wins(self):
        engine = _engine({"adult": ThresholdConfig(remove_threshold=5, queue_threshold=4)})
        r1 = _result([SafetyScore(category=SafetyCategory.ADULT, likelihood=Likelihood.UNLIKELY)])
        r2 = _result([SafetyScore(category=SafetyCategory.ADULT, likelihood=Likelihood.VERY_LIKELY)])
        verdict, _ = engine.evaluate_multiple([r1, r2])
        assert verdict == ModerationVerdict.REMOVE

"""Data models for the moderation pipeline."""

from __future__ import annotations

import enum
from datetime import datetime, timezone
from typing import Optional

from pydantic import BaseModel, Field


class ModerationVerdict(str, enum.Enum):
    REMOVE = "remove"
    QUEUE = "queue"
    ALLOW = "allow"


class SafetyCategory(str, enum.Enum):
    ADULT = "adult"
    SEXUAL = "sexual"
    SUGGESTIVE = "suggestive"
    VIOLENCE = "violence"
    GORE = "gore"
    DRUGS = "drugs"
    HATE = "hate"
    SELF_HARM = "self_harm"
    SPAM = "spam"


class Likelihood(str, enum.Enum):
    UNKNOWN = "UNKNOWN"
    VERY_UNLIKELY = "VERY_UNLIKELY"
    UNLIKELY = "UNLIKELY"
    POSSIBLE = "POSSIBLE"
    LIKELY = "LIKELY"
    VERY_LIKELY = "VERY_LIKELY"


LIKELIHOOD_NUMERIC = {
    Likelihood.UNKNOWN: 0,
    Likelihood.VERY_UNLIKELY: 1,
    Likelihood.UNLIKELY: 2,
    Likelihood.POSSIBLE: 3,
    Likelihood.LIKELY: 4,
    Likelihood.VERY_LIKELY: 5,
}


class MediaType(str, enum.Enum):
    IMAGE = "image"
    VIDEO = "video"
    GIF = "gif"
    GALLERY = "gallery"
    UNKNOWN = "unknown"


class MediaItem(BaseModel):
    url: str
    media_type: MediaType = MediaType.IMAGE
    thumbnail_url: Optional[str] = None
    is_nsfw_domain: bool = False


class SubmissionData(BaseModel):
    post_id: str
    subreddit: str
    author: str
    title: str
    url: str
    selftext: str = ""
    created_utc: float
    is_self: bool = False
    domain: str = ""
    permalink: str = ""
    media_items: list[MediaItem] = Field(default_factory=list)
    over_18: bool = False


class SafetyScore(BaseModel):
    category: SafetyCategory
    likelihood: Likelihood
    confidence: float = 0.0

    @property
    def numeric_level(self) -> int:
        return LIKELIHOOD_NUMERIC.get(self.likelihood, 0)


class ModerationResult(BaseModel):
    provider: str
    media_url: str
    scores: list[SafetyScore] = Field(default_factory=list)
    raw_response: Optional[dict] = None
    error: Optional[str] = None

    @property
    def max_severity(self) -> int:
        if not self.scores:
            return 0
        return max(s.numeric_level for s in self.scores)


class AuditRecord(BaseModel):
    post_id: str
    author: str
    subreddit: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    media_url: str = ""
    ai_provider: str = ""
    ai_scores: dict = Field(default_factory=dict)
    verdict: ModerationVerdict = ModerationVerdict.ALLOW
    action_taken: str = ""
    error: Optional[str] = None
    processing_time_ms: float = 0.0


class SkipReason(str, enum.Enum):
    TEXT_ONLY = "text_only"
    WHITELISTED_USER = "whitelisted_user"
    UNSUPPORTED_DOMAIN = "unsupported_domain"
    NO_MEDIA = "no_media"
    ALREADY_PROCESSED = "already_processed"

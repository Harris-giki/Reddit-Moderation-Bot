"""Pre-filtering — skip posts that don't need AI moderation."""

from __future__ import annotations

from reddit_moderator.config import AppConfig
from reddit_moderator.logger import get_logger
from reddit_moderator.models.schemas import SkipReason, SubmissionData

log = get_logger(__name__)


class PreFilter:
    """Decides whether a submission should be sent to the AI pipeline."""

    def __init__(self, config: AppConfig) -> None:
        self._whitelisted = {u.lower() for u in config.filtering.whitelisted_users}
        self._blocked_domains = {d.lower() for d in config.filtering.blocked_domains}
        self._known_media = {d.lower() for d in config.filtering.known_media_domains}
        self._allowed_media = {d.lower() for d in config.filtering.allowed_media_domains}

    def should_skip(self, submission: SubmissionData) -> SkipReason | None:
        """Return a SkipReason if the post should be skipped, else None."""
        if submission.is_self and not submission.url:
            log.debug("filter.skip", post_id=submission.post_id, reason="text_only")
            return SkipReason.TEXT_ONLY

        if submission.author.lower() in self._whitelisted:
            log.debug("filter.skip", post_id=submission.post_id, reason="whitelisted_user")
            return SkipReason.WHITELISTED_USER

        if submission.domain.lower() in self._blocked_domains:
            log.debug("filter.skip", post_id=submission.post_id, reason="unsupported_domain")
            return SkipReason.UNSUPPORTED_DOMAIN

        if not self._has_potential_media(submission):
            log.debug("filter.skip", post_id=submission.post_id, reason="no_media")
            return SkipReason.NO_MEDIA

        return None

    def _has_potential_media(self, submission: SubmissionData) -> bool:
        """Heuristic: does this submission likely contain an image or video?"""
        url = submission.url.lower()

        media_extensions = (".jpg", ".jpeg", ".png", ".gif", ".gifv", ".webp", ".mp4", ".webm")
        if any(url.endswith(ext) for ext in media_extensions):
            return True

        domain = submission.domain.lower()
        if domain in self._known_media:
            return True

        if self._allowed_media and domain not in self._allowed_media:
            return False

        if "gallery" in url or "/gallery/" in submission.permalink:
            return True

        if submission.over_18 and not submission.is_self:
            return True

        return False

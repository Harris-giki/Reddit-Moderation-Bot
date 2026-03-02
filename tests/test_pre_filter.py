"""Tests for the pre-filtering module."""

import pytest

from reddit_moderator.config import AppConfig
from reddit_moderator.models.schemas import SkipReason, SubmissionData
from reddit_moderator.pre_filter import PreFilter


def _make_config(**overrides) -> AppConfig:
    return AppConfig(**overrides)


def _make_submission(**kwargs) -> SubmissionData:
    defaults = dict(
        post_id="abc123",
        subreddit="test",
        author="someuser",
        title="Test post",
        url="https://i.redd.it/test.jpg",
        created_utc=1700000000.0,
        is_self=False,
        domain="i.redd.it",
        permalink="/r/test/comments/abc123/test_post/",
    )
    defaults.update(kwargs)
    return SubmissionData(**defaults)


class TestPreFilter:
    def test_allows_image_post(self):
        pf = PreFilter(_make_config())
        sub = _make_submission()
        assert pf.should_skip(sub) is None

    def test_skips_text_post(self):
        pf = PreFilter(_make_config())
        sub = _make_submission(is_self=True, url="", domain="self.test")
        assert pf.should_skip(sub) == SkipReason.TEXT_ONLY

    def test_skips_whitelisted_user(self):
        pf = PreFilter(_make_config())
        sub = _make_submission(author="AutoModerator")
        assert pf.should_skip(sub) == SkipReason.WHITELISTED_USER

    def test_skips_blocked_domain(self):
        pf = PreFilter(_make_config())
        sub = _make_submission(domain="self", is_self=False, url="https://self.example.com")
        assert pf.should_skip(sub) == SkipReason.UNSUPPORTED_DOMAIN

    def test_skips_no_media(self):
        pf = PreFilter(_make_config())
        sub = _make_submission(url="https://example.com/article", domain="example.com")
        assert pf.should_skip(sub) == SkipReason.NO_MEDIA

    def test_allows_video_domain(self):
        pf = PreFilter(_make_config())
        sub = _make_submission(url="https://v.redd.it/something", domain="v.redd.it")
        assert pf.should_skip(sub) is None

    def test_allows_gallery(self):
        pf = PreFilter(_make_config())
        sub = _make_submission(
            url="https://www.reddit.com/gallery/abc123",
            domain="reddit.com",
            permalink="/r/test/comments/abc123/gallery/",
        )
        assert pf.should_skip(sub) is None

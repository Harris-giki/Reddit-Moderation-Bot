"""Tests for media URL extraction."""

import pytest
import httpx

from reddit_moderator.media_handler import extract_media, _detect_media_type
from reddit_moderator.models.schemas import MediaType, SubmissionData


def _sub(**kwargs) -> SubmissionData:
    defaults = dict(
        post_id="abc123",
        subreddit="test",
        author="user",
        title="Test",
        url="https://i.redd.it/photo.jpg",
        created_utc=1700000000.0,
        is_self=False,
        domain="i.redd.it",
        permalink="/r/test/comments/abc123/test/",
    )
    defaults.update(kwargs)
    return SubmissionData(**defaults)


class TestDetectMediaType:
    def test_jpg(self):
        assert _detect_media_type("https://i.redd.it/abc.jpg") == MediaType.IMAGE

    def test_png(self):
        assert _detect_media_type("https://i.redd.it/abc.png") == MediaType.IMAGE

    def test_gif(self):
        assert _detect_media_type("https://i.imgur.com/abc.gif") == MediaType.GIF

    def test_mp4(self):
        assert _detect_media_type("https://v.redd.it/abc.mp4") == MediaType.VIDEO

    def test_vreddit_domain(self):
        assert _detect_media_type("https://v.redd.it/something") == MediaType.VIDEO

    def test_unknown(self):
        assert _detect_media_type("https://example.com/page") == MediaType.UNKNOWN


@pytest.mark.asyncio
async def test_extract_direct_image():
    sub = _sub(url="https://i.redd.it/test.jpg", domain="i.redd.it")
    async with httpx.AsyncClient() as client:
        items = await extract_media(sub, client)
    assert len(items) == 1
    assert items[0].media_type == MediaType.IMAGE


@pytest.mark.asyncio
async def test_extract_video_thumbnail():
    sub = _sub(url="https://v.redd.it/abc123", domain="v.redd.it")
    async with httpx.AsyncClient() as client:
        items = await extract_media(sub, client)
    assert len(items) == 1
    assert items[0].media_type == MediaType.IMAGE


@pytest.mark.asyncio
async def test_extract_preview():
    sub = _sub(url="https://preview.redd.it/abc.jpg?auto=webp&amp;s=abc", domain="preview.redd.it")
    async with httpx.AsyncClient() as client:
        items = await extract_media(sub, client)
    assert len(items) == 1
    assert "&amp;" not in items[0].url


@pytest.mark.asyncio
async def test_no_media_for_article():
    sub = _sub(url="https://example.com/article", domain="example.com")
    async with httpx.AsyncClient() as client:
        items = await extract_media(sub, client)
    assert len(items) == 0

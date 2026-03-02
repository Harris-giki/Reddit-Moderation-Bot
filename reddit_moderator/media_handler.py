"""Media handler — extracts image/video URLs from Reddit submissions."""

from __future__ import annotations

import re
from urllib.parse import urlparse

import httpx

from reddit_moderator.logger import get_logger
from reddit_moderator.models.schemas import MediaItem, MediaType, SubmissionData

log = get_logger(__name__)

_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tiff"}
_VIDEO_EXTENSIONS = {".mp4", ".webm", ".mov", ".avi"}
_GIF_EXTENSIONS = {".gif", ".gifv"}

_REDDIT_GALLERY_PATTERN = re.compile(r"https?://www\.reddit\.com/gallery/(\w+)")
_IMGUR_ALBUM_PATTERN = re.compile(r"https?://(m\.)?imgur\.com/(a|gallery)/(\w+)")


def _detect_media_type(url: str) -> MediaType:
    parsed = urlparse(url)
    path = parsed.path.lower()
    ext = "." + path.rsplit(".", 1)[-1] if "." in path else ""

    if ext in _GIF_EXTENSIONS:
        return MediaType.GIF
    if ext in _VIDEO_EXTENSIONS:
        return MediaType.VIDEO
    if ext in _IMAGE_EXTENSIONS:
        return MediaType.IMAGE
    if "v.redd.it" in parsed.netloc:
        return MediaType.VIDEO
    if "i.redd.it" in parsed.netloc or "i.imgur.com" in parsed.netloc:
        return MediaType.IMAGE
    return MediaType.UNKNOWN


async def _try_resolve_reddit_gallery(post_url: str, http_client: httpx.AsyncClient) -> list[MediaItem]:
    """Attempt to resolve a Reddit gallery into individual image URLs."""
    items: list[MediaItem] = []
    try:
        json_url = post_url.rstrip("/") + ".json"
        resp = await http_client.get(json_url, headers={"User-Agent": "RedditAIModerator/1.0"})
        if resp.status_code != 200:
            return items

        data = resp.json()
        if isinstance(data, list) and data:
            post_data = data[0]["data"]["children"][0]["data"]
            gallery_data = post_data.get("gallery_data", {})
            media_metadata = post_data.get("media_metadata", {})

            for item in gallery_data.get("items", []):
                media_id = item.get("media_id", "")
                meta = media_metadata.get(media_id, {})
                if meta.get("status") == "valid":
                    source = meta.get("s", {})
                    img_url = source.get("u") or source.get("gif") or ""
                    img_url = img_url.replace("&amp;", "&")
                    if img_url:
                        items.append(MediaItem(
                            url=img_url,
                            media_type=MediaType.GIF if source.get("gif") else MediaType.IMAGE,
                        ))
    except Exception as exc:
        log.warning("media.gallery_resolve_failed", url=post_url, error=str(exc))
    return items


def _extract_reddit_video_thumbnail(submission: SubmissionData) -> MediaItem | None:
    """For v.redd.it videos, use the post thumbnail as a proxy for AI scanning."""
    if "v.redd.it" in submission.url:
        thumb = f"https://i.redd.it/{submission.post_id}.jpg"
        return MediaItem(
            url=thumb,
            media_type=MediaType.IMAGE,
            thumbnail_url=thumb,
        )
    return None


async def extract_media(submission: SubmissionData, http_client: httpx.AsyncClient) -> list[MediaItem]:
    """Extract all scannable media URLs from a submission."""
    items: list[MediaItem] = []
    url = submission.url

    url = url.replace("&amp;", "&")

    # 1. Direct image/video link
    mtype = _detect_media_type(url)
    if mtype in (MediaType.IMAGE, MediaType.GIF):
        items.append(MediaItem(url=url, media_type=mtype))
        return items

    # 2. Reddit video — extract thumbnail for image-based AI
    if mtype == MediaType.VIDEO or "v.redd.it" in url:
        thumb = _extract_reddit_video_thumbnail(submission)
        if thumb:
            items.append(thumb)
        return items

    # 3. Reddit gallery
    if "reddit.com/gallery/" in url or _REDDIT_GALLERY_PATTERN.match(url):
        gallery_items = await _try_resolve_reddit_gallery(url, http_client)
        if gallery_items:
            items.extend(gallery_items)
            return items

    # 4. Imgur album/gallery — just use the thumbnail for now
    if _IMGUR_ALBUM_PATTERN.match(url):
        items.append(MediaItem(url=url, media_type=MediaType.IMAGE))
        return items

    # 5. preview.redd.it URLs (already direct images)
    if "preview.redd.it" in url:
        clean = url.replace("&amp;", "&")
        items.append(MediaItem(url=clean, media_type=MediaType.IMAGE))
        return items

    # 6. Gifv → mp4 conversion for Imgur
    if url.endswith(".gifv"):
        mp4 = url.replace(".gifv", ".mp4")
        items.append(MediaItem(url=url, media_type=MediaType.GIF, thumbnail_url=mp4))
        return items

    # 7. Fallback: if domain is known media but type is unknown, try anyway
    domain = urlparse(url).netloc.lower()
    known = {"i.redd.it", "i.imgur.com", "preview.redd.it", "pbs.twimg.com"}
    if domain in known:
        items.append(MediaItem(url=url, media_type=MediaType.IMAGE))
        return items

    log.debug("media.no_extractable", post_id=submission.post_id, url=url)
    return items

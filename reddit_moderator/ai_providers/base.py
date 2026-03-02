"""Abstract base for AI moderation providers."""

from __future__ import annotations

from abc import ABC, abstractmethod

from reddit_moderator.models.schemas import ModerationResult


class BaseAIProvider(ABC):
    """All AI moderation providers implement this interface."""

    @property
    @abstractmethod
    def name(self) -> str: ...

    @abstractmethod
    async def analyze_image(self, image_url: str) -> ModerationResult:
        """Analyze an image URL and return safety scores."""
        ...

    async def close(self) -> None:
        """Clean up resources (override if needed)."""

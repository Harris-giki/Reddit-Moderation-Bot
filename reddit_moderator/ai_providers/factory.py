"""Factory to instantiate the configured AI provider."""

from __future__ import annotations

from reddit_moderator.ai_providers.base import BaseAIProvider
from reddit_moderator.ai_providers.openai_provider import OpenAIProvider
from reddit_moderator.config import AppConfig


def create_ai_provider(config: AppConfig) -> BaseAIProvider:
    provider_name = config.ai.provider.lower()

    if provider_name == "openai":
        return OpenAIProvider(config)

    raise ValueError(f"Unknown AI provider: {provider_name!r}. Only 'openai' is supported.")

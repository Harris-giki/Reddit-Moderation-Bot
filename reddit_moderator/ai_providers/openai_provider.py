"""OpenAI GPT-4o Vision moderation provider."""

from __future__ import annotations

import json
import os

from openai import AsyncOpenAI

from reddit_moderator.ai_providers.base import BaseAIProvider
from reddit_moderator.config import AppConfig
from reddit_moderator.logger import get_logger
from reddit_moderator.models.schemas import (
    Likelihood,
    ModerationResult,
    SafetyCategory,
    SafetyScore,
)

log = get_logger(__name__)

MODERATION_PROMPT = """You are a content moderation system. Analyze this image and rate it on the following safety categories.

For EACH category, provide a likelihood rating from this scale:
- VERY_UNLIKELY (clearly safe)
- UNLIKELY (probably safe)
- POSSIBLE (ambiguous)
- LIKELY (probably violating)
- VERY_LIKELY (clearly violating)

Categories to evaluate:
1. adult - Explicit adult/pornographic content
2. sexual - Sexual content (non-explicit but sexual in nature)
3. suggestive - Suggestive/provocative content
4. violence - Violent content
5. gore - Graphic gore or injury
6. drugs - Drug use or paraphernalia
7. hate - Hate symbols, slurs, or discriminatory content
8. self_harm - Self-harm or suicide-related content

Respond ONLY with valid JSON in this exact format, no other text:
{
  "adult": "VERY_UNLIKELY",
  "sexual": "VERY_UNLIKELY",
  "suggestive": "VERY_UNLIKELY",
  "violence": "VERY_UNLIKELY",
  "gore": "VERY_UNLIKELY",
  "drugs": "VERY_UNLIKELY",
  "hate": "VERY_UNLIKELY",
  "self_harm": "VERY_UNLIKELY"
}"""

_CATEGORY_MAP = {
    "adult": SafetyCategory.ADULT,
    "sexual": SafetyCategory.SEXUAL,
    "suggestive": SafetyCategory.SUGGESTIVE,
    "violence": SafetyCategory.VIOLENCE,
    "gore": SafetyCategory.GORE,
    "drugs": SafetyCategory.DRUGS,
    "hate": SafetyCategory.HATE,
    "self_harm": SafetyCategory.SELF_HARM,
}

_LIKELIHOOD_MAP = {
    "VERY_UNLIKELY": Likelihood.VERY_UNLIKELY,
    "UNLIKELY": Likelihood.UNLIKELY,
    "POSSIBLE": Likelihood.POSSIBLE,
    "LIKELY": Likelihood.LIKELY,
    "VERY_LIKELY": Likelihood.VERY_LIKELY,
}


class OpenAIProvider(BaseAIProvider):
    def __init__(self, config: AppConfig) -> None:
        self._model = config.ai.openai.model
        self._max_tokens = config.ai.openai.max_tokens
        self._client = AsyncOpenAI(api_key=os.getenv("OPENAI_API_KEY"))

    @property
    def name(self) -> str:
        return "openai"

    async def analyze_image(self, image_url: str) -> ModerationResult:
        try:
            response = await self._client.chat.completions.create(
                model=self._model,
                max_tokens=self._max_tokens,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": MODERATION_PROMPT},
                            {"type": "image_url", "image_url": {"url": image_url, "detail": "low"}},
                        ],
                    }
                ],
            )

            raw_text = response.choices[0].message.content or "{}"
            raw_text = raw_text.strip()
            if raw_text.startswith("```"):
                raw_text = raw_text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()

            parsed = json.loads(raw_text)

            scores: list[SafetyScore] = []
            for key, category in _CATEGORY_MAP.items():
                raw_val = parsed.get(key, "VERY_UNLIKELY")
                likelihood = _LIKELIHOOD_MAP.get(raw_val, Likelihood.UNKNOWN)
                scores.append(SafetyScore(category=category, likelihood=likelihood))

            log.info("openai.analyzed", url=image_url, max_severity=max((s.numeric_level for s in scores), default=0))
            return ModerationResult(
                provider=self.name,
                media_url=image_url,
                scores=scores,
                raw_response=parsed,
            )

        except json.JSONDecodeError as exc:
            log.error("openai.parse_error", url=image_url, error=str(exc))
            return ModerationResult(
                provider=self.name,
                media_url=image_url,
                error=f"JSON parse error: {exc}",
            )
        except Exception as exc:
            log.error("openai.api_error", url=image_url, error=str(exc))
            return ModerationResult(
                provider=self.name,
                media_url=image_url,
                error=str(exc),
            )

    async def close(self) -> None:
        await self._client.close()

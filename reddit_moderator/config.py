"""Configuration loader — merges YAML config with environment variables."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Optional

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, Field


load_dotenv()

_DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.yaml"
_LOCAL_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.local.yaml"


# ── Nested config sections ────────────────────────────────────────────

class RedditConfig(BaseModel):
    subreddit: str = "test"
    initial_fetch_limit: int = 25
    poll_interval: int = 10
    user_agent: str = "RedditAIModerator/1.0"
    client_id: str = ""
    client_secret: str = ""
    username: str = ""
    password: str = ""


class FilteringConfig(BaseModel):
    whitelisted_users: list[str] = Field(default_factory=lambda: ["AutoModerator"])
    blocked_domains: list[str] = Field(default_factory=lambda: ["self"])
    allowed_media_domains: list[str] = Field(default_factory=list)
    known_media_domains: list[str] = Field(default_factory=lambda: [
        "i.redd.it", "v.redd.it", "preview.redd.it",
        "i.imgur.com", "imgur.com",
    ])


class ThresholdConfig(BaseModel):
    remove_threshold: int = 5
    queue_threshold: int = 4


class DecisionConfig(BaseModel):
    thresholds: dict[str, ThresholdConfig] = Field(default_factory=dict)


class OpenAIProviderConfig(BaseModel):
    model: str = "gpt-4o"
    max_tokens: int = 300


class AIConfig(BaseModel):
    provider: str = "openai"
    max_retries: int = 3
    retry_delay_seconds: int = 2
    openai: OpenAIProviderConfig = Field(default_factory=OpenAIProviderConfig)


class EnforcementConfig(BaseModel):
    remove_post: bool = True
    lock_post: bool = False
    leave_removal_comment: bool = True
    send_modmail: bool = False
    send_user_message: bool = False
    removal_comment_template: str = (
        "Your submission was removed for violating visual content guidelines.\n"
        "Flagged: {categories}\n"
        "Appeal via modmail: {modmail_link}"
    )
    modmail_subject: str = "Auto-Moderation Action: {post_id}"
    modmail_body: str = "Automated removal — Post {permalink} by u/{author}."
    user_message_subject: str = "Your post in r/{subreddit} was removed"
    user_message_body: str = "Your post was flagged and removed. Contact mods if this is an error."


class LoggingConfig(BaseModel):
    level: str = "INFO"
    audit_db_path: str = "data/audit.db"
    log_file: str = "data/moderator.log"


class PersistenceConfig(BaseModel):
    state_file: str = "data/last_seen.json"


class RateLimitingConfig(BaseModel):
    ai_calls_per_minute: int = 30
    reddit_calls_per_minute: int = 55


# ── Top-level application config ──────────────────────────────────────

class AppConfig(BaseModel):
    reddit: RedditConfig = Field(default_factory=RedditConfig)
    filtering: FilteringConfig = Field(default_factory=FilteringConfig)
    ai: AIConfig = Field(default_factory=AIConfig)
    decision: DecisionConfig = Field(default_factory=DecisionConfig)
    enforcement: EnforcementConfig = Field(default_factory=EnforcementConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)
    persistence: PersistenceConfig = Field(default_factory=PersistenceConfig)
    rate_limiting: RateLimitingConfig = Field(default_factory=RateLimitingConfig)


def _deep_merge(base: dict, override: dict) -> dict:
    """Recursively merge *override* into *base* (mutates base)."""
    for key, value in override.items():
        if key in base and isinstance(base[key], dict) and isinstance(value, dict):
            _deep_merge(base[key], value)
        else:
            base[key] = value
    return base


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    with open(path) as f:
        return yaml.safe_load(f) or {}


def load_config(config_path: Optional[str] = None) -> AppConfig:
    """Load configuration from YAML files and environment variables.

    Priority (highest wins): env vars → config.local.yaml → config.yaml
    """
    base = _load_yaml(_DEFAULT_CONFIG_PATH)

    local_path = Path(config_path) if config_path else _LOCAL_CONFIG_PATH
    local = _load_yaml(local_path)
    merged = _deep_merge(base, local)

    # Inject Reddit credentials from env
    reddit_section = merged.setdefault("reddit", {})
    reddit_section["client_id"] = os.getenv("REDDIT_CLIENT_ID", reddit_section.get("client_id", ""))
    reddit_section["client_secret"] = os.getenv("REDDIT_CLIENT_SECRET", reddit_section.get("client_secret", ""))
    reddit_section["username"] = os.getenv("REDDIT_USERNAME", reddit_section.get("username", ""))
    reddit_section["password"] = os.getenv("REDDIT_PASSWORD", reddit_section.get("password", ""))

    # Parse decision thresholds into ThresholdConfig objects
    raw_thresholds = merged.get("decision", {}).get("thresholds", {})
    parsed_thresholds = {}
    for cat, vals in raw_thresholds.items():
        if isinstance(vals, dict):
            parsed_thresholds[cat] = ThresholdConfig(**vals)
    merged.setdefault("decision", {})["thresholds"] = parsed_thresholds

    return AppConfig(**merged)

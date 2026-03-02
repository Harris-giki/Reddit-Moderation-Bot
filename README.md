# Reddit AI Vision Moderator

Production-ready automated moderation system that uses OpenAI Vision to scan Reddit submissions for policy-violating visual content and takes configurable enforcement actions.

## Architecture

```
New Reddit Post
       │
       ▼
┌─────────────┐
│  Pre-Filter  │ ─── text-only / whitelisted / blocked domain → skip
└──────┬──────┘
       ▼
┌──────────────┐
│ Media Handler │ ─── extract image/video/gallery URLs
└──────┬───────┘
       ▼
┌──────────────┐
│ OpenAI Vision │ ─── GPT-4o analyzes image for safety categories
└──────┬───────┘
       ▼
┌────────────────┐
│ Decision Engine │ ─── configurable thresholds per category
└──────┬─────────┘
       ▼
┌─────────────┐
│  Enforcement │ ─── remove / lock / comment / modmail / user message
└──────┬──────┘
       ▼
┌───────────┐
│ Audit Log  │ ─── SQLite database with full scan history
└────────────┘
```

## Features

- **Continuous streaming** of new submissions via Reddit API with restart persistence
- **Pre-filtering** to save API costs (skip text posts, whitelisted users, non-media domains)
- **Multi-format media extraction** (Reddit images, videos, galleries, Imgur, GIFs)
- **OpenAI GPT-4o Vision** for content safety analysis across 8 categories
- **Configurable decision thresholds** per safety category (remove / queue / allow)
- **Full enforcement suite** (remove, lock, comment, modmail, user DM) — all toggleable
- **SQLite audit trail** for every processed post (for disputes & appeals)
- **Rate limiting** for both Reddit and OpenAI APIs
- **Retry logic** with exponential backoff for transient failures
- **Docker-ready** with docker-compose for single-command deployment

## Prerequisites

- Python 3.11+
- A Reddit account with moderator permissions on the target subreddit
- A Reddit "script" API application ([create one here](https://www.reddit.com/prefs/apps))
- An OpenAI API key from [platform.openai.com](https://platform.openai.com)

## Setup

### 1. Clone & install dependencies

```bash
cd "Mahnoor's Automation"
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Configure credentials

```bash
cp .env.example .env
```

Edit `.env` and fill in your credentials:

```env
# Reddit API (required)
REDDIT_CLIENT_ID=your_client_id
REDDIT_CLIENT_SECRET=your_client_secret
REDDIT_USERNAME=your_bot_username
REDDIT_PASSWORD=your_bot_password

# OpenAI (required)
OPENAI_API_KEY=sk-...
```

### 3. Configure the bot

Edit `config.yaml` (or create `config.local.yaml` for overrides):

```yaml
reddit:
  subreddit: "your_subreddit"
```

Key configuration sections:
- **`filtering`** — whitelist users, block domains
- **`decision.thresholds`** — tune remove/queue thresholds per category
- **`enforcement`** — toggle which actions to take on violations

### 4. Run

```bash
python main.py
```

Or with a custom config:

```bash
python main.py /path/to/config.local.yaml
```

### 5. Run with Docker (recommended for production)

```bash
docker-compose up -d
```

View logs:
```bash
docker-compose logs -f moderator
```

## Getting Reddit API Credentials

1. Go to [https://www.reddit.com/prefs/apps](https://www.reddit.com/prefs/apps)
2. Click **"create another app..."**
3. Fill in:
   - **name**: `RedditAIModerator` (or any name)
   - **type**: Select **"script"**
   - **redirect uri**: `http://localhost:8080` (not used, but required)
4. Click **"create app"**
5. Note the **client ID** (string under the app name) and **secret**
6. The bot account must be a **moderator** of the target subreddit with `posts` and `flair` permissions

## Getting Your OpenAI API Key

1. Go to [platform.openai.com/api-keys](https://platform.openai.com/api-keys)
2. Create a new API key
3. Ensure your account has credits/billing enabled
4. Set `OPENAI_API_KEY` in `.env`

## Tuning Thresholds

The decision engine uses a numeric likelihood scale:

| Level | Numeric | Meaning |
|-------|---------|---------|
| VERY_UNLIKELY | 1 | Clearly safe |
| UNLIKELY | 2 | Probably safe |
| POSSIBLE | 3 | Ambiguous |
| LIKELY | 4 | Probably violating |
| VERY_LIKELY | 5 | Clearly violating |

In `config.yaml`, set thresholds per category:

```yaml
decision:
  thresholds:
    adult:
      remove_threshold: 5   # Auto-remove at VERY_LIKELY
      queue_threshold: 4    # Send to mod queue at LIKELY
    violence:
      remove_threshold: 4   # More aggressive on violence
      queue_threshold: 3
```

## Audit Database

Every processed post is recorded in `data/audit.db` (SQLite). Fields:

- `post_id`, `author`, `subreddit`, `timestamp`
- `media_url`, `ai_provider`, `ai_scores` (JSON)
- `verdict` (remove/queue/allow), `action_taken`
- `error`, `processing_time_ms`

Query examples:

```bash
sqlite3 data/audit.db "SELECT post_id, verdict, action_taken FROM audit_log ORDER BY created_at DESC LIMIT 20;"
sqlite3 data/audit.db "SELECT * FROM audit_log WHERE verdict = 'remove';"
```

## Running Tests

```bash
pip install pytest pytest-asyncio
pytest tests/ -v
```

## Project Structure

```
├── main.py                          # Entry point
├── config.yaml                      # Default configuration
├── .env.example                     # Credential template
├── requirements.txt                 # Python dependencies
├── Dockerfile                       # Container image
├── docker-compose.yml               # Production deployment
├── reddit_moderator/
│   ├── __init__.py
│   ├── config.py                    # YAML + env config loader
│   ├── logger.py                    # Structured logging
│   ├── reddit_client.py             # Reddit API (stream, remove, comment...)
│   ├── pre_filter.py                # Skip text/whitelisted/non-media
│   ├── media_handler.py             # Extract image/video URLs
│   ├── decision_engine.py           # Threshold-based verdict logic
│   ├── enforcement.py               # Execute mod actions
│   ├── orchestrator.py              # Main pipeline coordinator
│   ├── rate_limiter.py              # Token-bucket rate limiter
│   ├── audit.py                     # SQLite audit trail
│   ├── models/
│   │   └── schemas.py               # Pydantic data models
│   └── ai_providers/
│       ├── base.py                  # Abstract provider interface
│       ├── factory.py               # Provider factory
│       └── openai_provider.py       # OpenAI GPT-4o Vision
└── tests/
    ├── test_pre_filter.py
    ├── test_decision_engine.py
    └── test_media_handler.py
```

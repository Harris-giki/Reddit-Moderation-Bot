"""Entry point for the Reddit AI Vision Moderator."""

from __future__ import annotations

import asyncio
import signal
import sys

from reddit_moderator.config import load_config
from reddit_moderator.logger import get_logger, setup_logging
from reddit_moderator.orchestrator import Orchestrator


async def _main() -> None:
    config_path = sys.argv[1] if len(sys.argv) > 1 else None
    config = load_config(config_path)

    setup_logging(level=config.logging.level, log_file=config.logging.log_file)
    log = get_logger("main")

    log.info("boot", version="1.0.0", subreddit=config.reddit.subreddit, provider=config.ai.provider)

    orchestrator = Orchestrator(config)

    loop = asyncio.get_event_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, lambda: asyncio.create_task(orchestrator.shutdown()))

    await orchestrator.start()


def main() -> None:
    try:
        asyncio.run(_main())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

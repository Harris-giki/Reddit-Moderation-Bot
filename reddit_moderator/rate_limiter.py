"""Token-bucket rate limiter for async workloads."""

from __future__ import annotations

import asyncio
import time


class AsyncRateLimiter:
    """Simple token-bucket rate limiter.

    Allows *max_calls* within a rolling *period* (seconds).
    """

    def __init__(self, max_calls: int, period: float = 60.0) -> None:
        self._max_calls = max_calls
        self._period = period
        self._timestamps: list[float] = []
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        async with self._lock:
            now = time.monotonic()
            # Discard timestamps older than the window
            self._timestamps = [t for t in self._timestamps if now - t < self._period]

            if len(self._timestamps) >= self._max_calls:
                oldest = self._timestamps[0]
                sleep_for = self._period - (now - oldest) + 0.05
                if sleep_for > 0:
                    await asyncio.sleep(sleep_for)

            self._timestamps.append(time.monotonic())

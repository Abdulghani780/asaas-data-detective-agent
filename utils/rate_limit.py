"""In-memory sliding-window rate limiter.

Fine for one app instance (this app is a single-user local tool); use the
database or Redis if the app ever runs several instances.
"""

from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi import HTTPException, status


class RateLimiter:
    def __init__(self, limit: int, window_seconds: float, message: str = "Too many questions. Please wait and try again.") -> None:
        self.limit = limit
        self.window_seconds = window_seconds
        self.message = message
        self.hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str) -> None:
        now = time.monotonic()
        hits = self.hits[key]
        while hits and now - hits[0] > self.window_seconds:
            hits.popleft()
        if len(hits) >= self.limit:
            retry_after = int(self.window_seconds - (now - hits[0])) + 1
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=self.message,
                headers={"Retry-After": str(retry_after)},
            )
        hits.append(now)

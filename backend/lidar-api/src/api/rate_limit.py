"""Small in-memory rate limiting for public endpoints.

Sliding-window limiter keyed by client IP, with no external dependencies.
In-memory state means limits reset on restart and are per-replica; that is
adequate to make bcrypt password validation impractical to brute-force,
which is the only purpose here.
"""

import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

from src.config.settings import settings

# Safety valve: never let the key table grow without bound under an IP
# spoofing flood — stale keys are evicted beyond this many tracked clients.
_MAX_TRACKED_KEYS = 10_000


class RateLimiter:
    """Sliding-window rate limiter: at most `max_requests` hits per
    `window_seconds` per key. `time_func` is injectable for tests."""

    def __init__(self, max_requests: int, window_seconds: int, time_func=time.time):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._time = time_func
        self._hits: dict = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str) -> None:
        """Record one hit for `key`; raise HTTP 429 once over the limit."""
        now = self._time()
        with self._lock:
            queue = self._hits[key]
            cutoff = now - self.window_seconds
            while queue and queue[0] <= cutoff:
                queue.popleft()

            if len(queue) >= self.max_requests:
                retry_after = int(queue[0] + self.window_seconds - now) + 1
                raise HTTPException(
                    status_code=429,
                    detail="Too many requests. Please try again later.",
                    headers={"Retry-After": str(max(retry_after, 1))},
                )

            queue.append(now)

            if len(self._hits) > _MAX_TRACKED_KEYS:
                # Bound memory under an IP-spoofing flood: evict the least
                # recently hit clients down to half the cap. Losing a throttle
                # counter at worst grants one client a fresh window.
                ordered = sorted(self._hits.items(), key=lambda item: item[1][-1])
                excess = len(ordered) - _MAX_TRACKED_KEYS // 2
                for stale_key, _ in ordered[:excess]:
                    del self._hits[stale_key]

    @staticmethod
    def client_key(request: Request) -> str:
        """Best-effort client identity behind the cluster ingress.

        The direct TCP peer is the ingress proxy, so every external client
        would share one address; the ingress appends the real client address
        as the last X-Forwarded-For entry, which we therefore prefer.
        """
        forwarded_for = request.headers.get("x-forwarded-for")
        if forwarded_for:
            return forwarded_for.split(",")[-1].strip()
        return request.client.host if request.client else "unknown"


mission_validate_limiter = RateLimiter(
    settings.MISSION_VALIDATE_RATE_LIMIT_MAX,
    settings.MISSION_VALIDATE_RATE_LIMIT_WINDOW,
)


async def rate_limit_mission_validate(request: Request) -> None:
    """FastAPI dependency: rate-limit mission password validation."""
    mission_validate_limiter.check(RateLimiter.client_key(request))

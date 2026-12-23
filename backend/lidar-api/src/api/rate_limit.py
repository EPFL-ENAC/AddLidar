"""Small in-memory rate limiting for public endpoints.

Sliding-window limiter keyed by client IP, with no external dependencies.
In-memory state means limits reset on restart and are per-replica; that is
adequate to make bcrypt password validation impractical to brute-force,
which is the only purpose here.
"""

import threading
import time
from collections import defaultdict, deque
from contextvars import ContextVar
from typing import Optional

from fastapi import HTTPException
from starlette.types import ASGIApp, Receive, Scope, Send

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

    def refund(self, key: str) -> None:
        """Take back the last hit of `key`."""
        with self._lock:
            queue = self._hits.get(key)
            if queue:
                queue.pop()


password_limiter = RateLimiter(
    settings.MISSION_VALIDATE_RATE_LIMIT_MAX,
    settings.MISSION_VALIDATE_RATE_LIMIT_WINDOW,
)


class PasswordAttempt:
    """The password check of one request. It counts once, and only if the password is wrong."""

    def __init__(self, key: str):
        self.key = key
        self._counted = False
        self._accepted = False

    def start(self) -> None:
        """Count the attempt before the check. Raise HTTP 429 over the limit."""
        if not self._counted and not self._accepted:
            password_limiter.check(self.key)
            self._counted = True

    def accept(self) -> None:
        """The password is right: take the attempt back."""
        self._accepted = True
        if self._counted:
            password_limiter.refund(self.key)
            self._counted = False


# Empty outside the public app: the internal API has no limit
current_attempt: ContextVar[Optional[PasswordAttempt]] = ContextVar("current_attempt", default=None)


class PasswordLimitMiddleware:
    """Give each public request its own PasswordAttempt.

    The password check reads it, so a new route cannot forget the limit.
    """

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        # uvicorn puts the real client address here, if FORWARDED_ALLOW_IPS has the
        # addresses of the gateway and of the load balancer
        client = scope["client"][0] if scope.get("client") else "unknown"
        token = current_attempt.set(PasswordAttempt(client))
        try:
            await self.app(scope, receive, send)
        finally:
            current_attempt.reset(token)

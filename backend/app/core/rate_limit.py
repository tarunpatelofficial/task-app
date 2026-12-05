"""In-memory failure limiter (sliding window).

Used for login attempts and for wrong "current password" guesses. It lives in the process: it resets when the
server restarts and is not shared between workers. For several workers, keep this interface and store the
timestamps in Redis.
"""
import math
import time
from collections import deque
from typing import Callable


class FailureLimiter:
    def __init__(
        self,
        max_failures: int,
        window_seconds: int,
        max_keys: int = 10_000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.max_failures = max_failures
        self.window = window_seconds
        self.max_keys = max_keys
        self._clock = clock
        self._failures: dict[str, deque[float]] = {}

    def _recent(self, key: str, now: float) -> deque[float] | None:
        stamps = self._failures.get(key)
        if stamps is None:
            return None
        while stamps and stamps[0] <= now - self.window:
            stamps.popleft()
        if not stamps:
            del self._failures[key]
            return None
        return stamps

    def retry_after(self, key: str) -> int:
        """Seconds until `key` may try again; 0 when it is not blocked."""
        now = self._clock()
        stamps = self._recent(key, now)
        if stamps is None or len(stamps) < self.max_failures:
            return 0
        # blocked until the failure that fills the last allowed slot leaves the window
        return max(1, math.ceil(stamps[-self.max_failures] + self.window - now))

    def record_failure(self, key: str) -> None:
        now = self._clock()
        stamps = self._recent(key, now)
        if stamps is None:
            self._make_room(now)
            stamps = self._failures[key] = deque(maxlen=self.max_failures)
        else:
            self._failures[key] = self._failures.pop(key)  # most recently used goes last
        stamps.append(now)

    def _make_room(self, now: float) -> None:
        """Keep memory bounded: forget expired keys first, then the oldest ones."""
        if len(self._failures) < self.max_keys:
            return
        for k in list(self._failures):
            self._recent(k, now)
        while len(self._failures) >= self.max_keys:
            del self._failures[next(iter(self._failures))]

    def reset(self, key: str) -> None:
        self._failures.pop(key, None)

    def clear(self) -> None:
        self._failures.clear()


# 5 wrong logins per IP + username within 15 minutes
login_limiter = FailureLimiter(max_failures=5, window_seconds=15 * 60)
# 5 wrong "current password" guesses per account within 15 minutes
password_change_limiter = FailureLimiter(max_failures=5, window_seconds=15 * 60)

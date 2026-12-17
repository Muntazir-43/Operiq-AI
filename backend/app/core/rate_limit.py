"""In-memory sliding-window login rate limiter keyed by client IP and account email."""

import math
import time
from collections import defaultdict, deque
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class RateLimitDecision:
    allowed: bool
    retry_after_seconds: int = 0


class LoginRateLimiter:
    """Protect login against brute-force attempts per IP address and account email."""

    def __init__(
        self,
        *,
        max_attempts: int = 5,
        window_seconds: int = 60,
        cooldown_seconds: int = 120,
    ) -> None:
        self._max_attempts = max_attempts
        self._window_seconds = window_seconds
        self._cooldown_seconds = cooldown_seconds
        self._attempts: dict[str, deque[float]] = defaultdict(deque)
        self._locked_until: dict[str, float] = {}

    def _keys(self, ip: str, email: str) -> tuple[str, str]:
        return (f"ip:{ip.strip().lower()}", f"acct:{email.strip().lower()}")

    def _prune(self, key: str, now: float) -> None:
        cutoff = now - self._window_seconds
        bucket = self._attempts.get(key)
        if not bucket:
            return
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if not bucket:
            self._attempts.pop(key, None)

    def check(self, *, ip: str, email: str, now: float | None = None) -> RateLimitDecision:
        """Check whether either the IP or account key is currently under cooldown."""
        ts = time.monotonic() if now is None else now
        max_retry = 0
        for key in self._keys(ip, email):
            locked_until = self._locked_until.get(key, 0.0)
            if locked_until > ts:
                max_retry = max(max_retry, math.ceil(locked_until - ts))
            elif key in self._locked_until:
                self._locked_until.pop(key, None)
        if max_retry > 0:
            return RateLimitDecision(allowed=False, retry_after_seconds=max_retry)
        return RateLimitDecision(allowed=True, retry_after_seconds=0)

    def record_failure(self, *, ip: str, email: str, now: float | None = None) -> RateLimitDecision:
        """Record a failed login attempt and engage cooldown when threshold is reached."""
        ts = time.monotonic() if now is None else now
        max_retry = 0
        for key in self._keys(ip, email):
            self._prune(key, ts)
            bucket = self._attempts[key]
            bucket.append(ts)
            if len(bucket) >= self._max_attempts:
                self._locked_until[key] = ts + self._cooldown_seconds
                bucket.clear()
                max_retry = max(max_retry, self._cooldown_seconds)
        if max_retry > 0:
            return RateLimitDecision(allowed=False, retry_after_seconds=max_retry)
        return RateLimitDecision(allowed=True, retry_after_seconds=0)

    def record_success(self, *, ip: str, email: str) -> None:
        """Clear failed attempts for the authenticated account and IP on success."""
        for key in self._keys(ip, email):
            self._attempts.pop(key, None)
            self._locked_until.pop(key, None)

    def reset(self) -> None:
        """Clear all rate-limiter state (useful in tests)."""
        self._attempts.clear()
        self._locked_until.clear()

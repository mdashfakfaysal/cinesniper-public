"""Process-local rate limiting for the API's single authorized principal."""
from math import ceil
from time import monotonic

from fastapi import HTTPException, status


class UpstreamRateLimit:
    def __init__(self, burst: int, refill_seconds: float) -> None:
        self.burst = burst
        self.refill_seconds = refill_seconds
        self._tokens = float(burst)
        self._updated_at = monotonic()

    async def __call__(self) -> None:
        # The app runs on one event loop, and consuming a token does not yield.
        now = monotonic()
        self._tokens = min(self.burst, self._tokens + (now - self._updated_at) / self.refill_seconds)
        self._updated_at = now
        if self._tokens < 1:
            retry_after = ceil((1 - self._tokens) * self.refill_seconds)
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many requests. Try again shortly.",
                headers={"Retry-After": str(retry_after)},
            )
        self._tokens -= 1

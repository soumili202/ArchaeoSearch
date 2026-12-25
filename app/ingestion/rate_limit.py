"""Keep all requests to a museum, including retries, under one shared rate."""

import logging
import threading
import time
from collections.abc import Callable

import httpx

from app.ingestion.fetching import TOO_FAST

logger = logging.getLogger(__name__)

PAUSE_SECONDS = 60.0
SPEED_UP_AFTER_SECONDS = 600.0
MINIMUM_RATE = 0.25


class RateLimiter:
    """Space requests evenly across threads.

    When the museum refuses us, everything pauses and the rate halves. After a long
    quiet period it climbs back towards the maximum.
    """

    def __init__(
        self,
        requests_per_second: float,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.rate = self._maximum = requests_per_second
        self._clock = clock
        self._sleep = sleep
        self._lock = threading.Lock()
        self._next_request = clock()
        self._changed = self._paused_until = float("-inf")

    def wait(self) -> None:
        """Sleep until this thread may send its request."""
        while True:
            with self._lock:
                now = self._clock()
                if now >= self._next_request:
                    self._speed_up_if_quiet(now)
                    self._next_request = now + 1 / self.rate
                    return
                delay = self._next_request - now
            # Check again after sleeping, because a pause may have started.
            self._sleep(delay)

    def back_off(self) -> None:
        """Pause every thread and halve the rate. Simultaneous refusals count once."""
        with self._lock:
            now = self._clock()
            if now < self._paused_until:
                return
            self.rate = max(MINIMUM_RATE, self.rate / 2)
            self._changed = now
            self._paused_until = self._next_request = now + PAUSE_SECONDS
            logger.warning(
                "the museum is refusing requests: pausing for %gs, then %g per second",
                PAUSE_SECONDS,
                self.rate,
            )

    def _speed_up_if_quiet(self, now: float) -> None:
        if self.rate < self._maximum and now - self._changed >= SPEED_UP_AFTER_SECONDS:
            self.rate = min(self._maximum, self.rate * 1.5)
            self._changed = now


class RateLimitedTransport(httpx.BaseTransport):
    """Apply a rate limiter to every request an httpx client sends."""

    def __init__(self, transport: httpx.BaseTransport, limiter: RateLimiter) -> None:
        self._transport = transport
        self._limiter = limiter

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self._limiter.wait()
        response = self._transport.handle_request(request)
        if response.status_code in TOO_FAST:
            self._limiter.back_off()
        return response

    def close(self) -> None:
        self._transport.close()

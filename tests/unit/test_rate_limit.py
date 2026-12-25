import threading

import httpx
import pytest

from app.ingestion.rate_limit import RateLimitedTransport, RateLimiter


class FakeTime:
    def __init__(self) -> None:
        self.now = 0.0

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def time() -> FakeTime:
    return FakeTime()


def test_requests_are_spaced_evenly(time: FakeTime) -> None:
    limiter = RateLimiter(10, time.clock, time.sleep)

    for _ in range(101):
        limiter.wait()

    assert time.now == pytest.approx(10)


def test_unused_time_does_not_allow_a_burst(time: FakeTime) -> None:
    limiter = RateLimiter(10, time.clock, time.sleep)
    time.now = 100

    for _ in range(11):
        limiter.wait()

    assert time.now == pytest.approx(101)


def test_refusals_pause_everything_and_halve_the_rate_once(time: FakeTime) -> None:
    limiter = RateLimiter(8, time.clock, time.sleep)
    limiter.wait()

    for _ in range(40):
        limiter.back_off()
    assert limiter.rate == 4

    limiter.wait()
    assert time.now == 60


def test_waiting_threads_respect_a_pause_that_starts_later(time: FakeTime) -> None:
    limiter = RateLimiter(1, time.clock)
    limiter.wait()

    def refused_while_sleeping(seconds: float) -> None:
        if time.now == 0:
            limiter.back_off()
        time.sleep(seconds)

    limiter._sleep = refused_while_sleeping
    limiter.wait()

    assert time.now == 60


def test_rate_recovers_slowly_and_never_passes_the_maximum(time: FakeTime) -> None:
    limiter = RateLimiter(8, time.clock, time.sleep)
    limiter.back_off()

    time.now += 599
    limiter.wait()
    assert limiter.rate == 4

    for _ in range(5):
        time.now += 600
        limiter.wait()
    assert limiter.rate == 8


def test_rate_never_reaches_zero(time: FakeTime) -> None:
    limiter = RateLimiter(2, time.clock, time.sleep)

    for _ in range(10):
        time.now += 60
        limiter.back_off()

    assert limiter.rate == 0.25


@pytest.mark.parametrize("status", [403, 429])
def test_transport_backs_off_when_the_museum_refuses(
    time: FakeTime, status: int
) -> None:
    limiter = RateLimiter(8, time.clock, time.sleep)
    inner = httpx.MockTransport(lambda request: httpx.Response(status))

    with httpx.Client(transport=RateLimitedTransport(inner, limiter)) as http:
        http.get("https://example.org")

    assert limiter.rate == 4


def test_threads_share_one_rate() -> None:
    limiter = RateLimiter(100)
    sent: list[float] = []

    def work() -> None:
        for _ in range(5):
            limiter.wait()
            sent.append(limiter._clock())

    threads = [threading.Thread(target=work) for _ in range(10)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert max(sent) - min(sent) >= 0.45

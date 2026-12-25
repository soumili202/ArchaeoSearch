from collections.abc import Callable

import httpx
import pytest

from app.ingestion.fetching import FetchError, get_json_object

URL = "https://example.org/objects/1"
Reply = httpx.Response | Exception


def get(*replies: Reply) -> tuple[dict | str, list[float], int]:
    """Fetch from a fake server. Return the body or reason, the waits and requests."""
    remaining = list(replies)
    waits: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        reply = remaining.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        try:
            result: dict | str = get_json_object(http, URL, sleep=waits.append)
        except FetchError as error:
            result = error.reason
    return result, waits, len(replies) - len(remaining)


def ok() -> httpx.Response:
    return httpx.Response(200, json={"objectID": 1})


def test_success_needs_one_request() -> None:
    assert get(ok()) == ({"objectID": 1}, [], 1)


@pytest.mark.parametrize(
    "failure",
    [
        lambda: httpx.Response(500),
        lambda: httpx.Response(503),
        lambda: httpx.Response(429),
        lambda: httpx.Response(403),
        lambda: httpx.ReadTimeout("slow"),
        lambda: httpx.ConnectError("offline"),
    ],
)
def test_temporary_failure_is_retried(failure: Callable[[], Reply]) -> None:
    assert get(failure(), failure(), ok()) == ({"objectID": 1}, [1, 2], 3)


@pytest.mark.parametrize(
    ("failure", "reason"),
    [
        (lambda: httpx.Response(502), "http_502"),
        (lambda: httpx.Response(429), "http_429"),
        (lambda: httpx.ReadTimeout("slow"), "timeout"),
        (lambda: httpx.ConnectError("offline"), "connection_error"),
    ],
)
def test_retries_stop_eventually(failure: Callable[[], Reply], reason: str) -> None:
    assert get(*(failure() for _ in range(6))) == (reason, [1, 2, 4], 4)


@pytest.mark.parametrize(
    ("response", "reason"),
    [
        (httpx.Response(404, json={"message": "not found"}), "not_found"),
        (httpx.Response(400), "http_400"),
        (httpx.Response(301), "http_301"),
        (httpx.Response(200, text="<html>"), "invalid_body"),
        (httpx.Response(200, json=[1]), "invalid_body"),
    ],
)
def test_permanent_failure_is_not_retried(
    response: httpx.Response, reason: str
) -> None:
    assert get(response, ok()) == (reason, [], 1)


@pytest.mark.parametrize(
    ("retry_after", "wait"),
    [("30", 30), ("0", 1), ("Wed, 21 Oct 2026 07:28:00 GMT", 1), ("soon", 1)],
)
def test_requested_delay_is_respected(retry_after: str, wait: float) -> None:
    busy = httpx.Response(429, headers={"Retry-After": retry_after})

    assert get(busy, ok()) == ({"objectID": 1}, [wait], 2)


def test_very_long_requested_delay_ends_the_attempt() -> None:
    busy = httpx.Response(429, headers={"Retry-After": "3600"})

    assert get(busy, ok()) == ("http_429", [], 1)

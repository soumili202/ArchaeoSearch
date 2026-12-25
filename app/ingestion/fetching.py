"""Download JSON records politely. Shared by every museum."""

import logging
import time
from collections.abc import Callable
from typing import Any

import httpx

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 20.0
RETRY_DELAYS_SECONDS = (1.0, 2.0, 4.0)
# The Met's firewall answers 403, not 429, when we send too many requests.
TOO_FAST = (httpx.codes.FORBIDDEN, httpx.codes.TOO_MANY_REQUESTS)
# If a museum asks us to wait longer than this, stop and leave it for a later run.
MAX_REQUESTED_DELAY_SECONDS = 60.0


class FetchError(Exception):
    """We did not receive a usable record. The reason is a short, stable code."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def get_json_object(
    http: httpx.Client, url: str, sleep: Callable[[float], None] = time.sleep
) -> dict[str, Any]:
    """Return the JSON object at a URL, retrying failures that may be temporary."""
    for delay in (*RETRY_DELAYS_SECONDS, None):
        requested_delay = None
        try:
            response = http.get(url)
        except httpx.TimeoutException:
            reason = "timeout"
        except httpx.TransportError:
            reason = "connection_error"
        else:
            if response.status_code == httpx.codes.OK:
                return _json_object(response)
            if response.status_code == httpx.codes.NOT_FOUND:
                raise FetchError("not_found")
            reason = f"http_{response.status_code}"
            if response.status_code in TOO_FAST:
                requested_delay = _requested_delay(response)
            elif not response.is_server_error:
                raise FetchError(reason)

        if delay is None or (requested_delay or 0) > MAX_REQUESTED_DELAY_SECONDS:
            break
        delay = max(delay, requested_delay or 0)
        logger.warning("retrying in %gs after %s: %s", delay, reason, url)
        sleep(delay)

    raise FetchError(reason)


def _json_object(response: httpx.Response) -> dict[str, Any]:
    try:
        body = response.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise FetchError("invalid_body")
    return body


def _requested_delay(response: httpx.Response) -> float | None:
    """Read Retry-After in seconds. Its rarer date form uses our own delays."""
    value = response.headers.get("Retry-After", "")
    return float(value) if value.isascii() and value.isdigit() else None

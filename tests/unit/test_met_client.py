from datetime import UTC, datetime
from typing import Any

import httpx
import pytest

from app.ingestion.fetching import FetchError
from app.ingestion.sources.met.client import fetch_met_record, list_met_object_ids
from tests.met_records import met_record


def fetch(payload: Any, object_id: str = "324062") -> tuple[Any, list[str]]:
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(str(request.url))
        return httpx.Response(200, json=payload)

    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        try:
            return fetch_met_record(http, object_id), requested
        except FetchError as error:
            return error.reason, requested


def test_response_is_wrapped_unchanged() -> None:
    payload = met_record(324062).raw_payload

    record, requested = fetch(payload)

    assert requested == [
        "https://collectionapi.metmuseum.org/public/collection/v1/objects/324062"
    ]
    assert record.source == "met"
    assert record.source_object_id == "324062"
    assert record.raw_payload == payload
    assert record.source_updated_at == datetime(2025, 1, 29, 4, 54, 3, 160000, UTC)
    assert abs((datetime.now(UTC) - record.fetched_at).total_seconds()) < 60


@pytest.mark.parametrize("payload", [{}, {"metadataDate": ""}, {"metadataDate": None}])
def test_missing_update_time_stays_unknown(payload: dict[str, Any]) -> None:
    record, _ = fetch(payload)

    assert record.source_updated_at is None


@pytest.mark.parametrize("value", ["yesterday", "2025-01-29T04:54:03"])
def test_unreadable_update_time_is_a_fetch_failure(value: str) -> None:
    assert fetch({"metadataDate": value})[0] == "invalid_update_time"


@pytest.mark.parametrize("object_id", ["", "abc", "0324062", "../search", "1?x=1"])
def test_malformed_id_is_never_requested(object_id: str) -> None:
    assert fetch({}, object_id) == ("invalid_object_id", [])


def list_ids(responses: dict[str, Any], departments: list[int] | None) -> Any:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=responses[request.url.query.decode()])

    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        try:
            return list_met_object_ids(http, departments)
        except FetchError as error:
            return error.reason


def test_departments_are_listed_without_repeats() -> None:
    responses = {
        "departmentIds=3": {"total": 2, "objectIDs": [1, 2]},
        "departmentIds=10": {"total": 2, "objectIDs": [2, 3]},
        "departmentIds=99": {"total": 0, "objectIDs": None},
    }

    assert list_ids(responses, [3, 10, 99]) == ["1", "2", "3"]


def test_whole_museum_is_one_request() -> None:
    assert list_ids({"": {"total": 1, "objectIDs": [7]}}, None) == ["7"]


@pytest.mark.parametrize("ids", ["1", ["1"], [None], {"a": 1}])
def test_unexpected_list_is_an_error(ids: Any) -> None:
    assert list_ids({"": {"objectIDs": ids}}, None) == "invalid_body"

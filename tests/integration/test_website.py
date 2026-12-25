"""The website's pages, and the API endpoints that only they need so far."""

import re
from collections.abc import Iterator
from datetime import UTC, date, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, update

from app.ingestion.pipeline import process_record, store_result
from app.main import app
from app.storage.job_store import finish_update, set_changed_through
from app.storage.tables import artifacts
from tests.met_records import catalogue_record, invalid_met_record, met_record


@pytest.fixture
def client(clean_engine: Engine) -> Iterator[TestClient]:
    records = [met_record(324062), catalogue_record(324064), invalid_met_record()]
    for record in records:
        store_result(clean_engine, record, process_record(record))
    with TestClient(app) as client:
        yield client


def first_id(client: TestClient, q: str) -> str:
    page = client.get("/api/v1/artifacts", params={"q": q}).json()
    return page["items"][0]["id"]


@pytest.mark.parametrize("path", ["/", "/search", "/about", "/artifacts/anything"])
def test_pages_load_with_everything_they_refer_to(
    client: TestClient, path: str
) -> None:
    response = client.get(path)

    assert response.status_code == 200
    assert "{{" not in response.text
    policy = response.headers["Content-Security-Policy"]
    assert "default-src 'self'" in policy
    assert "unsafe-inline" not in policy
    files = re.findall(r'(?:src|href)="(/static/[^"]+)"', response.text)
    assert len(files) >= 4
    for file in files:
        assert client.get(file).status_code == 200


def test_pages_are_not_listed_in_the_api_description(client: TestClient) -> None:
    assert set(client.get("/openapi.json").json()["paths"]) == {
        "/api/v1/artifacts",
        "/api/v1/artifacts/{artifact_id}",
        "/api/v1/collection",
    }


def test_one_artifact(client: TestClient) -> None:
    artifact_id = first_id(client, "modern impression")

    body = client.get(f"/api/v1/artifacts/{artifact_id}").json()

    assert body["id"] == artifact_id
    assert body["source"]["object_id"] == "324062"
    assert body["dimensions"] == "1 1/2 x 1 1/2 x 3/8 in. (3.8 x 3.8 x 1 cm)"
    assert body["description"] is None
    assert body["source_updated_at"] == "2025-01-29T04:54:03.160000Z"
    assert "raw_payload" not in body


def test_unknown_and_malformed_ids(client: TestClient) -> None:
    assert client.get(f"/api/v1/artifacts/{uuid4()}").status_code == 404
    assert client.get("/api/v1/artifacts/not-an-id").status_code == 422


def test_withdrawn_artifact_cannot_be_read(
    client: TestClient, clean_engine: Engine
) -> None:
    artifact_id = first_id(client, "modern impression")
    with clean_engine.begin() as connection:
        connection.execute(update(artifacts).values(withdrawn_at=datetime.now(UTC)))

    assert client.get(f"/api/v1/artifacts/{artifact_id}").status_code == 404
    assert client.get("/api/v1/collection").json()["artifacts"] == 0


def test_collection_summary(client: TestClient, clean_engine: Engine) -> None:
    assert client.get("/api/v1/collection").json() == {
        "artifacts": 2,
        "with_images": 1,
        "last_checked": None,
    }

    set_changed_through(clean_engine, "met", date(2026, 12, 25))
    finish_update(clean_engine, "met")

    assert client.get("/api/v1/collection").json()["last_checked"] is not None

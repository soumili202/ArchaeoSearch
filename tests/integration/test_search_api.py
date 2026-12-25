"""Search over HTTP, with saved Met records in a real database."""

from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, update

from app.ingestion.pipeline import process_record, store_result
from app.main import app
from app.storage.tables import artifacts
from tests.met_records import catalogue_record, invalid_met_record, met_record

SEEDS = (324062, 324063, 324064, 324065)
URL = "/api/v1/artifacts"


@pytest.fixture
def client(clean_engine: Engine) -> Iterator[TestClient]:
    records = [met_record(object_id) for object_id in SEEDS]
    for record in [*records, invalid_met_record()]:
        store_result(clean_engine, record, process_record(record))
    with TestClient(app) as client:
        yield client


def found(client: TestClient, q: str, **parameters: int) -> list[str]:
    response = client.get(URL, params={"q": q, **parameters})
    assert response.status_code == 200
    return [item["source"]["object_id"] for item in response.json()["items"]]


def test_unicorn_returns_exactly_the_two_unicorn_seals(client: TestClient) -> None:
    assert sorted(found(client, "unicorn")) == ["324062", "324064"]


def test_response_shape(client: TestClient) -> None:
    body = client.get(URL, params={"q": "unicorn fragment"}).json()

    assert body.pop("items") == [
        {
            "id": body_id(client, "unicorn fragment"),
            "title": "Stamp seal fragment: unicorn and incense-burner (?), inscription",
            "artifact_type": "Stamp seal",
            "civilization": "Indus",
            "period": "Mature Harappan",
            "date_start": -2600,
            "date_end": -1900,
            "material": "Steatite, burnt",
            "motifs": ["Unicorns", "Incense Burners"],
            "source": {
                "name": "met",
                "object_id": "324064",
                "url": "https://www.metmuseum.org/art/collection/search/324064",
                "metadata_license": "CC0",
            },
            "image": {
                "url": "https://images.metmuseum.org/CRDImages/an/original/ss49_40_3.jpg",
                "rights": "public_domain",
            },
        }
    ]
    assert body == {"total": 1, "limit": 20, "offset": 0}


def body_id(client: TestClient, q: str) -> str:
    return client.get(URL, params={"q": q}).json()["items"][0]["id"]


@pytest.mark.parametrize(
    ("q", "expected"),
    [
        ("UNICORN", ["324062", "324064"]),
        ("  seal   buffalo ", ["324063"]),
        ("indus steatite", ["324062", "324063", "324064", "324065"]),
        ("unicorn buffalo", []),
        ("%", []),
        ("_", []),
        ("\\", []),
        ("(?)", ["324062", "324063", "324064"]),
        ("999999999", []),
    ],
)
def test_matching(client: TestClient, q: str, expected: list[str]) -> None:
    assert sorted(found(client, q)) == expected


def test_pages_do_not_overlap(client: TestClient) -> None:
    pages = [found(client, "seal", limit=1, offset=offset) for offset in range(5)]

    assert sorted(sum(pages, [])) == ["324062", "324063", "324064", "324065"]
    assert pages[4] == []
    response = client.get(URL, params={"q": "seal", "limit": 1})
    assert response.json()["total"] == 4


@pytest.mark.parametrize(
    "parameters",
    [
        {},
        {"q": ""},
        {"q": "   "},
        {"q": "x" * 201},
        {"q": "a\x00b"},
        {"q": "seal", "limit": 0},
        {"q": "seal", "limit": 101},
        {"q": "seal", "offset": -1},
        {"q": "seal", "offset": 10**30},
    ],
)
def test_wrong_parameters_are_refused(client: TestClient, parameters: dict) -> None:
    assert client.get(URL, params=parameters).status_code == 422


def test_withdrawn_records_are_hidden(client: TestClient, clean_engine: Engine) -> None:
    with clean_engine.begin() as connection:
        connection.execute(
            update(artifacts)
            .where(artifacts.c.source_object_id == "324062")
            .values(withdrawn_at=datetime.now(UTC))
        )

    assert found(client, "unicorn") == ["324064"]


def test_record_without_an_image(clean_engine: Engine) -> None:
    record = catalogue_record(324062)
    store_result(clean_engine, record, process_record(record))

    with TestClient(app) as client:
        body = client.get(URL, params={"q": "unicorn"}).json()

    assert body["items"][0]["image"] is None


def test_search_answers_while_ingestion_is_writing(
    client: TestClient, clean_engine: Engine
) -> None:
    with clean_engine.begin() as ingestion:
        ingestion.execute(update(artifacts).values(search_text="being changed"))

        assert sorted(found(client, "unicorn")) == ["324062", "324064"]


def test_unavailable_database_is_explained_without_details(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://me:secret@127.0.0.1:1/x")

    with TestClient(app) as client:
        response = client.get(URL, params={"q": "seal"})

    assert response.status_code == 503
    assert response.json() == {"detail": "The database is unavailable."}

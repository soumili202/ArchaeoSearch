"""Saved Met records, from raw response to stored rows."""

import pytest
from sqlalchemy import Engine, select

from app.ingestion import pipeline, validation
from app.ingestion.contracts import RawRecord
from app.ingestion.pipeline import process_record, store_result
from app.storage.ingestion_store import Outcome
from app.storage.tables import artifacts, pending_artifacts
from tests.met_records import invalid_met_record, met_record

SEEDS = ("324062", "324063", "324064", "324065")


def ingest(engine: Engine, record: RawRecord) -> Outcome:
    return store_result(engine, record, process_record(record))


def test_ingesting_the_seeds_twice_creates_no_duplicates(clean_engine: Engine) -> None:
    records = [met_record(int(object_id)) for object_id in SEEDS]
    query = select(artifacts.c.source_object_id, artifacts.c.id).order_by(
        artifacts.c.source_object_id
    )

    first = [ingest(clean_engine, record) for record in records]
    with clean_engine.connect() as connection:
        stored = connection.execute(query).all()
    second = [ingest(clean_engine, record) for record in records]
    with clean_engine.connect() as connection:
        stored_again = connection.execute(query).all()

    assert first == [Outcome.INSERTED] * 4
    assert second == [Outcome.UNCHANGED] * 4
    assert tuple(row.source_object_id for row in stored) == SEEDS
    assert stored_again == stored


def test_invalid_record_is_stored_as_pending_only(clean_engine: Engine) -> None:
    record = invalid_met_record()

    assert ingest(clean_engine, record) is Outcome.PENDING

    with clean_engine.connect() as connection:
        assert connection.execute(select(artifacts)).all() == []
        row = connection.execute(select(pending_artifacts)).one()
    assert row.source_object_id == "999999999"
    assert row.failure_reasons == ["no_meaningful_search_text"]
    assert row.raw_payload == record.raw_payload


def test_lost_licence_withdraws_the_published_record(
    clean_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    record = met_record(324062)
    ingest(clean_engine, record)

    monkeypatch.setattr(validation, "COMPATIBLE_METADATA_LICENSES", frozenset())
    monkeypatch.setattr(pipeline, "PROCESSING_VERSION", 2)

    assert ingest(clean_engine, record) is Outcome.PENDING
    with clean_engine.connect() as connection:
        assert connection.scalar(select(artifacts.c.withdrawn_at)) is not None

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, Row, Table, select, update
from sqlalchemy.exc import IntegrityError

from app.domain.artifact import Artifact, Source
from app.storage.ingestion_store import (
    Outcome,
    ReceivedVersion,
    save_artifact,
    save_pending,
)
from app.storage.tables import artifacts, pending_artifacts

DAY_1 = datetime(2026, 1, 1, tzinfo=UTC)
DAY_2 = DAY_1 + timedelta(days=1)


def version(
    updated: datetime | None = DAY_1, processing: int = 1, fetched: datetime = DAY_1
) -> ReceivedVersion:
    return ReceivedVersion(
        raw_payload={"objectID": 1},
        source_updated_at=updated,
        processing_version=processing,
        fetched_at=fetched,
    )


def publish(
    engine: Engine, received: ReceivedVersion, title: str = "Seal", **fields: Any
) -> Outcome:
    values = {
        "source": Source.MET,
        "source_object_id": "1",
        "source_url": "https://example.org/1",
        "title": title,
        "metadata_license": "CC0",
        "search_text": title,
    }
    return save_artifact(engine, Artifact(**(values | fields)), received)


def fail(engine: Engine, received: ReceivedVersion, withdraw: bool = False) -> Outcome:
    return save_pending(
        engine,
        source="met",
        source_object_id="1",
        version=received,
        missing_fields=["source_url"],
        failure_reasons=["invalid_source_url"],
        withdraw=withdraw,
    )


def rows(engine: Engine, table: Table) -> list[Row[Any]]:
    with engine.connect() as connection:
        return list(connection.execute(select(table)))


def test_every_field_is_stored(clean_engine: Engine) -> None:
    fields = {
        "description": "Description",
        "artifact_type": "Stamp seal",
        "civilization": "Indus",
        "period": "Mature Harappan",
        "date_start": -2600,
        "date_end": -1900,
        "material_raw": "Steatite, burnt",
        "materials": ["steatite"],
        "motifs": ["Unicorns"],
        "dimensions_raw": "3 cm",
        "image_url": "https://example.org/1.jpg",
        "image_rights": "public_domain",
    }

    assert publish(clean_engine, version(), **fields) is Outcome.INSERTED

    [row] = rows(clean_engine, artifacts)
    assert {name: getattr(row, name) for name in fields} == fields
    assert (row.source, row.source_object_id, row.title) == ("met", "1", "Seal")
    assert row.raw_payload == {"objectID": 1}
    assert row.source_updated_at == DAY_1
    assert row.last_fetched_at == DAY_1


def test_repeating_a_version_changes_only_the_fetch_time(clean_engine: Engine) -> None:
    publish(clean_engine, version())
    [before] = rows(clean_engine, artifacts)

    assert publish(clean_engine, version(fetched=DAY_2)) is Outcome.UNCHANGED

    [after] = rows(clean_engine, artifacts)
    assert after.last_fetched_at == DAY_2
    assert after._asdict() | {"last_fetched_at": DAY_1} == before._asdict()


@pytest.mark.parametrize(
    ("stored", "received", "outcome"),
    [
        (version(DAY_1, 1), version(DAY_2, 1), Outcome.UPDATED),
        (version(DAY_1, 1), version(DAY_1, 2), Outcome.UPDATED),
        (version(DAY_1, 2), version(DAY_2, 1), Outcome.UPDATED),
        (version(DAY_2, 1), version(DAY_1, 1), Outcome.SKIPPED),
        (version(DAY_2, 1), version(DAY_1, 2), Outcome.SKIPPED),
        (version(DAY_1, 2), version(DAY_1, 1), Outcome.SKIPPED),
        (version(None, 1), version(None, 2), Outcome.UPDATED),
        (version(None, 1), version(None, 1), Outcome.UNCHANGED),
        (version(None, 1), version(DAY_1, 2), Outcome.SKIPPED),
        (version(DAY_1, 1), version(None, 2), Outcome.SKIPPED),
    ],
)
def test_only_a_newer_version_replaces_the_stored_one(
    clean_engine: Engine,
    stored: ReceivedVersion,
    received: ReceivedVersion,
    outcome: Outcome,
) -> None:
    publish(clean_engine, stored, "Old")
    [before] = rows(clean_engine, artifacts)

    assert publish(clean_engine, received, "New") is outcome

    [after] = rows(clean_engine, artifacts)
    assert after.title == ("New" if outcome is Outcome.UPDATED else "Old")
    assert after.id == before.id
    assert after.created_at == before.created_at


def test_versions_that_cannot_be_compared_are_logged(
    clean_engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    publish(clean_engine, version(DAY_1))
    publish(clean_engine, version(None))

    assert "met 1 kept in artifacts" in caplog.text


def test_repeated_failures_share_one_row(clean_engine: Engine) -> None:
    assert fail(clean_engine, version(DAY_1)) is Outcome.PENDING
    assert fail(clean_engine, version(DAY_1)) is Outcome.PENDING
    assert fail(clean_engine, version(DAY_2)) is Outcome.PENDING
    assert fail(clean_engine, version(DAY_1)) is Outcome.SKIPPED

    [row] = rows(clean_engine, pending_artifacts)
    assert row.source_updated_at == DAY_2
    assert row.failure_reasons == ["invalid_source_url"]
    assert row.missing_fields == ["source_url"]
    assert rows(clean_engine, artifacts) == []


def test_a_fixed_record_is_promoted(clean_engine: Engine) -> None:
    fail(clean_engine, version(processing=1))

    assert publish(clean_engine, version(processing=2)) is Outcome.INSERTED

    assert rows(clean_engine, pending_artifacts)[0].status == "resolved"


def test_a_resolved_record_can_fail_again(clean_engine: Engine) -> None:
    fail(clean_engine, version(DAY_1, 1))
    publish(clean_engine, version(DAY_1, 2))

    assert fail(clean_engine, version(DAY_2, 2)) is Outcome.PENDING

    assert rows(clean_engine, pending_artifacts)[0].status == "pending"


def test_failed_promotion_changes_neither_table(clean_engine: Engine) -> None:
    fail(clean_engine, version(processing=1))

    with pytest.raises(IntegrityError):
        publish(clean_engine, version(processing=2), search_text=" ")

    assert rows(clean_engine, artifacts) == []
    assert rows(clean_engine, pending_artifacts)[0].status == "pending"


def test_failed_update_keeps_the_published_version(clean_engine: Engine) -> None:
    publish(clean_engine, version(DAY_1))
    before = rows(clean_engine, artifacts)

    assert fail(clean_engine, version(DAY_2)) is Outcome.PENDING

    assert rows(clean_engine, artifacts) == before


def test_failure_older_than_the_published_version_is_ignored(
    clean_engine: Engine,
) -> None:
    publish(clean_engine, version(DAY_2))

    assert fail(clean_engine, version(DAY_1), withdraw=True) is Outcome.SKIPPED

    assert rows(clean_engine, pending_artifacts) == []
    assert rows(clean_engine, artifacts)[0].withdrawn_at is None


def test_old_version_does_not_resolve_a_newer_failure(clean_engine: Engine) -> None:
    fail(clean_engine, version(DAY_2))

    publish(clean_engine, version(DAY_1))

    assert rows(clean_engine, pending_artifacts)[0].status == "pending"


def test_withdrawal_keeps_the_row_until_a_valid_update(clean_engine: Engine) -> None:
    publish(clean_engine, version(DAY_1))
    [published] = rows(clean_engine, artifacts)

    fail(clean_engine, version(DAY_2), withdraw=True)
    [withdrawn] = rows(clean_engine, artifacts)
    assert withdrawn.id == published.id
    assert withdrawn.withdrawn_at is not None

    publish(clean_engine, version(DAY_2 + timedelta(days=1)))
    [restored] = rows(clean_engine, artifacts)
    assert restored.id == published.id
    assert restored.withdrawn_at is None


def test_reprocessing_an_old_version_does_not_undo_a_withdrawal(
    clean_engine: Engine,
) -> None:
    publish(clean_engine, version(DAY_1, 1))
    fail(clean_engine, version(DAY_2, 1), withdraw=True)

    publish(clean_engine, version(DAY_1, 1))
    assert rows(clean_engine, artifacts)[0].withdrawn_at is not None

    assert publish(clean_engine, version(DAY_1, 2)) is Outcome.UPDATED
    assert rows(clean_engine, artifacts)[0].withdrawn_at is not None


def test_simultaneous_ingestion_creates_one_row(clean_engine: Engine) -> None:
    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = [pool.submit(publish, clean_engine, version()) for _ in range(20)]
        outcomes = [future.result(timeout=10) for future in futures]

    assert outcomes.count(Outcome.INSERTED) == 1
    assert outcomes.count(Outcome.UNCHANGED) == 19
    assert len(rows(clean_engine, artifacts)) == 1


def test_stale_write_loses_to_a_newer_one_in_progress(clean_engine: Engine) -> None:
    publish(clean_engine, version(DAY_1), "Oldest")

    with ThreadPoolExecutor(max_workers=1) as pool:
        with clean_engine.begin() as other_process:
            other_process.execute(
                update(artifacts).values(
                    title="Newest", source_updated_at=DAY_2 + timedelta(days=1)
                )
            )
            stale = pool.submit(publish, clean_engine, version(DAY_2), "Stale")
            with pytest.raises(TimeoutError):
                stale.result(timeout=0.3)
        assert stale.result(timeout=10) is Outcome.SKIPPED

    assert rows(clean_engine, artifacts)[0].title == "Newest"

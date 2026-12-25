from datetime import UTC, datetime
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, Engine, insert, inspect, select
from sqlalchemy.exc import IntegrityError

from app.storage.tables import artifacts, pending_artifacts

NOW = datetime(2026, 12, 25, 10, tzinfo=UTC)

ARTIFACT = {
    "source": "met",
    "source_object_id": "1",
    "source_url": "https://example.org/1",
    "metadata_license": "CC0",
    "search_text": "Stamp seal",
    "raw_payload": {"objectID": 1},
    "processing_version": 1,
    "last_fetched_at": NOW,
}
PENDING = {
    "source": "met",
    "source_object_id": "1",
    "raw_payload": {"objectID": 1},
    "failure_reasons": ["mapping_failed"],
    "processing_version": 1,
    "fetched_at": NOW,
    "last_attempted_at": NOW,
}


def test_migrations_match_the_table_definitions(
    engine: Engine, alembic_config: Config
) -> None:
    command.check(alembic_config)


def test_migrations_can_be_undone_and_reapplied(
    engine: Engine, alembic_config: Config
) -> None:
    command.downgrade(alembic_config, "base")
    assert inspect(engine).get_table_names() == ["alembic_version"]

    command.upgrade(alembic_config, "head")
    assert set(inspect(engine).get_table_names()) == {
        "alembic_version",
        "artifacts",
        "pending_artifacts",
    }


def test_artifact_defaults(connection: Connection) -> None:
    connection.execute(insert(artifacts).values(ARTIFACT))
    row = connection.execute(select(artifacts)).one()

    assert row.id.version == 7
    assert row.materials == []
    assert row.motifs == []
    assert row.title is None
    assert row.withdrawn_at is None
    assert row.created_at.tzinfo is not None
    assert row.raw_payload == {"objectID": 1}


def test_pending_defaults(connection: Connection) -> None:
    connection.execute(insert(pending_artifacts).values(PENDING))
    row = connection.execute(select(pending_artifacts)).one()

    assert row.status == "pending"
    assert row.missing_fields == []
    assert row.failure_reasons == ["mapping_failed"]


@pytest.mark.parametrize(
    ("table", "row"),
    [(artifacts, ARTIFACT), (pending_artifacts, PENDING)],
    ids=["artifacts", "pending_artifacts"],
)
def test_one_row_per_source_object(
    connection: Connection, table: Any, row: dict[str, Any]
) -> None:
    connection.execute(insert(table).values(row))
    connection.execute(insert(table).values(row | {"source_object_id": "2"}))
    connection.execute(insert(table).values(row | {"source": "cleveland"}))

    with pytest.raises(IntegrityError, match="source_source_object_id"):
        connection.execute(insert(table).values(row))


@pytest.mark.parametrize(
    ("overrides", "constraint"),
    [
        ({"search_text": ""}, "search_text_not_blank"),
        ({"search_text": " \n\t"}, "search_text_not_blank"),
        ({"search_text": None}, "search_text"),
        ({"source_url": None}, "source_url"),
        ({"metadata_license": None}, "metadata_license"),
        ({"date_start": -1900, "date_end": -2600}, "dates_in_order"),
    ],
)
def test_database_refuses_invalid_artifacts(
    connection: Connection, overrides: dict[str, Any], constraint: str
) -> None:
    with pytest.raises(IntegrityError, match=constraint):
        connection.execute(insert(artifacts).values(ARTIFACT | overrides))


@pytest.mark.parametrize(
    "dates", [{"date_start": -2600}, {"date_start": -2600, "date_end": -1900}]
)
def test_unknown_or_ordered_dates_are_accepted(
    connection: Connection, dates: dict[str, int]
) -> None:
    connection.execute(insert(artifacts).values(ARTIFACT | dates))


def test_database_refuses_an_unknown_pending_status(connection: Connection) -> None:
    with pytest.raises(IntegrityError, match="status_is_known"):
        connection.execute(
            insert(pending_artifacts).values(PENDING | {"status": "maybe"})
        )

"""Write ingestion results to PostgreSQL.

A record has two versions: when the museum last changed it, and which version of
our code processed it. The rules here never let an older version replace a newer
one, however many ingestion processes run at once.
"""

import logging
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    ColumnElement,
    Connection,
    DateTime,
    Engine,
    Table,
    and_,
    case,
    exists,
    func,
    literal,
    literal_column,
    or_,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import insert

from app.domain.artifact import Artifact
from app.storage.tables import artifacts, pending_artifacts

logger = logging.getLogger(__name__)


class Outcome(StrEnum):
    INSERTED = "inserted"
    UPDATED = "updated"
    UNCHANGED = "unchanged"
    SKIPPED = "skipped"  # A newer version is already stored.
    PENDING = "pending"


@dataclass(frozen=True, kw_only=True)
class ReceivedVersion:
    """What we received from the source, and which version of it this is."""

    raw_payload: dict[str, Any]
    source_updated_at: datetime | None
    processing_version: int
    fetched_at: datetime


def save_artifact(
    engine: Engine, artifact: Artifact, version: ReceivedVersion
) -> Outcome:
    """Publish a valid artifact and resolve its pending row, in one transaction."""
    source, source_object_id = artifact.source.value, artifact.source_object_id
    with engine.begin() as connection:
        _lock_source_object(connection, source, source_object_id)
        _resolve_pending(connection, source, source_object_id, version)
        return _upsert_artifact(connection, artifact, version)


def save_pending(
    engine: Engine,
    *,
    source: str,
    source_object_id: str,
    version: ReceivedVersion,
    missing_fields: list[str],
    failure_reasons: list[str],
    withdraw: bool = False,
) -> Outcome:
    """Record a version that failed validation. Any published version stays.

    With withdraw=True the published version is also hidden from search, because
    we may no longer have the right to show it.
    """
    with engine.begin() as connection:
        _lock_source_object(connection, source, source_object_id)

        published_is_newer = connection.scalar(
            select(
                exists().where(
                    _is_source_object(artifacts, source, source_object_id),
                    _stored_is_newer(artifacts, version),
                )
            )
        )
        if published_is_newer:
            return Outcome.SKIPPED

        row = {
            "raw_payload": version.raw_payload,
            "missing_fields": missing_fields,
            "failure_reasons": failure_reasons,
            "status": "pending",
            "source_updated_at": version.source_updated_at,
            "processing_version": version.processing_version,
            "fetched_at": version.fetched_at,
            "last_attempted_at": func.now(),
        }
        saved = connection.execute(
            insert(pending_artifacts)
            .values(source=source, source_object_id=source_object_id, **row)
            .on_conflict_do_update(
                index_elements=["source", "source_object_id"],
                set_=row,
                where=_received_is_same_or_newer(pending_artifacts, version),
            )
            .returning(pending_artifacts.c.id)
        ).first()
        if saved is None:
            _warn_if_not_comparable(
                connection, pending_artifacts, source, source_object_id, version
            )
            return Outcome.SKIPPED

        if withdraw:
            connection.execute(
                update(artifacts)
                .where(
                    _is_source_object(artifacts, source, source_object_id),
                    artifacts.c.withdrawn_at.is_(None),
                )
                .values(withdrawn_at=func.now())
            )
        return Outcome.PENDING


def _lock_source_object(
    connection: Connection, source: str, source_object_id: str
) -> None:
    """Make writers of the same object take turns until the transaction ends.

    The unique constraints protect each table, but one decision can involve both.
    Searches are not affected.
    """
    key = func.hashtextextended(f"{source}:{source_object_id}", 0)
    connection.execute(select(func.pg_advisory_xact_lock(key)))


def _resolve_pending(
    connection: Connection, source: str, source_object_id: str, version: ReceivedVersion
) -> None:
    """Close the pending row, unless it describes a newer version that failed."""
    connection.execute(
        update(pending_artifacts)
        .where(
            _is_source_object(pending_artifacts, source, source_object_id),
            pending_artifacts.c.status == "pending",
            _received_is_same_or_newer(pending_artifacts, version),
        )
        .values(status="resolved")
    )


def _upsert_artifact(
    connection: Connection, artifact: Artifact, version: ReceivedVersion
) -> Outcome:
    source, source_object_id = artifact.source.value, artifact.source_object_id
    row = artifact.model_dump(mode="json") | {
        "raw_payload": version.raw_payload,
        "source_updated_at": version.source_updated_at,
        "processing_version": version.processing_version,
        "last_fetched_at": version.fetched_at,
    }
    newer_version_failed = exists().where(
        _is_source_object(pending_artifacts, source, source_object_id),
        pending_artifacts.c.status == "pending",
    )

    # The version check and the write are one statement, so no other process can
    # store a newer version between them.
    written = connection.execute(
        insert(artifacts)
        .values(row)
        .on_conflict_do_update(
            index_elements=["source", "source_object_id"],
            set_=row
            | {
                "updated_at": func.now(),
                # Publish a withdrawn record again only if no newer version failed.
                "withdrawn_at": case(
                    (newer_version_failed, artifacts.c.withdrawn_at), else_=None
                ),
            },
            where=_received_is_newer(artifacts, version),
        )
        # In PostgreSQL 18, "old" is the row before the write.
        .returning(literal_column("old.id IS NULL").label("is_new"))
    ).first()
    if written is not None:
        return Outcome.INSERTED if written.is_new else Outcome.UPDATED

    same = connection.execute(
        update(artifacts)
        .where(
            _is_source_object(artifacts, source, source_object_id),
            _is_same_version(artifacts, version),
        )
        .values(
            last_fetched_at=func.greatest(
                artifacts.c.last_fetched_at, version.fetched_at
            )
        )
        .returning(artifacts.c.id)
    ).first()
    if same is not None:
        return Outcome.UNCHANGED

    _warn_if_not_comparable(connection, artifacts, source, source_object_id, version)
    return Outcome.SKIPPED


def _is_source_object(
    table: Table, source: str, source_object_id: str
) -> ColumnElement[bool]:
    return and_(
        table.c.source == source, table.c.source_object_id == source_object_id
    )


# In the comparisons below, a missing source time is only equal to another missing
# one. Against a real time it is neither newer nor older, so nothing is replaced.


def _source_time(version: ReceivedVersion) -> ColumnElement[datetime]:
    return literal(version.source_updated_at, DateTime(timezone=True))


def _same_source_time(table: Table, version: ReceivedVersion) -> ColumnElement[bool]:
    return table.c.source_updated_at.is_not_distinct_from(_source_time(version))


def _received_is_newer(table: Table, version: ReceivedVersion) -> ColumnElement[bool]:
    return or_(
        table.c.source_updated_at < _source_time(version),
        and_(
            _same_source_time(table, version),
            table.c.processing_version < version.processing_version,
        ),
    )


def _is_same_version(table: Table, version: ReceivedVersion) -> ColumnElement[bool]:
    return and_(
        _same_source_time(table, version),
        table.c.processing_version == version.processing_version,
    )


def _received_is_same_or_newer(
    table: Table, version: ReceivedVersion
) -> ColumnElement[bool]:
    return or_(_received_is_newer(table, version), _is_same_version(table, version))


def _stored_is_newer(table: Table, version: ReceivedVersion) -> ColumnElement[bool]:
    return or_(
        table.c.source_updated_at > _source_time(version),
        and_(
            _same_source_time(table, version),
            table.c.processing_version > version.processing_version,
        ),
    )


def _warn_if_not_comparable(
    connection: Connection,
    table: Table,
    source: str,
    source_object_id: str,
    version: ReceivedVersion,
) -> None:
    stored = connection.scalar(
        select(table.c.source_updated_at).where(
            _is_source_object(table, source, source_object_id)
        )
    )
    if (stored is None) != (version.source_updated_at is None):
        logger.warning(
            "%s %s kept in %s: only one version has a source update time",
            source,
            source_object_id,
            table.name,
        )

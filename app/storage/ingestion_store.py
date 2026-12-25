"""Write ingestion results to PostgreSQL.

A record has two versions: when the museum last changed it, and which version of
our code processed it. The rules here never let an older version replace a newer
one, however many ingestion processes run at once.
"""

import logging
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any, NamedTuple

from sqlalchemy import (
    BigInteger,
    ColumnElement,
    Connection,
    DateTime,
    Engine,
    Integer,
    Table,
    Text,
    and_,
    case,
    column,
    exists,
    func,
    literal,
    literal_column,
    or_,
    select,
    tuple_,
    update,
)
from sqlalchemy.dialects.postgresql import ARRAY, insert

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


type SourceKey = tuple[str, str]
"""A source and its object ID."""


class _SqlVersion(NamedTuple):
    """The version of a received record, as SQL."""

    source_updated_at: ColumnElement[Any]
    processing_version: ColumnElement[Any]


def save_artifact(
    engine: Engine, artifact: Artifact, version: ReceivedVersion
) -> Outcome:
    """Publish a valid artifact and resolve its pending row, in one transaction."""
    [outcome] = save_artifacts(engine, [(artifact, version)])
    return outcome


def save_artifacts(
    engine: Engine, received: Sequence[tuple[Artifact, ReceivedVersion]]
) -> list[Outcome]:
    """Publish valid artifacts in one transaction. Return an outcome for each.

    Either all are saved or none are. An object may appear only once, because one
    statement cannot write the same row twice.
    """
    versions = {_key(artifact): version for artifact, version in received}
    if len(versions) != len(received):
        raise ValueError("the same object appears twice in one batch")
    if not versions:
        return []

    with engine.begin() as connection:
        _lock_source_objects(connection, versions)
        _resolve_pending(connection, versions)
        outcomes = _upsert_artifacts(connection, received)

        not_written = {k: v for k, v in versions.items() if k not in outcomes}
        if not_written:
            for key in _refresh_same_versions(connection, not_written):
                outcomes[key] = Outcome.UNCHANGED
                del not_written[key]
        if not_written:
            _warn_if_not_comparable(connection, artifacts, not_written)
    return [outcomes.get(key, Outcome.SKIPPED) for key in versions]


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
    received = _SqlVersion(
        literal(version.source_updated_at, DateTime(timezone=True)),
        literal(version.processing_version, Integer),
    )
    with engine.begin() as connection:
        _lock_source_objects(connection, [(source, source_object_id)])

        published_is_newer = connection.scalar(
            select(
                exists().where(
                    _is_source_object(artifacts, source, source_object_id),
                    _stored_is_newer(artifacts, received),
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
                where=_received_is_same_or_newer(pending_artifacts, received),
            )
            .returning(pending_artifacts.c.id)
        ).first()
        if saved is None:
            _warn_if_not_comparable(
                connection, pending_artifacts, {(source, source_object_id): version}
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


def _key(artifact: Artifact) -> SourceKey:
    return artifact.source.value, artifact.source_object_id


def _lock_source_objects(connection: Connection, keys: Collection[SourceKey]) -> None:
    """Make writers of the same objects take turns until the transaction ends.

    The unique constraints protect each table, but one decision can involve both.
    Searches are not affected. Every writer takes its locks in the same order, so
    two batches that share objects cannot wait for each other forever.
    """
    names = literal(
        [f"{source}:{object_id}" for source, object_id in keys], ARRAY(Text)
    )
    name = func.unnest(names).column_valued("name")
    lock = func.hashtextextended(name, 0, type_=BigInteger).label("lock")
    ordered = select(lock).order_by(lock).subquery()
    connection.execute(select(func.pg_advisory_xact_lock(ordered.c.lock)))


def _as_table(versions: dict[SourceKey, ReceivedVersion]) -> Any:
    """Send the versions as one array per column, so the SQL text never changes."""
    return func.unnest(
        literal([source for source, _ in versions], ARRAY(Text)),
        literal([object_id for _, object_id in versions], ARRAY(Text)),
        literal(
            [version.source_updated_at for version in versions.values()],
            ARRAY(DateTime(timezone=True)),
        ),
        literal(
            [version.processing_version for version in versions.values()],
            ARRAY(Integer),
        ),
        literal(
            [version.fetched_at for version in versions.values()],
            ARRAY(DateTime(timezone=True)),
        ),
    ).table_valued(
        column("source", Text),
        column("source_object_id", Text),
        column("source_updated_at", DateTime(timezone=True)),
        column("processing_version", Integer),
        column("fetched_at", DateTime(timezone=True)),
        name="received",
    )


def _resolve_pending(
    connection: Connection, versions: dict[SourceKey, ReceivedVersion]
) -> None:
    """Close the pending rows, except those that describe a newer failed version."""
    received = _as_table(versions).render_derived()
    connection.execute(
        update(pending_artifacts)
        .where(
            _is_source_object(
                pending_artifacts, received.c.source, received.c.source_object_id
            ),
            pending_artifacts.c.status == "pending",
            _received_is_same_or_newer(pending_artifacts, _sql_version(received.c)),
        )
        .values(status="resolved")
    )


def _upsert_artifacts(
    connection: Connection, received: Sequence[tuple[Artifact, ReceivedVersion]]
) -> dict[SourceKey, Outcome]:
    """Insert or replace artifacts. Return only those that were written."""
    rows = [
        artifact.model_dump(mode="json")
        | {
            "raw_payload": version.raw_payload,
            "source_updated_at": version.source_updated_at,
            "processing_version": version.processing_version,
            "last_fetched_at": version.fetched_at,
        }
        for artifact, version in received
    ]
    # Literal names mean the row being replaced. SQLAlchemy does not correlate inside
    # ON CONFLICT, so table columns would search all artifacts instead.
    newer_version_failed = exists().where(
        _is_source_object(
            pending_artifacts,
            literal_column("artifacts.source", Text),
            literal_column("artifacts.source_object_id", Text),
        ),
        pending_artifacts.c.status == "pending",
    )

    # The version check and the write are one statement, so no other process can
    # store a newer version between them.
    statement = insert(artifacts)
    written = connection.execute(
        statement.on_conflict_do_update(
            index_elements=["source", "source_object_id"],
            set_={name: statement.excluded[name] for name in rows[0]}
            | {
                "updated_at": func.now(),
                # Publish a withdrawn record again only if no newer version failed.
                "withdrawn_at": case(
                    (newer_version_failed, artifacts.c.withdrawn_at), else_=None
                ),
            },
            where=_received_is_newer(artifacts, _sql_version(statement.excluded)),
        ).returning(
            artifacts.c.source,
            artifacts.c.source_object_id,
            # In PostgreSQL 18, "old" is the row before the write.
            literal_column("old.id IS NULL").label("is_new"),
        ),
        rows,
    )
    return {
        (row.source, row.source_object_id): (
            Outcome.INSERTED if row.is_new else Outcome.UPDATED
        )
        for row in written
    }


def _refresh_same_versions(
    connection: Connection, versions: dict[SourceKey, ReceivedVersion]
) -> list[SourceKey]:
    """Update the fetch time where the same version is stored, and return those."""
    received = _as_table(versions).render_derived()
    refreshed = connection.execute(
        update(artifacts)
        .where(
            _is_source_object(
                artifacts, received.c.source, received.c.source_object_id
            ),
            _is_same_version(artifacts, _sql_version(received.c)),
        )
        .values(
            last_fetched_at=func.greatest(
                artifacts.c.last_fetched_at, received.c.fetched_at
            )
        )
        .returning(artifacts.c.source, artifacts.c.source_object_id)
    )
    return [(row.source, row.source_object_id) for row in refreshed]


def _is_source_object(
    table: Table,
    source: str | ColumnElement[str],
    source_object_id: str | ColumnElement[str],
) -> ColumnElement[bool]:
    return and_(
        table.c.source == source, table.c.source_object_id == source_object_id
    )


# In the comparisons below, a missing source time is only equal to another missing
# one. Against a real time it is neither newer nor older, so nothing is replaced.


def _sql_version(columns: Any) -> _SqlVersion:
    return _SqlVersion(columns.source_updated_at, columns.processing_version)


def _same_source_time(table: Table, version: _SqlVersion) -> ColumnElement[bool]:
    return table.c.source_updated_at.is_not_distinct_from(version.source_updated_at)


def _received_is_newer(table: Table, version: _SqlVersion) -> ColumnElement[bool]:
    return or_(
        table.c.source_updated_at < version.source_updated_at,
        and_(
            _same_source_time(table, version),
            table.c.processing_version < version.processing_version,
        ),
    )


def _is_same_version(table: Table, version: _SqlVersion) -> ColumnElement[bool]:
    return and_(
        _same_source_time(table, version),
        table.c.processing_version == version.processing_version,
    )


def _received_is_same_or_newer(
    table: Table, version: _SqlVersion
) -> ColumnElement[bool]:
    return or_(_received_is_newer(table, version), _is_same_version(table, version))


def _stored_is_newer(table: Table, version: _SqlVersion) -> ColumnElement[bool]:
    return or_(
        table.c.source_updated_at > version.source_updated_at,
        and_(
            _same_source_time(table, version),
            table.c.processing_version > version.processing_version,
        ),
    )


def _warn_if_not_comparable(
    connection: Connection, table: Table, versions: dict[SourceKey, ReceivedVersion]
) -> None:
    key = tuple_(table.c.source, table.c.source_object_id)
    stored = connection.execute(
        select(
            table.c.source, table.c.source_object_id, table.c.source_updated_at
        ).where(key.in_(list(versions)))
    )
    for source, source_object_id, source_updated_at in stored:
        received = versions[source, source_object_id]
        if (source_updated_at is None) != (received.source_updated_at is None):
            logger.warning(
                "%s %s kept in %s: only one version has a source update time",
                source,
                source_object_id,
                table.name,
            )

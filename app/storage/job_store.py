"""The durable to-do list for bulk loads, kept in PostgreSQL.

A job stays "waiting" until its record is saved, so a load that stops for any
reason continues where it left off when the same command runs again.
"""

from collections.abc import Iterator, Sequence
from contextlib import contextmanager, suppress
from datetime import date, datetime

from sqlalchemy import (
    Connection,
    Engine,
    Row,
    Text,
    func,
    literal,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import ARRAY, insert
from sqlalchemy.exc import DBAPIError

from app.storage.tables import ingestion_jobs, source_updates

MAX_ATTEMPTS = 5


class LoadAlreadyRunningError(Exception):
    """Another load of the same museum is running."""


@contextmanager
def only_load(engine: Engine, source: str) -> Iterator[None]:
    """Allow one load per museum, because two would double the request rate.

    PostgreSQL releases the lock when the connection closes, even after a crash.
    """
    with engine.connect() as connection:
        connection = connection.execution_options(isolation_level="AUTOCOMMIT")
        # Close this connection at the end, rather than reuse it with its lock.
        connection.detach()
        key = func.hashtextextended(f"load:{source}", 0)
        if not connection.scalar(select(func.pg_try_advisory_lock(key))):
            raise LoadAlreadyRunningError(f"another load of {source} is running")
        try:
            yield
        finally:
            # Closing the connection releases the lock too, but only a moment later.
            # If the connection is already broken, the lock is gone.
            with suppress(DBAPIError):
                connection.execute(select(func.pg_advisory_unlock(key)))


def add_jobs(engine: Engine, source: str, object_ids: Sequence[str]) -> list[str]:
    """Add new objects, give failed ones another try, and return those to fetch."""
    ids = literal(list(dict.fromkeys(object_ids)), ARRAY(Text))
    with engine.begin() as connection:
        connection.execute(
            insert(ingestion_jobs)
            .from_select(
                ["source", "source_object_id"],
                select(literal(source, Text), func.unnest(ids)),
            )
            .on_conflict_do_update(
                index_elements=["source", "source_object_id"],
                set_={"status": "waiting", "updated_at": func.now()},
                where=ingestion_jobs.c.status == "failed",
            )
        )
        waiting = set(
            connection.scalars(
                select(ingestion_jobs.c.source_object_id).where(
                    ingestion_jobs.c.source == source,
                    ingestion_jobs.c.source_object_id == func.any(ids),
                    ingestion_jobs.c.status == "waiting",
                )
            )
        )
    return [i for i in dict.fromkeys(object_ids) if i in waiting]


def finish_job(
    engine: Engine, source: str, source_object_id: str, error: str | None = None
) -> None:
    """Mark a job as done, or as failed if there is an error."""
    with engine.begin() as connection:
        connection.execute(
            update(ingestion_jobs)
            .where(
                ingestion_jobs.c.source == source,
                ingestion_jobs.c.source_object_id == source_object_id,
            )
            .values(
                status="done" if error is None else "failed",
                attempts=ingestion_jobs.c.attempts + 1,
                last_error=error,
                updated_at=func.now(),
            )
        )


def last_update(engine: Engine, source: str) -> Row[tuple[date, datetime | None]] | None:
    """Return changed_through and checked_at, or None before the first load."""
    with engine.connect() as connection:
        return connection.execute(
            select(source_updates.c.changed_through, source_updates.c.checked_at).where(
                source_updates.c.source == source
            )
        ).first()


def set_changed_through(engine: Engine, source: str, changed_through: date) -> None:
    """Record that all changes up to a date are stored. It never moves backwards."""
    with engine.begin() as connection:
        _advance(connection, source, changed_through)


def add_changed_jobs(
    engine: Engine, source: str, object_ids: Sequence[str], changed_through: date
) -> list[str]:
    """Queue changed objects, and return every unfinished job of this museum.

    Queueing and moving the date forward are one transaction, so a crash can never
    lose a change. Jobs that keep failing are given up after MAX_ATTEMPTS.
    """
    ids = literal(list(dict.fromkeys(object_ids)), ARRAY(Text))
    with engine.begin() as connection:
        connection.execute(
            insert(ingestion_jobs)
            .from_select(
                ["source", "source_object_id"],
                select(literal(source, Text), func.unnest(ids)),
            )
            .on_conflict_do_update(
                index_elements=["source", "source_object_id"],
                set_={"status": "waiting", "attempts": 0, "updated_at": func.now()},
            )
        )
        _advance(connection, source, changed_through)
        return list(
            connection.scalars(
                select(ingestion_jobs.c.source_object_id)
                .where(
                    ingestion_jobs.c.source == source,
                    ingestion_jobs.c.status != "done",
                    ingestion_jobs.c.attempts < MAX_ATTEMPTS,
                )
                .order_by(ingestion_jobs.c.updated_at)
            )
        )


def finish_update(engine: Engine, source: str) -> None:
    with engine.begin() as connection:
        connection.execute(
            update(source_updates)
            .where(source_updates.c.source == source)
            .values(checked_at=func.now())
        )


def _advance(connection: Connection, source: str, changed_through: date) -> None:
    connection.execute(
        insert(source_updates)
        .values(source=source, changed_through=changed_through)
        .on_conflict_do_update(
            index_elements=["source"],
            set_={"changed_through": changed_through},
            where=source_updates.c.changed_through < changed_through,
        )
    )

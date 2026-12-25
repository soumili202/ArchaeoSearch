"""Connect to PostgreSQL."""

from sqlalchemy import Engine, create_engine, inspect
from sqlalchemy.exc import OperationalError

from app.storage.tables import metadata


class DatabaseNotReadyError(Exception):
    """The database cannot be used yet. The message says how to fix it."""


def connect(url: str) -> Engine:
    """Return an engine after checking that the database is running and has tables."""
    engine = create_engine(url)
    try:
        existing = set(inspect(engine).get_table_names())
    except OperationalError as error:
        engine.dispose()
        raise DatabaseNotReadyError(
            f"cannot connect to PostgreSQL. If it is not running, start it with: "
            f"docker compose up -d --wait\n{error.orig}"
        ) from error

    if not existing.issuperset(metadata.tables):
        engine.dispose()
        raise DatabaseNotReadyError(
            "the tables do not exist. Create them with: "
            "uv run --env-file .env alembic upgrade head"
        )
    return engine

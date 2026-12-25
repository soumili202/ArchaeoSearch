"""A real PostgreSQL database, rebuilt from the migrations for every test run."""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, Engine, create_engine, make_url, text
from sqlalchemy.exc import OperationalError

from app.storage.tables import metadata

# Matches compose.yaml, with a separate database so tests never touch real data.
TEST_DATABASE_URL = make_url(
    os.environ.get(
        "TEST_DATABASE_URL",
        "postgresql+psycopg://archaeosearch:local-dev-only@127.0.0.1:5432/archaeosearch_test",
    )
)


@pytest.fixture(scope="session")
def alembic_config() -> Iterator[Config]:
    """Alembic settings that point at an empty test database."""
    name = TEST_DATABASE_URL.database or ""
    if not name.endswith("_test"):
        pytest.exit(f"Refusing to erase {name!r}: its name must end in _test", 1)

    server = create_engine(
        TEST_DATABASE_URL.set(database="postgres"), isolation_level="AUTOCOMMIT"
    )
    try:
        with server.connect() as connection:
            quoted = server.dialect.identifier_preparer.quote(name)
            connection.execute(text(f"DROP DATABASE IF EXISTS {quoted} WITH (FORCE)"))
            connection.execute(text(f"CREATE DATABASE {quoted}"))
    except OperationalError as error:
        pytest.fail(
            "PostgreSQL is not reachable. Start it with: docker compose up -d --wait"
            f"\n{error.orig}",
            pytrace=False,
        )
    finally:
        server.dispose()

    with pytest.MonkeyPatch.context() as patch:
        patch.setenv(
            "DATABASE_URL", TEST_DATABASE_URL.render_as_string(hide_password=False)
        )
        yield Config(Path(__file__).parents[2] / "alembic.ini")


@pytest.fixture(scope="session")
def engine(alembic_config: Config) -> Iterator[Engine]:
    command.upgrade(alembic_config, "head")
    engine = create_engine(TEST_DATABASE_URL)
    yield engine
    engine.dispose()


@pytest.fixture
def connection(engine: Engine) -> Iterator[Connection]:
    """A connection whose changes are undone after the test."""
    with engine.connect() as connection:
        yield connection
        connection.rollback()


@pytest.fixture
def clean_engine(engine: Engine) -> Iterator[Engine]:
    """An engine for tests that commit. The tables are emptied afterwards."""
    yield engine
    with engine.begin() as connection:
        for table in metadata.sorted_tables:
            connection.execute(table.delete())

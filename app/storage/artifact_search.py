"""Search published artifacts. Only the artifacts table is ever read here."""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import Engine, Row, func, select

from app.storage.tables import artifacts


def search_artifacts(
    engine: Engine, words: Sequence[str], limit: int, offset: int
) -> tuple[Sequence[Row[Any]], int]:
    """Return one page of artifacts that contain every word, and the total count."""
    matches = [
        artifacts.c.withdrawn_at.is_(None),
        # autoescape makes "%" and "_" ordinary characters.
        *(artifacts.c.search_text.icontains(word, autoescape=True) for word in words),
    ]
    page = (
        select(artifacts)
        .where(*matches)
        .order_by(artifacts.c.title, artifacts.c.id)
        .limit(limit)
        .offset(offset)
    )
    count = select(func.count()).select_from(artifacts).where(*matches)
    with engine.connect().execution_options(
        # Both queries see the same moment, even while ingestion is writing.
        isolation_level="REPEATABLE READ"
    ) as connection:
        return connection.execute(page).all(), connection.scalar(count) or 0

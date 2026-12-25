"""Read published artifacts. Pending records are never read here."""

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import Engine, Row, func, select

from app.storage.tables import artifacts, source_updates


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


def get_artifact(engine: Engine, artifact_id: UUID) -> Row[Any] | None:
    """Return one published artifact, or None if it is unknown or withdrawn."""
    with engine.connect() as connection:
        return connection.execute(
            select(artifacts).where(
                artifacts.c.id == artifact_id, artifacts.c.withdrawn_at.is_(None)
            )
        ).first()


def summarize_collection(engine: Engine) -> Row[Any]:
    """Return artifacts, with_images and last_checked."""
    last_checked = select(func.max(source_updates.c.checked_at)).scalar_subquery()
    with engine.connect() as connection:
        return connection.execute(
            select(
                func.count().label("artifacts"),
                func.count(artifacts.c.image_url).label("with_images"),
                last_checked.label("last_checked"),
            ).where(artifacts.c.withdrawn_at.is_(None))
        ).one()

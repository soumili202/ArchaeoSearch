"""Facts about the collection as a whole."""

from fastapi import APIRouter

from app.routers.dependencies import DatabaseEngine
from app.schemas import CollectionSummary
from app.storage.artifact_search import summarize_collection

router = APIRouter(prefix="/api/v1/collection", tags=["collection"])


@router.get("", summary="Describe the collection")
def describe(engine: DatabaseEngine) -> CollectionSummary:
    """Count the searchable artifacts, and say when museums were last checked."""
    row = summarize_collection(engine)
    return CollectionSummary(
        artifacts=row.artifacts,
        with_images=row.with_images,
        last_checked=row.last_checked,
    )

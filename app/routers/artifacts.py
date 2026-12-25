"""Search artifacts, and read one."""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from pydantic import StringConstraints
from sqlalchemy import Row

from app.routers.dependencies import DatabaseEngine
from app.schemas import (
    ArtifactDetail,
    ArtifactItem,
    ArtifactPage,
    ImageInfo,
    SourceInfo,
)
from app.storage.artifact_search import get_artifact, search_artifacts

router = APIRouter(prefix="/api/v1/artifacts", tags=["artifacts"])


@router.get("", summary="Search artifacts")
def search(
    engine: DatabaseEngine,
    q: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=200),
        # PostgreSQL text cannot contain a NUL character.
        Query(
            description="Words to find. Every word must appear.",
            examples=["unicorn seal"],
            pattern=r"^[^\x00]*$",
        ),
    ],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> ArtifactPage:
    """Find artifacts whose catalogue text contains every word, ignoring case."""
    rows, total = search_artifacts(engine, q.split(), limit, offset)
    return ArtifactPage(
        items=[_item(row) for row in rows], total=total, limit=limit, offset=offset
    )


@router.get(
    "/{artifact_id}",
    summary="Read one artifact",
    responses={404: {"description": "No such artifact"}},
)
def read(engine: DatabaseEngine, artifact_id: UUID) -> ArtifactDetail:
    """Return everything we show about one artifact."""
    row = get_artifact(engine, artifact_id)
    if row is None:
        raise HTTPException(404, "No such artifact.")
    return ArtifactDetail(
        **_item(row).model_dump(),
        description=row.description,
        dimensions=row.dimensions_raw,
        source_updated_at=row.source_updated_at,
    )


def _item(row: Row[Any]) -> ArtifactItem:
    return ArtifactItem(
        id=row.id,
        title=row.title,
        artifact_type=row.artifact_type,
        civilization=row.civilization,
        period=row.period,
        date_start=row.date_start,
        date_end=row.date_end,
        material=row.material_raw,
        motifs=row.motifs,
        source=SourceInfo(
            name=row.source,
            object_id=row.source_object_id,
            url=row.source_url,
            metadata_license=row.metadata_license,
        ),
        image=ImageInfo(url=row.image_url, rights=row.image_rights)
        if row.image_url
        else None,
    )

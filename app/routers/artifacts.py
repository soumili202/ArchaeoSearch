"""Search endpoint for artifacts."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import StringConstraints
from sqlalchemy import Engine, Row

from app.schemas import ArtifactItem, ArtifactPage, ImageInfo, SourceInfo
from app.storage.artifact_search import search_artifacts

router = APIRouter(prefix="/api/v1/artifacts", tags=["artifacts"])


def get_engine(request: Request) -> Engine:
    return request.app.state.engine


@router.get("", summary="Search artifacts")
def search(
    engine: Annotated[Engine, Depends(get_engine)],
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

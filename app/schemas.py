"""The public JSON shapes. Unknown values are null rather than left out."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class SourceInfo(BaseModel):
    name: str
    object_id: str
    url: str
    metadata_license: str


class ImageInfo(BaseModel):
    url: str
    rights: str | None


class ArtifactItem(BaseModel):
    id: UUID
    title: str | None
    artifact_type: str | None
    civilization: str | None
    period: str | None
    date_start: int | None
    date_end: int | None
    material: str | None
    motifs: list[str]
    source: SourceInfo
    image: ImageInfo | None


class ArtifactDetail(ArtifactItem):
    description: str | None
    dimensions: str | None
    source_updated_at: datetime | None


class ArtifactPage(BaseModel):
    items: list[ArtifactItem]
    total: int
    limit: int
    offset: int


class CollectionSummary(BaseModel):
    artifacts: int
    with_images: int
    last_checked: datetime | None

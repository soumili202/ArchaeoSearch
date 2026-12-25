from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class Source(StrEnum):
    MET = "met"
    CLEVELAND = "cleveland"


class Artifact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: Source = Field(description="The source of the artifact")
    source_object_id: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1)
    ] = Field(
        description="The unique identifier of the artifact in the source system"
    )
    source_url: str | None = Field(
        None, description="The URL of the artifact in the source system"
    )
    title: str | None = Field(None, description="The title of the artifact")
    description: str | None = Field(None, description="The description of the artifact")
    artifact_type: str | None = Field(None, description="The type of the artifact")
    civilization: str | None = Field(
        None, description="The civilization associated with the artifact"
    )
    period: str | None = Field(
        None, description="The period associated with the artifact"
    )
    date_start: int | None = Field(
        None, description="The starting year associated with the artifact"
    )
    date_end: int | None = Field(
        None, description="The ending year associated with the artifact"
    )
    material_raw: str | None = Field(
        None, description="The material in the source's own words"
    )
    materials: list[str] = Field(
        default_factory=list,
        description="Recognized materials derived from material_raw",
    )
    motifs: list[str] = Field(
        default_factory=list,
        description="Subject terms provided by the source",
    )
    dimensions_raw: str | None = Field(
        None, description="The dimensions in the source's own words"
    )
    image_url: str | None = Field(
        None, description="The URL of the image of the artifact"
    )
    metadata_license: str | None = Field(
        None, description="The license of the metadata of the artifact"
    )
    image_rights: str | None = Field(
        None, description="The rights of the image of the artifact"
    )
    search_text: str = Field(
        "", description="Generated text for keyword search, empty until its stage runs"
    )

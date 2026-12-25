from typing import Annotated, Any

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
)

from app.domain.artifact import Source


class RawRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: Source = Field(description="The source of the raw record")
    source_object_id: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1)
    ] = Field(
        description="The unique identifier of the raw record in the source system"
    )
    source_updated_at: AwareDatetime | None = Field(
        default=None,
        description="The timestamp when the raw record was last updated in the source system",
    )
    fetched_at: AwareDatetime = Field(
        description="The timestamp when the raw record was fetched from the source system"
    )
    raw_payload: dict[str, Any] = Field(
        description="The raw payload of the record as fetched from the source system"
    )

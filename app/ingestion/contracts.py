from enum import StrEnum
from typing import Annotated, Any, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from app.domain.artifact import Artifact, Source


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


class ValidationStatus(StrEnum):
    READY = "ready"
    PENDING = "pending"


class FailureReason(StrEnum):
    """Stable codes. They are stored, so do not rename them."""

    INVALID_SOURCE = "invalid_source"
    INVALID_SOURCE_OBJECT_ID = "invalid_source_object_id"
    INVALID_SOURCE_URL = "invalid_source_url"
    INCOMPATIBLE_METADATA_LICENSE = "incompatible_metadata_license"
    NO_MEANINGFUL_SEARCH_TEXT = "no_meaningful_search_text"
    INVALID_DATE_RANGE = "invalid_date_range"
    MAPPING_FAILED = "mapping_failed"


class ValidationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ValidationStatus = Field(description="Whether the artifact can be published")
    artifact: Artifact | None = Field(
        default=None, description="The artifact, absent only if mapping failed"
    )
    missing_fields: list[str] = Field(
        default_factory=list, description="Required artifact fields that are absent"
    )
    failure_reasons: list[FailureReason] = Field(
        default_factory=list, description="Every reason the record is not ready"
    )

    @model_validator(mode="after")
    def _status_matches_the_evidence(self) -> Self:
        if self.status is ValidationStatus.READY:
            if self.artifact is None or self.missing_fields or self.failure_reasons:
                raise ValueError("a ready result needs an artifact and no problems")
        elif not self.failure_reasons:
            raise ValueError("a pending result needs at least one failure reason")
        return self

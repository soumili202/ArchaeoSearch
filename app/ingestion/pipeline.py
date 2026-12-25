"""Run the processing stages in order. Nothing here uses a network or database."""

from collections.abc import Callable

from pydantic import ValidationError

from app.domain.artifact import Artifact, Source
from app.ingestion.contracts import (
    FailureReason,
    RawRecord,
    ValidationResult,
    ValidationStatus,
)
from app.ingestion.search_text import build_search_text
from app.ingestion.sources.met.mapper import map_met_record
from app.ingestion.validation import validate_artifact

_MAPPERS: dict[Source, Callable[[RawRecord], Artifact]] = {
    Source.MET: map_met_record,
}


def process_record(record: RawRecord) -> ValidationResult:
    """Turn a raw record into a decision: ready, or pending with its reasons."""
    mapper = _MAPPERS[record.source]
    try:
        artifact = mapper(record)
    except ValidationError:
        return ValidationResult(
            status=ValidationStatus.PENDING,
            failure_reasons=[FailureReason.MAPPING_FAILED],
        )

    artifact = artifact.model_copy(update={"search_text": build_search_text(artifact)})
    return validate_artifact(record, artifact)

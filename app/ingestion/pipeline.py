"""Run the processing stages in order, then store the decision."""

from collections.abc import Callable, Sequence

from pydantic import ValidationError
from sqlalchemy import Engine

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
from app.storage.ingestion_store import (
    Outcome,
    ReceivedVersion,
    save_artifact,
    save_artifacts,
    save_pending,
)

# Increase this when a change to mapping, normalization, search text or validation
# could alter a stored result. Otherwise stored records never receive the change.
PROCESSING_VERSION = 1

_MAPPERS: dict[Source, Callable[[RawRecord], Artifact]] = {
    Source.MET: map_met_record,
}


def process_record(record: RawRecord) -> ValidationResult:
    """Turn a raw record into a decision: ready, or pending with its reasons.

    This uses no network or database, so no transaction is open while it runs.
    """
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


def store_result(
    engine: Engine, record: RawRecord, result: ValidationResult
) -> Outcome:
    """Save the decision about a record in its own short transaction."""
    version = _version(record)
    if result.status is ValidationStatus.READY and result.artifact is not None:
        return save_artifact(engine, result.artifact, version)

    return save_pending(
        engine,
        source=record.source.value,
        source_object_id=record.source_object_id,
        version=version,
        missing_fields=result.missing_fields,
        failure_reasons=[reason.value for reason in result.failure_reasons],
        # Without a licence we accept, we may not keep showing the old version.
        withdraw=FailureReason.INCOMPATIBLE_METADATA_LICENSE in result.failure_reasons,
    )


def store_ready(
    engine: Engine, ready: Sequence[tuple[RawRecord, Artifact]]
) -> list[Outcome]:
    """Save records that passed validation, all in one transaction or not at all."""
    return save_artifacts(
        engine, [(artifact, _version(record)) for record, artifact in ready]
    )


def _version(record: RawRecord) -> ReceivedVersion:
    return ReceivedVersion(
        raw_payload=record.raw_payload,
        source_updated_at=record.source_updated_at,
        processing_version=PROCESSING_VERSION,
        fetched_at=record.fetched_at,
    )

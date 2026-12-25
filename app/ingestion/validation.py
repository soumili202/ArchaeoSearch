"""Decide whether an artifact is ready to publish or must stay pending."""

from pydantic import HttpUrl, TypeAdapter, ValidationError

from app.domain.artifact import Artifact
from app.ingestion.contracts import (
    FailureReason,
    RawRecord,
    ValidationResult,
    ValidationStatus,
)
from app.ingestion.normalization import clean_list, clean_text

COMPATIBLE_METADATA_LICENSES = frozenset({"CC0"})

_REQUIRED_TEXT_FIELDS = ("source_url", "metadata_license")
_HTTP_URL = TypeAdapter(HttpUrl)


def validate_artifact(record: RawRecord, artifact: Artifact) -> ValidationResult:
    """Check every rule, and report every problem rather than only the first.

    The raw record says what was requested, so an artifact that describes a
    different object is refused.
    """
    checks = {
        FailureReason.INVALID_SOURCE: artifact.source == record.source,
        FailureReason.INVALID_SOURCE_OBJECT_ID: (
            artifact.source_object_id == record.source_object_id
        ),
        FailureReason.INVALID_SOURCE_URL: _is_web_address(artifact.source_url),
        FailureReason.INCOMPATIBLE_METADATA_LICENSE: (
            artifact.metadata_license in COMPATIBLE_METADATA_LICENSES
        ),
        FailureReason.NO_MEANINGFUL_SEARCH_TEXT: _has_meaningful_search_text(artifact),
        FailureReason.INVALID_DATE_RANGE: _dates_are_in_order(artifact),
    }
    failure_reasons = [reason for reason, passed in checks.items() if not passed]

    return ValidationResult(
        status=ValidationStatus.PENDING if failure_reasons else ValidationStatus.READY,
        artifact=artifact,
        missing_fields=[
            field
            for field in _REQUIRED_TEXT_FIELDS
            if clean_text(getattr(artifact, field)) is None
        ],
        failure_reasons=failure_reasons,
    )


def _is_web_address(url: str | None) -> bool:
    try:
        _HTTP_URL.validate_python(url)
    except ValidationError:
        return False
    return True


def _has_meaningful_search_text(artifact: Artifact) -> bool:
    """Context such as "Indus" fits thousands of objects, so it is not enough."""
    describes_the_object = clean_list(
        [
            artifact.title,
            artifact.description,
            artifact.artifact_type,
            *artifact.motifs,
        ]
    )
    return bool(describes_the_object) and clean_text(artifact.search_text) is not None


def _dates_are_in_order(artifact: Artifact) -> bool:
    if artifact.date_start is None or artifact.date_end is None:
        return True
    return artifact.date_start <= artifact.date_end

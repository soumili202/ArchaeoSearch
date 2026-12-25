from typing import Any

import pytest
from pydantic import ValidationError

from app.domain.artifact import Artifact, Source
from app.ingestion.contracts import (
    FailureReason,
    RawRecord,
    ValidationResult,
    ValidationStatus,
)
from app.ingestion.search_text import build_search_text
from app.ingestion.validation import validate_artifact

RECORD = RawRecord(
    source=Source.MET,
    source_object_id="1",
    fetched_at="2026-12-25T10:00:00Z",
    raw_payload={},
)


def validate(**overrides: Any) -> ValidationResult:
    """Validate an otherwise valid artifact with the given fields replaced."""
    fields = {
        "source": Source.MET,
        "source_object_id": "1",
        "source_url": "https://example.org/1",
        "title": "Stamp seal",
        "metadata_license": "CC0",
    }
    artifact = Artifact(**(fields | overrides))
    artifact.search_text = build_search_text(artifact)
    return validate_artifact(RECORD, artifact)


def test_valid_artifact_is_ready() -> None:
    result = validate()

    assert result.status is ValidationStatus.READY
    assert result.failure_reasons == []
    assert result.missing_fields == []


@pytest.mark.parametrize(
    ("overrides", "reason", "missing"),
    [
        ({"source": Source.CLEVELAND}, "invalid_source", []),
        ({"source_object_id": "2"}, "invalid_source_object_id", []),
        ({"source_url": None}, "invalid_source_url", ["source_url"]),
        ({"source_url": " "}, "invalid_source_url", ["source_url"]),
        ({"source_url": "not a url"}, "invalid_source_url", []),
        ({"source_url": "ftp://example.org/1"}, "invalid_source_url", []),
        ({"source_url": "javascript:alert(1)"}, "invalid_source_url", []),
        (
            {"metadata_license": None},
            "incompatible_metadata_license",
            ["metadata_license"],
        ),
        (
            {"metadata_license": "All rights reserved"},
            "incompatible_metadata_license",
            [],
        ),
        ({"title": None}, "no_meaningful_search_text", []),
        ({"date_start": -1900, "date_end": -2600}, "invalid_date_range", []),
    ],
)
def test_each_rule_makes_the_record_pending(
    overrides: dict[str, Any], reason: str, missing: list[str]
) -> None:
    result = validate(**overrides)

    assert result.status is ValidationStatus.PENDING
    assert result.failure_reasons == [reason]
    assert result.missing_fields == missing


@pytest.mark.parametrize(
    "known",
    [
        {"title": "Seal with Unicorn and Inscription"},
        {"description": "A square seal"},
        {"artifact_type": "Stamp seal"},
        {"motifs": ["Unicorns"]},
    ],
)
def test_one_object_level_field_is_enough(known: dict[str, Any]) -> None:
    assert validate(**({"title": None} | known)).status is ValidationStatus.READY


def test_context_alone_is_not_enough() -> None:
    result = validate(
        title=None,
        civilization="Indus",
        period="Mature Harappan",
        material_raw="Steatite",
        materials=["steatite"],
    )

    assert result.failure_reasons == [FailureReason.NO_MEANINGFUL_SEARCH_TEXT]


def test_artifact_without_generated_search_text_is_not_ready() -> None:
    artifact = Artifact(
        source=Source.MET,
        source_object_id="1",
        source_url="https://example.org/1",
        title="Stamp seal",
        metadata_license="CC0",
    )

    result = validate_artifact(RECORD, artifact)

    assert result.failure_reasons == [FailureReason.NO_MEANINGFUL_SEARCH_TEXT]


@pytest.mark.parametrize(
    "dates",
    [
        {"date_start": -2600},
        {"date_end": -1900},
        {"date_start": -2600, "date_end": -2600},
        {"date_start": -100, "date_end": 100},
    ],
)
def test_partial_or_ordered_dates_are_accepted(dates: dict[str, int]) -> None:
    assert validate(**dates).status is ValidationStatus.READY


def test_every_problem_is_reported() -> None:
    result = validate(
        source_url=None, metadata_license=None, title=None, date_start=1, date_end=0
    )

    assert result.failure_reasons == [
        FailureReason.INVALID_SOURCE_URL,
        FailureReason.INCOMPATIBLE_METADATA_LICENSE,
        FailureReason.NO_MEANINGFUL_SEARCH_TEXT,
        FailureReason.INVALID_DATE_RANGE,
    ]
    assert result.missing_fields == ["source_url", "metadata_license"]


@pytest.mark.parametrize(
    "contradiction",
    [
        {"status": "ready"},
        {"status": "pending"},
        {
            "status": "ready",
            "artifact": {"source": "met", "source_object_id": "1"},
            "failure_reasons": ["invalid_source_url"],
        },
    ],
)
def test_contradictory_results_cannot_be_created(contradiction: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        ValidationResult.model_validate(contradiction)

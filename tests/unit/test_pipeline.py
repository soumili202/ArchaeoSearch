import pytest

from app.ingestion.contracts import FailureReason, ValidationResult, ValidationStatus
from app.ingestion.pipeline import process_record
from tests.met_records import invalid_met_record, met_record

SEEDS = (324062, 324063, 324064, 324065)


@pytest.mark.parametrize("object_id", SEEDS)
def test_seeds_are_ready(object_id: int) -> None:
    result = process_record(met_record(object_id))

    assert result.status is ValidationStatus.READY
    assert result.failure_reasons == []


def test_search_text_of_a_real_record() -> None:
    artifact = process_record(met_record(324064)).artifact

    assert artifact is not None
    assert artifact.search_text == (
        "Stamp seal fragment: unicorn and incense-burner (?), inscription\n"
        "Stamp seal\n"
        "Unicorns\n"
        "Incense Burners\n"
        "Indus\n"
        "Mature Harappan\n"
        "Steatite, burnt\n"
        "steatite"
    )


def test_only_the_unicorn_seals_mention_a_unicorn() -> None:
    matches = [
        object_id
        for object_id in SEEDS
        if (artifact := process_record(met_record(object_id)).artifact)
        and "unicorn" in artifact.search_text.lower()
    ]

    assert matches == [324062, 324064]


def test_invalid_record_is_pending_with_its_reason() -> None:
    result = process_record(invalid_met_record())

    assert result.status is ValidationStatus.PENDING
    assert result.failure_reasons == [FailureReason.NO_MEANINGFUL_SEARCH_TEXT]
    assert result.artifact is not None
    assert result.artifact.civilization == "Indus"


def test_payload_for_another_object_is_pending() -> None:
    result = process_record(met_record(324062, objectID=324063))

    assert result.failure_reasons == [FailureReason.INVALID_SOURCE_OBJECT_ID]


def test_unexpected_structure_is_pending() -> None:
    result = process_record(met_record(324062, title=["a", "list"]))

    assert result.status is ValidationStatus.PENDING
    assert result.artifact is None
    assert result.failure_reasons == [FailureReason.MAPPING_FAILED]


@pytest.mark.parametrize(
    "record",
    [met_record(324064), invalid_met_record(), met_record(324062, objectID=None)],
    ids=["ready", "pending", "mapping-failed"],
)
def test_result_survives_json(record) -> None:
    result = process_record(record)

    assert ValidationResult.model_validate_json(result.model_dump_json()) == result

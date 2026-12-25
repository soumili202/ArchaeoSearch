from typing import Any

import pytest
from pydantic import ValidationError

from app.ingestion.contracts import RawRecord


def raw_record_data(**overrides: Any) -> dict[str, Any]:
    """Return valid RawRecord input, with any given fields replaced."""
    data: dict[str, Any] = {
        "source": "met",
        "source_object_id": "324062",
        "source_updated_at": "2025-01-29T04:54:03.16Z",
        "fetched_at": "2026-12-25T10:00:00Z",
        "raw_payload": {
            "objectID": 324062,
            "title": "Stamp seal and modern impression: unicorn and incense burner (?)",
            "objectBeginDate": -2600,
            "tags": [{"term": "Unicorns"}],
            "constituents": None,
        },
    }
    return data | overrides


def assert_rejected(field: str, data: dict[str, Any]) -> None:
    """Check that validation fails because of the given field and nothing else."""
    with pytest.raises(ValidationError) as error:
        RawRecord.model_validate(data)
    assert {e["loc"][0] for e in error.value.errors()} == {field}


def test_survives_json_round_trip() -> None:
    record = RawRecord.model_validate(raw_record_data())

    restored = RawRecord.model_validate_json(record.model_dump_json())

    assert restored == record
    assert restored.raw_payload == raw_record_data()["raw_payload"]


def test_source_updated_at_is_optional() -> None:
    data = raw_record_data()
    del data["source_updated_at"]

    assert RawRecord.model_validate(data).source_updated_at is None


def test_object_id_is_trimmed() -> None:
    record = RawRecord.model_validate(raw_record_data(source_object_id=" 324062 "))

    assert record.source_object_id == "324062"


@pytest.mark.parametrize("object_id", ["", "   ", "\n\t"])
def test_blank_object_id_is_rejected(object_id: str) -> None:
    assert_rejected("source_object_id", raw_record_data(source_object_id=object_id))


def test_unknown_source_is_rejected() -> None:
    assert_rejected("source", raw_record_data(source="louvre"))


@pytest.mark.parametrize("field", ["fetched_at", "source_updated_at"])
def test_time_without_timezone_is_rejected(field: str) -> None:
    assert_rejected(field, raw_record_data(**{field: "2026-12-25T10:00:00"}))


@pytest.mark.parametrize(
    "field", ["source", "source_object_id", "fetched_at", "raw_payload"]
)
def test_required_field_cannot_be_missing(field: str) -> None:
    data = raw_record_data()
    del data[field]

    assert_rejected(field, data)


def test_payload_must_be_a_json_object() -> None:
    assert_rejected("raw_payload", raw_record_data(raw_payload=["not", "an", "object"]))


def test_misspelled_field_is_rejected() -> None:
    assert_rejected(
        "source_update_at",
        raw_record_data(source_update_at="2025-01-29T04:54:03.16Z"),
    )

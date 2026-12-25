from typing import Any

import pytest
from pydantic import ValidationError

from app.domain.artifact import Artifact, Source
from app.ingestion import contracts

OPTIONAL_FIELDS = [
    "source_url",
    "title",
    "description",
    "artifact_type",
    "civilization",
    "period",
    "date_start",
    "date_end",
    "material_raw",
    "dimensions_raw",
    "image_url",
    "metadata_license",
    "image_rights",
]


def minimal_data(**overrides: Any) -> dict[str, Any]:
    """Return only the fields every artifact must have, plus any overrides."""
    return {"source": "met", "source_object_id": "324064"} | overrides


def test_full_artifact_survives_json_round_trip() -> None:
    artifact = Artifact.model_validate(
        minimal_data(
            source_url="https://www.metmuseum.org/art/collection/search/324064",
            title="Stamp seal fragment: unicorn and incense-burner (?), inscription",
            description="An example description",
            artifact_type="Stamp seal",
            civilization="Indus",
            period="Mature Harappan",
            date_start=-2600,
            date_end=-1900,
            material_raw="Steatite, burnt",
            materials=["steatite"],
            motifs=["Unicorns", "Incense Burners"],
            dimensions_raw="Seal Face: 3.87 x 3.87 cm Height: 1.97 cm",
            image_url="https://images.metmuseum.org/CRDImages/an/original/ss49_40_3.jpg",
            metadata_license="CC0",
            image_rights="public_domain",
            search_text="Stamp seal fragment",
        )
    )

    assert Artifact.model_validate_json(artifact.model_dump_json()) == artifact


@pytest.mark.parametrize("field", OPTIONAL_FIELDS)
def test_unknown_value_is_none(field: str) -> None:
    artifact = Artifact.model_validate(minimal_data())

    assert getattr(artifact, field) is None


def test_lists_and_search_text_start_empty() -> None:
    artifact = Artifact.model_validate(minimal_data())

    assert artifact.materials == []
    assert artifact.motifs == []
    assert artifact.search_text == ""


def test_artifacts_do_not_share_lists() -> None:
    first = Artifact.model_validate(minimal_data())
    second = Artifact.model_validate(minimal_data())

    first.motifs.append("Unicorns")

    assert second.motifs == []


@pytest.mark.parametrize("field", ["source", "source_object_id"])
def test_identity_is_required(field: str) -> None:
    data = minimal_data()
    del data[field]

    with pytest.raises(ValidationError):
        Artifact.model_validate(data)


def test_misspelled_field_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Artifact.model_validate(minimal_data(titel="Stamp seal"))


def test_source_is_defined_once() -> None:
    assert contracts.Source is Source

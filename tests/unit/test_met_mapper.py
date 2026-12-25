from typing import Any

import pytest
from pydantic import ValidationError

from app.domain.artifact import Artifact, Source
from app.ingestion.sources.met.mapper import map_met_record
from tests.met_records import met_record


def test_full_record_is_mapped() -> None:
    assert map_met_record(met_record(324064)) == Artifact(
        source=Source.MET,
        source_object_id="324064",
        source_url="https://www.metmuseum.org/art/collection/search/324064",
        title="Stamp seal fragment: unicorn and incense-burner (?), inscription",
        description=None,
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
        search_text="",
    )


@pytest.mark.parametrize(
    ("object_id", "title", "material_raw", "motifs", "dates"),
    [
        (
            324062,
            "Stamp seal and modern impression: unicorn and incense burner (?)",
            "Burnt steatite",
            ["Unicorns"],
            (-2600, -1900),
        ),
        (
            324063,
            "Stamp seal: buffalo with incense burner (?)",
            "Steatite, burnt, glazed",
            ["Buffalos"],
            (-2600, -1900),
        ),
        (
            324065,
            "Bar-shaped rectangular plaque seal",
            "Steatite, light brown",
            [],
            (-3000, -2000),
        ),
    ],
)
def test_other_seeds_are_mapped(
    object_id: int,
    title: str,
    material_raw: str,
    motifs: list[str],
    dates: tuple[int, int],
) -> None:
    artifact = map_met_record(met_record(object_id))

    assert artifact.source_object_id == str(object_id)
    assert artifact.title == title
    assert artifact.material_raw == material_raw
    assert artifact.materials == ["steatite"]
    assert artifact.motifs == motifs
    assert (artifact.date_start, artifact.date_end) == dates


def test_blank_values_become_unknown() -> None:
    blank = {"title": "", "objectName": " ", "culture": "", "period": "", "medium": ""}

    artifact = map_met_record(met_record(324062, **blank))

    assert artifact.title is None
    assert artifact.artifact_type is None
    assert artifact.civilization is None
    assert artifact.period is None
    assert artifact.material_raw is None
    assert artifact.materials == []


def test_absent_fields_become_unknown() -> None:
    record = met_record(324062)
    record.raw_payload = {"objectID": 324062}

    artifact = map_met_record(record)

    assert artifact.title is None
    assert artifact.source_url is None
    assert artifact.motifs == []
    assert artifact.image_rights is None


def test_restricted_image_is_not_linked() -> None:
    artifact = map_met_record(met_record(324062, isPublicDomain=False))

    assert artifact.image_url is None
    assert artifact.image_rights == "not_public_domain"
    assert artifact.metadata_license == "CC0"


def test_public_domain_object_without_an_image() -> None:
    assert map_met_record(met_record(324062, primaryImage="")).image_url is None


def test_id_comes_from_the_payload() -> None:
    artifact = map_met_record(met_record(324062, objectID=999))

    assert artifact.source_object_id == "999"


@pytest.mark.parametrize(
    "overrides",
    [{"objectID": None}, {"title": ["a", "list"]}, {"tags": "Unicorns"}],
)
def test_unexpected_structure_is_an_error(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        map_met_record(met_record(324062, **overrides))


def test_mapping_does_not_change_the_raw_record() -> None:
    record = met_record(324064)
    before = record.model_copy(deep=True)

    map_met_record(record)

    assert record == before

from app.domain.artifact import Artifact, Source
from app.ingestion.search_text import build_search_text


def test_values_are_joined_in_a_fixed_order() -> None:
    artifact = Artifact(
        source=Source.MET,
        source_object_id="1",
        title="Title",
        description="Description",
        artifact_type="Type",
        motifs=["Motif A", "Motif B"],
        civilization="Civilization",
        period="Period",
        material_raw="Steatite, burnt",
        materials=["steatite"],
    )

    assert build_search_text(artifact).split("\n") == [
        "Title",
        "Description",
        "Type",
        "Motif A",
        "Motif B",
        "Civilization",
        "Period",
        "Steatite, burnt",
        "steatite",
    ]


def test_unknown_values_and_repeats_are_skipped() -> None:
    artifact = Artifact(
        source=Source.MET,
        source_object_id="1",
        title="Stamp seal",
        artifact_type="Stamp seal",
        period="Mature Harappan",
    )

    assert build_search_text(artifact) == "Stamp seal\nMature Harappan"


def test_non_descriptive_fields_are_left_out() -> None:
    artifact = Artifact(
        source=Source.MET,
        source_object_id="1",
        source_url="https://example.org/1",
        dimensions_raw="3 cm",
        image_url="https://example.org/1.jpg",
        metadata_license="CC0",
        image_rights="public_domain",
        date_start=-2600,
    )

    assert build_search_text(artifact) == ""

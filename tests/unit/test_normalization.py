import pytest

from app.ingestion.normalization import (
    clean_list,
    clean_text,
    recognize_materials,
    unreviewed_material_words,
)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("Stamp seal", "Stamp seal"),
        ("  Indus  ", "Indus"),
        ("Mature   Harappan", "Mature Harappan"),
        (
            "Seal Face: 3.87 x 3.87 cm\r\nHeight: 1.97 cm",
            "Seal Face: 3.87 x 3.87 cm Height: 1.97 cm",
        ),
        ("Steatite,\u00a0burnt", "Steatite, burnt"),
    ],
)
def test_whitespace_is_cleaned(value: str, expected: str) -> None:
    assert clean_text(value) == expected


@pytest.mark.parametrize("value", [None, "", "   ", "\r\n\t"])
def test_missing_text_becomes_unknown(value: str | None) -> None:
    assert clean_text(value) is None


@pytest.mark.parametrize(
    "value",
    [
        "Stamp seal: buffalo with incense burner (?)",
        "possibly kaolin",
        "ca. 2600–1900 BCE",
    ],
)
def test_wording_and_uncertainty_are_kept(value: str) -> None:
    assert clean_text(value) == value


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        (["Unicorns", "Incense Burners"], ["Unicorns", "Incense Burners"]),
        (None, []),
        ([], []),
        ([" Unicorns ", "", None, "  "], ["Unicorns"]),
        (["Unicorns", "Unicorns"], ["Unicorns"]),
        (["Unicorns", " Unicorns"], ["Unicorns"]),
        (["Zebus", "Buffalos", "Zebus"], ["Zebus", "Buffalos"]),
    ],
)
def test_list_is_cleaned(values: list[str | None] | None, expected: list[str]) -> None:
    assert clean_list(values) == expected


def test_cleaning_a_list_does_not_change_the_original() -> None:
    values = [" Unicorns ", "", "Unicorns"]

    clean_list(values)

    assert values == [" Unicorns ", "", "Unicorns"]


@pytest.mark.parametrize(
    ("material_raw", "expected"),
    [
        ("Burnt steatite", ["steatite"]),
        ("Steatite, burnt, glazed", ["steatite"]),
        ("Steatite, burnt", ["steatite"]),
        ("Steatite, light brown", ["steatite"]),
        ("Bronze", []),
        (None, []),
    ],
)
def test_materials_are_recognized(
    material_raw: str | None, expected: list[str]
) -> None:
    assert recognize_materials(material_raw) == expected


@pytest.mark.parametrize(
    "material_raw",
    ["possibly kaolin", "Probably steatite", "Steatite (?)", "Steatite-like stone"],
)
def test_uncertain_material_is_not_stated_as_fact(material_raw: str) -> None:
    assert recognize_materials(material_raw) == []


@pytest.mark.parametrize(
    ("material_raw", "expected"),
    [
        ("Burnt steatite", []),
        ("Steatite, burnt, glazed", []),
        ("possibly kaolin", []),
        ("Steatite with silver inlay", ["silver", "inlay"]),
        ("Possibly bronze (?)", ["bronze"]),
        ("Silver, silver-gilt, SILVER 925", ["silver", "silver-gilt"]),
        ("Steatite-like stone", ["steatite-like", "stone"]),
        ("Fa\u00efence", ["fa\u00efence"]),
    ],
)
def test_unreviewed_material_words(material_raw: str, expected: list[str]) -> None:
    assert unreviewed_material_words(material_raw) == expected

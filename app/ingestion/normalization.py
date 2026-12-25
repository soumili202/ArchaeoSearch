"""Cleanup rules shared by every museum."""

import re

# Extend this list when a real record needs it.
RECOGNIZED_MATERIALS = ("kaolin", "steatite")

# Words we have reviewed that are not materials. This only quiets the report of
# unreviewed words, and never changes a stored record.
NOT_MATERIALS = ("and", "brown", "burnt", "glazed", "light", "with")

_UNCERTAIN_WORDS = ("possibly", "probably", "perhaps", "maybe")
_UNCERTAINTY = re.compile(
    rf"\?|\b(?:{'|'.join(_UNCERTAIN_WORDS)})\b", re.IGNORECASE
)


def clean_text(value: str | None) -> str | None:
    """Collapse whitespace, and return None for missing or blank text."""
    if value is None:
        return None
    return " ".join(value.split()) or None


def clean_list(values: list[str | None] | None) -> list[str]:
    """Clean each item, dropping blanks and duplicates but keeping the order."""
    result: list[str] = []
    for value in values or []:
        cleaned = clean_text(value)
        if cleaned is not None and cleaned not in result:
            result.append(cleaned)
    return result


def recognize_materials(material_raw: str | None) -> list[str]:
    """Return the recognized materials that the source states with certainty.

    An empty result means "none recognized", not "no material". The source's own
    wording is stored separately, so nothing is lost.
    """
    if material_raw is None or _UNCERTAINTY.search(material_raw):
        return []
    return [
        material
        for material in RECOGNIZED_MATERIALS
        # Whole words only, so "steatite-like" is not reported as steatite.
        if re.search(rf"(?<![\w-]){material}(?![\w-])", material_raw, re.IGNORECASE)
    ]


def unreviewed_material_words(material_raw: str) -> list[str]:
    """Return the words that are in neither of our lists, for a person to review."""
    reviewed = {*RECOGNIZED_MATERIALS, *NOT_MATERIALS, *_UNCERTAIN_WORDS}
    words = re.findall(r"[^\W\d_]+(?:-[^\W\d_]+)*", material_raw.lower())
    return [word for word in dict.fromkeys(words) if word not in reviewed]

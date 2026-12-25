"""Cleanup rules shared by every museum."""

import re

# Extend this list when a real record needs it.
RECOGNIZED_MATERIALS = ("kaolin", "steatite")

_UNCERTAINTY = re.compile(r"\?|\b(?:possibly|probably|perhaps|maybe)\b", re.IGNORECASE)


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

"""Convert Met records to source-neutral artifacts.

A payload is either an API response or a row of the published catalogue file. They
hold the same facts under different names, so both become a _MetObject first.
"""

from typing import Any

from pydantic import BaseModel, ConfigDict

from app.domain.artifact import Artifact, Source
from app.ingestion.contracts import RawRecord
from app.ingestion.normalization import clean_list, clean_text, recognize_materials

# The API does not state a metadata licence per object. The Met releases the
# whole dataset under CC0: https://metmuseum.github.io/
METADATA_LICENSE = "CC0"


class _MetTag(BaseModel):
    model_config = ConfigDict(strict=True)

    term: str | None = None


class _MetObject(BaseModel):
    """The Met fields we read. Any other fields are ignored."""

    model_config = ConfigDict(strict=True)

    objectID: int
    objectURL: str | None = None
    title: str | None = None
    objectName: str | None = None
    culture: str | None = None
    period: str | None = None
    objectBeginDate: int | None = None
    objectEndDate: int | None = None
    medium: str | None = None
    tags: list[_MetTag] | None = None
    dimensions: str | None = None
    primaryImage: str | None = None
    isPublicDomain: bool | None = None


def map_met_record(record: RawRecord) -> Artifact:
    """Map a Met record to an artifact.

    Raises pydantic.ValidationError if the payload has an unexpected structure.
    The artifact takes its ID from the payload, so validation can compare it with
    the ID that was requested.
    """
    if "Object ID" in record.raw_payload:
        met = _from_catalogue_row(record.raw_payload)
    else:
        met = _MetObject.model_validate(record.raw_payload)
    material_raw = clean_text(met.medium)

    return Artifact(
        source=Source.MET,
        source_object_id=str(met.objectID),
        source_url=clean_text(met.objectURL),
        title=clean_text(met.title),
        artifact_type=clean_text(met.objectName),
        civilization=clean_text(met.culture),
        period=clean_text(met.period),
        date_start=met.objectBeginDate,
        date_end=met.objectEndDate,
        material_raw=material_raw,
        materials=recognize_materials(material_raw),
        motifs=clean_list([tag.term for tag in met.tags or []]),
        dimensions_raw=clean_text(met.dimensions),
        image_url=clean_text(met.primaryImage) if met.isPublicDomain else None,
        metadata_license=METADATA_LICENSE,
        image_rights=_image_rights(met.isPublicDomain),
    )


def _from_catalogue_row(row: dict[str, Any]) -> _MetObject:
    """Rename a row's columns. Every value is text, and blank means unknown."""
    known = {column: value for column, value in row.items() if value != ""}
    link = known.get("Link Resource")
    return _MetObject.model_validate(
        {
            "objectID": known.get("Object ID"),
            "objectURL": link and link.replace("http://", "https://", 1),
            "title": known.get("Title"),
            "objectName": known.get("Object Name"),
            "culture": known.get("Culture"),
            "period": known.get("Period"),
            "objectBeginDate": known.get("Object Begin Date"),
            "objectEndDate": known.get("Object End Date"),
            "medium": known.get("Medium"),
            "tags": [{"term": term} for term in known.get("Tags", "").split("|")],
            "dimensions": known.get("Dimensions"),
            "isPublicDomain": known.get("Is Public Domain"),
        },
        strict=False,
    )


def _image_rights(is_public_domain: bool | None) -> str | None:
    if is_public_domain is None:
        return None
    return "public_domain" if is_public_domain else "not_public_domain"

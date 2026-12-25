"""Convert Met Collection API records to source-neutral artifacts."""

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


def _image_rights(is_public_domain: bool | None) -> str | None:
    if is_public_domain is None:
        return None
    return "public_domain" if is_public_domain else "not_public_domain"

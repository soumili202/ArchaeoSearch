"""Raw records built from the saved Met responses."""

import json
from pathlib import Path
from typing import Any

from app.domain.artifact import Source
from app.ingestion.contracts import RawRecord

FIXTURES = Path(__file__).parent / "fixtures" / "met"


def met_record(object_id: int, **overrides: Any) -> RawRecord:
    """Load a saved Met response, with any given fields replaced."""
    payload = json.loads((FIXTURES / f"{object_id}.json").read_text("utf-8"))
    return RawRecord(
        source=Source.MET,
        source_object_id=str(object_id),
        source_updated_at=payload["metadataDate"],
        fetched_at="2026-12-25T10:00:00Z",
        raw_payload=payload | overrides,
    )


def invalid_met_record() -> RawRecord:
    """A deliberately invalid record: context, but nothing about the object.

    Culture, period and material are kept. The ID is made up, so the record never
    collides with the real one it was copied from.
    """
    record = met_record(
        324063,
        objectID=999999999,
        objectURL="https://www.metmuseum.org/art/collection/search/999999999",
        title="",
        objectName="",
        tags=None,
    )
    return record.model_copy(update={"source_object_id": "999999999"})

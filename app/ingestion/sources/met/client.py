"""Download records from the Met Collection API: https://metmuseum.github.io/"""

import re
from datetime import UTC, datetime

import httpx
from pydantic import ValidationError

from app.domain.artifact import Source
from app.ingestion.contracts import RawRecord
from app.ingestion.fetching import FetchError, get_json_object

OBJECT_URL = "https://collectionapi.metmuseum.org/public/collection/v1/objects/{id}"


def fetch_met_record(http: httpx.Client, object_id: str) -> RawRecord:
    """Return the Met's record unchanged, or raise FetchError."""
    if not re.fullmatch(r"[1-9][0-9]*", object_id):
        raise FetchError("invalid_object_id")

    payload = get_json_object(http, OBJECT_URL.format(id=object_id))
    try:
        return RawRecord(
            source=Source.MET,
            source_object_id=object_id,
            source_updated_at=payload.get("metadataDate") or None,
            fetched_at=datetime.now(UTC),
            raw_payload=payload,
        )
    except ValidationError as error:
        # Without a readable update time we cannot tell old versions from new.
        raise FetchError("invalid_update_time") from error

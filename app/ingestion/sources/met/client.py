"""Download records from the Met Collection API: https://metmuseum.github.io/"""

import re
from collections.abc import Sequence
from datetime import UTC, date, datetime

import httpx
from pydantic import ValidationError

from app.domain.artifact import Source
from app.ingestion.contracts import RawRecord
from app.ingestion.fetching import FetchError, get_json_object

OBJECTS_URL = "https://collectionapi.metmuseum.org/public/collection/v1/objects"


def fetch_met_record(http: httpx.Client, object_id: str) -> RawRecord:
    """Return the Met's record unchanged, or raise FetchError."""
    if not re.fullmatch(r"[1-9][0-9]*", object_id):
        raise FetchError("invalid_object_id")

    payload = get_json_object(http, f"{OBJECTS_URL}/{object_id}")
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


def list_met_object_ids(
    http: httpx.Client, departments: Sequence[int] | None = None
) -> list[str]:
    """Return every object ID, or only those in the given departments."""
    if departments is None:
        return _list_ids(http, [OBJECTS_URL])
    return _list_ids(
        http, [f"{OBJECTS_URL}?departmentIds={number}" for number in departments]
    )


def list_changed_met_object_ids(http: httpx.Client, since: date) -> list[str]:
    """Return the IDs of objects changed on or after a date."""
    return _list_ids(http, [f"{OBJECTS_URL}?metadataDate={since.isoformat()}"])


def _list_ids(http: httpx.Client, urls: Sequence[str]) -> list[str]:
    object_ids: dict[str, None] = {}
    for url in urls:
        # The Met sends null instead of an empty list.
        listed = get_json_object(http, url).get("objectIDs") or []
        if not isinstance(listed, list) or not all(type(i) is int for i in listed):
            raise FetchError("invalid_body")
        object_ids |= dict.fromkeys(map(str, listed))
    return list(object_ids)

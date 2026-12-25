"""Read the Met's whole catalogue from the CSV file it publishes every week.

https://github.com/metmuseum/openaccess

The file has no image links. The API has them, and its update times are more exact,
so a record fetched from the API later replaces the one from the file.
"""

import csv
import logging
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path

import httpx
from pydantic import ValidationError

from app.domain.artifact import Source
from app.ingestion.contracts import RawRecord
from app.ingestion.fetching import FetchError

CATALOGUE_URL = (
    "https://media.githubusercontent.com/media/metmuseum/openaccess/master/"
    "MetObjects.csv"
)
DOWNLOAD_ATTEMPTS = 5
_LONGEST_FIELD = 10_000_000

logger = logging.getLogger(__name__)


def download_met_catalogue(
    http: httpx.Client, path: Path, sleep: Callable[[float], None] = time.sleep
) -> None:
    """Save the file, continuing after a dropped connection."""
    path.write_bytes(b"")
    version = ""
    for attempt in range(1, DOWNLOAD_ATTEMPTS + 1):
        received = path.stat().st_size
        headers = {"Accept-Encoding": "identity"}
        if received and version:
            # Continue only if the file has not been republished in the meantime.
            headers |= {"Range": f"bytes={received}-", "If-Range": version}
        try:
            with http.stream("GET", CATALOGUE_URL, headers=headers) as response:
                if response.status_code not in (200, 206):
                    raise FetchError(f"http_{response.status_code}")
                version = response.headers.get("ETag", "")
                with path.open("ab" if response.status_code == 206 else "wb") as file:
                    for chunk in response.iter_bytes():
                        file.write(chunk)
            return
        except httpx.TransportError as error:
            logger.warning("download interrupted (%s)", type(error).__name__)
            if attempt < DOWNLOAD_ATTEMPTS:
                sleep(2.0**attempt)
    raise FetchError("connection_error")


def read_met_catalogue(path: Path) -> Iterator[RawRecord | FetchError]:
    """Yield each row unchanged as a raw record, or an error for a broken row."""
    csv.field_size_limit(_LONGEST_FIELD)
    fetched_at = datetime.now(UTC)
    with path.open(encoding="utf-8-sig", newline="") as file:
        rows = csv.DictReader(file)
        if "Object ID" not in (rows.fieldnames or []):
            raise FetchError("invalid_catalogue")
        for row in rows:
            # DictReader marks missing and extra columns with None.
            if None in row or None in row.values():
                yield FetchError("invalid_row")
                continue
            try:
                yield RawRecord(
                    source=Source.MET,
                    source_object_id=row["Object ID"],
                    source_updated_at=_update_time(row.get("Metadata Date", "")),
                    fetched_at=fetched_at,
                    raw_payload=row,
                )
            except ValidationError, ValueError:
                yield FetchError("invalid_row")


def _update_time(value: str) -> datetime | None:
    """The file writes UTC times like "6/27/2024 4:54:21 AM", without a timezone."""
    if not value.strip():
        return None
    return datetime.strptime(value, "%m/%d/%Y %I:%M:%S %p").replace(tzinfo=UTC)

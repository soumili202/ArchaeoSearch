from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from app.ingestion.fetching import FetchError
from app.ingestion.sources.met.catalogue import (
    download_met_catalogue,
    read_met_catalogue,
)
from app.ingestion.sources.met.mapper import map_met_record
from tests.met_records import FIXTURES, catalogue_record, met_record

CATALOGUE = FIXTURES / "catalogue.csv"


@pytest.mark.parametrize("object_id", [324062, 324063, 324064, 324065])
def test_file_and_api_describe_the_same_object(object_id: int) -> None:
    from_file = map_met_record(catalogue_record(object_id))
    from_api = map_met_record(met_record(object_id))

    assert from_file.image_url is None
    assert from_file == from_api.model_copy(update={"image_url": None})


def test_api_version_is_slightly_newer_so_it_replaces_the_file_version() -> None:
    assert catalogue_record(324064).source_updated_at == datetime(
        2024, 6, 27, 4, 54, 21, tzinfo=UTC
    )
    assert (
        met_record(324064).source_updated_at
        > catalogue_record(324064).source_updated_at
    )


def test_blank_columns_become_unknown() -> None:
    record = catalogue_record(324062)
    record.raw_payload |= {
        "Title": "",
        "Object Begin Date": "",
        "Tags": "",
        "Link Resource": "",
        "Is Public Domain": "",
    }

    artifact = map_met_record(record)

    assert artifact.title is None
    assert artifact.date_start is None
    assert artifact.motifs == []
    assert artifact.source_url is None
    assert artifact.image_rights is None


def test_unreadable_date_is_a_mapping_error() -> None:
    record = catalogue_record(324062)
    record.raw_payload["Object Begin Date"] = "long ago"

    with pytest.raises(ValidationError):
        map_met_record(record)


def test_broken_rows_are_reported_and_the_rest_are_read(tmp_path: Path) -> None:
    path = tmp_path / "catalogue.csv"
    path.write_text(
        "Object ID,Title,Metadata Date\n"
        "1,Seal,6/27/2024 4:54:21 PM\n"
        "2,Too few columns\n"
        "3,Too,6/27/2024 4:54:21 AM,many\n"
        "4,Bad date,yesterday\n"
        ",No ID,\n"
        '6,"Two\nlines",\n'
    )

    rows = list(read_met_catalogue(path))

    errors = [row.reason for row in rows if isinstance(row, FetchError)]
    records = [row for row in rows if not isinstance(row, FetchError)]
    assert errors == ["invalid_row"] * 4
    assert [record.source_object_id for record in records] == ["1", "6"]
    assert records[0].source_updated_at == datetime(2024, 6, 27, 16, 54, 21, 0, UTC)
    assert records[1].source_updated_at is None
    assert records[1].raw_payload["Title"] == "Two\nlines"


def test_wrong_file_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "page.html"
    path.write_text("<html></html>")

    with pytest.raises(FetchError, match="invalid_catalogue"):
        list(read_met_catalogue(path))


class DroppingServer(httpx.BaseTransport):
    """Sends 1000 bytes, drops the connection, and then answers normally."""

    def __init__(self, body: bytes, republished: bytes | None = None) -> None:
        self.body = body
        self.republished = republished
        self.ranges: list[str | None] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.ranges.append(request.headers.get("Range"))
        if len(self.ranges) == 1:
            return httpx.Response(200, headers={"ETag": '"a"'}, stream=self.drop())
        if self.republished is not None:
            return httpx.Response(200, content=self.republished)
        assert request.headers["If-Range"] == '"a"'
        start = int(request.headers["Range"].removeprefix("bytes=").rstrip("-"))
        return httpx.Response(206, content=self.body[start:])

    def drop(self) -> httpx.SyncByteStream:
        body = self.body

        class Stream(httpx.SyncByteStream):
            def __iter__(self):
                yield body[:1000]
                raise httpx.ReadError("dropped")

        return Stream()


@pytest.mark.parametrize("republished", [None, b"a completely new file"])
def test_dropped_download_continues_or_starts_again(
    tmp_path: Path, republished: bytes | None
) -> None:
    body = CATALOGUE.read_bytes()
    server = DroppingServer(body, republished)
    path = tmp_path / "catalogue.csv"

    with httpx.Client(transport=server) as http:
        download_met_catalogue(http, path, sleep=lambda seconds: None)

    assert path.read_bytes() == (republished or body)
    assert server.ranges[0] is None


def test_download_gives_up_eventually(tmp_path: Path) -> None:
    def offline(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline")

    with (
        httpx.Client(transport=httpx.MockTransport(offline)) as http,
        pytest.raises(FetchError, match="connection_error"),
    ):
        download_met_catalogue(http, tmp_path / "file", sleep=lambda seconds: None)

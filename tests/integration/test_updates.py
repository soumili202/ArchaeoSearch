"""The catalogue file load, and the updates that follow it."""

import csv
import io
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from sqlalchemy import Engine, select, update

from app.ingestion import __main__ as command
from app.ingestion import bulk, catalogue, fetching
from app.storage.job_store import MAX_ATTEMPTS, last_update
from app.storage.tables import (
    artifacts,
    ingestion_jobs,
    pending_artifacts,
    source_updates,
)
from tests.met_records import FIXTURES, met_record

TODAY = datetime.now(UTC).date()


class FakeMet:
    """Serves the catalogue file, the changed list and single objects."""

    def __init__(
        self,
        changed: list[int],
        broken: tuple[int, ...] = (),
        catalogue: bytes | None = None,
    ) -> None:
        self.changed = changed
        self.catalogue = catalogue or (FIXTURES / "catalogue.csv").read_bytes()
        self.broken = broken
        self.requests: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.host.startswith("media."):
            return httpx.Response(200, content=self.catalogue)
        last = request.url.path.rsplit("/", 1)[-1]
        self.requests.append(request.url.query.decode() or last)
        if last == "objects":
            return httpx.Response(200, json={"objectIDs": self.changed})
        if int(last) in self.broken:
            return httpx.Response(500)
        return httpx.Response(200, json=met_record(int(last)).raw_payload)

    def run(self, *arguments: str) -> int:
        return command.main(
            ["met", "--rate", "80", *arguments], httpx.MockTransport(self)
        )


@pytest.fixture(autouse=True)
def fast_and_logged(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("INFO")
    monkeypatch.setattr(fetching, "RETRY_DELAYS_SECONDS", ())


def image_urls(engine: Engine) -> dict[str, str | None]:
    query = select(artifacts.c.source_object_id, artifacts.c.image_url)
    with engine.connect() as connection:
        return {object_id: url for object_id, url in connection.execute(query)}


def test_file_load_then_update(clean_engine: Engine) -> None:
    met = FakeMet(changed=[324062])

    assert met.run("--catalogue") == 0
    assert image_urls(clean_engine) == dict.fromkeys(
        ["324062", "324063", "324064", "324065"]
    )
    with clean_engine.connect() as connection:
        pending = connection.scalars(select(pending_artifacts.c.source_object_id))
        assert pending.all() == ["38048"]
    loaded = last_update(clean_engine, "met")
    assert loaded is not None
    assert loaded.checked_at is None

    assert met.run("--changed") == 0
    since = loaded.changed_through - timedelta(days=1)
    assert met.requests == [f"metadataDate={since}", "324062"]
    # The API adds the image that the file does not have.
    assert image_urls(clean_engine)["324062"].startswith("https://images.")
    updated = last_update(clean_engine, "met")
    assert updated.changed_through == TODAY
    assert updated.checked_at is not None


def test_loading_the_file_again_keeps_newer_api_records(clean_engine: Engine) -> None:
    met = FakeMet(changed=[324062])
    met.run("--catalogue")
    met.run("--changed")

    assert met.run("--catalogue") == 0

    assert image_urls(clean_engine)["324062"] is not None
    assert last_update(clean_engine, "met").changed_through == TODAY


def test_update_waits_until_it_is_due(
    clean_engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    met = FakeMet(changed=[])
    met.run("--catalogue")
    met.run("--changed", "--every-days", "5")
    met.requests.clear()

    assert met.run("--changed", "--every-days", "5") == 0
    assert met.requests == []
    assert "met updated 0 days ago, nothing to do yet" in caplog.messages

    with clean_engine.begin() as connection:
        connection.execute(
            update(source_updates).values(
                checked_at=datetime.now(UTC) - timedelta(days=5)
            )
        )
    met.run("--changed", "--every-days", "5")
    assert met.requests == [f"metadataDate={TODAY - timedelta(days=1)}"]


def test_failed_changes_are_tried_again_but_not_forever(clean_engine: Engine) -> None:
    FakeMet(changed=[]).run("--catalogue")

    assert FakeMet(changed=[324062, 324063], broken=(324063,)).run("--changed") == 1
    for _ in range(MAX_ATTEMPTS - 1):
        met = FakeMet(changed=[], broken=(324063,))
        assert met.run("--changed") == 1
        assert met.requests[1:] == ["324063"]

    last = FakeMet(changed=[], broken=(324063,))
    assert last.run("--changed") == 0
    assert last.requests[1:] == []


def test_changed_object_is_fetched_even_if_it_was_done(clean_engine: Engine) -> None:
    FakeMet(changed=[]).run("--catalogue")
    FakeMet(changed=[324062]).run("--changed")

    again = FakeMet(changed=[324062])
    again.run("--changed")

    assert "324062" in again.requests


def test_interrupted_update_is_not_marked_as_complete(
    clean_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    FakeMet(changed=[]).run("--catalogue")

    def interrupted(self: bulk._Load) -> bool:
        self.interrupted = True
        return False

    with monkeypatch.context() as patch:
        patch.setattr(bulk._Load, "run", interrupted)
        assert FakeMet(changed=[324062]).run("--changed") == 1
    assert last_update(clean_engine, "met").checked_at is None

    # The change was queued before the interruption, so it is not lost.
    rest = FakeMet(changed=[])
    assert rest.run("--changed") == 0
    assert "324062" in rest.requests


def test_update_needs_a_first_load(
    clean_engine: Engine, capsys: pytest.CaptureFixture[str]
) -> None:
    assert FakeMet(changed=[]).run("--changed") == 2
    assert "load the catalogue first" in capsys.readouterr().err


def catalogue_file(changes: list[dict[str, str]]) -> bytes:
    """A file with one copy of a real row for each set of changed columns."""
    text = (FIXTURES / "catalogue.csv").read_text("utf-8-sig")
    rows = csv.DictReader(io.StringIO(text))
    row = next(rows)
    file = io.StringIO()
    writer = csv.DictWriter(file, rows.fieldnames or [])
    writer.writeheader()
    writer.writerows(row | change for change in changes)
    return file.getvalue().encode()


def test_file_larger_than_a_batch_is_loaded_completely(
    clean_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setattr(catalogue, "RECORDS_PER_BATCH", 10)
    # Object 5 is listed twice, so both rows must not reach one batch.
    ids = [*range(1, 26), 5]
    file = catalogue_file([{"Object ID": str(i)} for i in ids])

    assert FakeMet(changed=[], catalogue=file).run("--catalogue") == 0

    assert len(image_urls(clean_engine)) == 25
    assert (
        "summary inserted=25 updated=0 unchanged=1 skipped=0 pending=0 "
        "fetch_failed=0 store_failed=0" in caplog.messages
    )


def test_repeated_object_in_one_batch_keeps_the_newest_row(
    clean_engine: Engine,
) -> None:
    file = catalogue_file(
        [
            {"Object ID": "1", "Title": "Old", "Metadata Date": "1/1/2025 1:00:00 AM"},
            {"Object ID": "1", "Title": "New", "Metadata Date": "1/2/2025 1:00:00 AM"},
        ]
    )

    assert FakeMet(changed=[], catalogue=file).run("--catalogue") == 0

    with clean_engine.connect() as connection:
        assert connection.scalars(select(artifacts.c.title)).all() == ["New"]


def test_unstorable_row_does_not_affect_the_rest_of_its_batch(
    clean_engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    file = catalogue_file(
        [
            {"Object ID": "1"},
            {"Object ID": "2", "Title": "PostgreSQL cannot hold \0"},
            {"Object ID": "3"},
        ]
    )

    assert FakeMet(changed=[], catalogue=file).run("--catalogue") == 1

    assert sorted(image_urls(clean_engine)) == ["1", "3"]
    assert (
        "summary inserted=2 updated=0 unchanged=0 skipped=0 pending=0 "
        "fetch_failed=0 store_failed=1" in caplog.messages
    )


def test_storage_failure_stops_the_file_load(
    clean_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*arguments: object) -> None:
        raise RuntimeError("bug")

    monkeypatch.setattr(catalogue, "save_records", broken)
    with pytest.raises(RuntimeError, match="bug"):
        FakeMet(changed=[]).run("--catalogue")

    assert last_update(clean_engine, "met") is None


def test_dates_never_move_backwards(clean_engine: Engine) -> None:
    from app.storage.job_store import set_changed_through

    set_changed_through(clean_engine, "met", date(2026, 12, 20))
    set_changed_through(clean_engine, "met", date(2026, 12, 1))

    assert last_update(clean_engine, "met").changed_through == date(2026, 12, 20)
    with clean_engine.connect() as connection:
        assert connection.execute(select(ingestion_jobs)).all() == []

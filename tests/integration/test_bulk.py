"""Bulk loads, with a fake museum and a real database."""

import threading
from collections import Counter
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.exc import OperationalError

from app.domain.artifact import Source
from app.ingestion import __main__ as command
from app.ingestion import bulk, fetching
from app.ingestion.bulk import MuseumUnavailableError, load
from app.storage.job_store import LoadAlreadyRunningError, add_jobs, only_load
from app.storage.tables import artifacts, ingestion_jobs, pending_artifacts
from tests.met_records import invalid_met_record, met_record

Handler = Callable[[int], httpx.Response]


class FakeMet:
    """Lists the given IDs, and answers each one with a copy of a real record."""

    def __init__(self, object_ids: range, handler: Handler | None = None) -> None:
        self.object_ids = object_ids
        self.handler = handler or self.record
        self.requested: Counter[int] = Counter()
        self._payload = met_record(324062).raw_payload

    def record(self, object_id: int) -> httpx.Response:
        return httpx.Response(200, json=self._payload | {"objectID": object_id})

    def __call__(self, request: httpx.Request) -> httpx.Response:
        last = request.url.path.rsplit("/", 1)[-1]
        if last == "objects":
            return httpx.Response(200, json={"objectIDs": list(self.object_ids)})
        self.requested[int(last)] += 1
        return self.handler(int(last))

    def load(self, engine: Engine) -> bool:
        with httpx.Client(transport=httpx.MockTransport(self)) as http:
            return load(engine, http, Source.MET, [3])


@pytest.fixture(autouse=True)
def fast_and_logged(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("INFO")
    monkeypatch.setattr(fetching, "RETRY_DELAYS_SECONDS", ())


def count(engine: Engine, table: Any) -> int:
    with engine.connect() as connection:
        return connection.scalar(select(func.count()).select_from(table))


def jobs(engine: Engine) -> dict[str, int]:
    query = select(ingestion_jobs.c.status, func.count()).group_by(
        ingestion_jobs.c.status
    )
    with engine.connect() as connection:
        return {status: total for status, total in connection.execute(query)}


def test_every_listed_record_is_loaded_once(
    clean_engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    met = FakeMet(range(1, 501))

    assert met.load(clean_engine) is True

    assert count(clean_engine, artifacts) == 500
    assert jobs(clean_engine) == {"done": 500}
    assert set(met.requested.values()) == {1}
    assert "met listed=500 already_done=0 to_fetch=500" in caplog.messages


def test_second_load_downloads_nothing(clean_engine: Engine) -> None:
    FakeMet(range(1, 21)).load(clean_engine)
    again = FakeMet(range(1, 21))

    assert again.load(clean_engine) is True
    assert not again.requested


def test_failed_downloads_are_retried_by_the_next_load(clean_engine: Engine) -> None:
    met = FakeMet(range(1, 21))
    met.handler = lambda i: httpx.Response(500) if i == 7 else met.record(i)
    assert met.load(clean_engine) is False
    assert jobs(clean_engine) == {"done": 19, "failed": 1}

    repaired = FakeMet(range(1, 21))
    assert repaired.load(clean_engine) is True
    assert dict(repaired.requested) == {7: 1}
    assert jobs(clean_engine) == {"done": 20}
    with clean_engine.connect() as connection:
        job = connection.execute(
            select(ingestion_jobs).where(ingestion_jobs.c.source_object_id == "7")
        ).one()
    assert (job.attempts, job.last_error) == (2, None)


def test_pending_and_unstorable_records_do_not_stop_a_load(
    clean_engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    met = FakeMet(range(1, 21))
    invalid = invalid_met_record().raw_payload | {"objectID": 3}
    unstorable = met_record(324062, objectID=4, medium="bad \x00").raw_payload
    met.handler = lambda i: (
        httpx.Response(200, json={3: invalid, 4: unstorable}[i])
        if i in (3, 4)
        else met.record(i)
    )

    assert met.load(clean_engine) is False
    assert count(clean_engine, artifacts) == 18
    assert count(clean_engine, pending_artifacts) == 1
    assert jobs(clean_engine) == {"done": 19, "failed": 1}
    assert "pending reason=no_meaningful_search_text records=1" in caplog.messages


def test_load_stops_when_the_museum_refuses_everything(clean_engine: Engine) -> None:
    met = FakeMet(range(1, 2001), lambda i: httpx.Response(403))

    with pytest.raises(MuseumUnavailableError):
        met.load(clean_engine)

    assert met.requested.total() < 500
    assert jobs(clean_engine)["waiting"] > 1500


def test_many_missing_objects_do_not_stop_a_load(clean_engine: Engine) -> None:
    met = FakeMet(range(1, 201), lambda i: httpx.Response(404))

    assert met.load(clean_engine) is False
    assert jobs(clean_engine) == {"failed": 200}


def test_database_failure_stops_the_load_and_it_can_continue(
    clean_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    save_record = bulk.save_record
    calls = Counter[str]()
    lock = threading.Lock()

    def breaks_after_100(*arguments: Any) -> str | None:
        with lock:
            calls["save"] += 1
            broken = calls["save"] > 100
        if broken:
            raise OperationalError("", {}, Exception("database went away"))
        return save_record(*arguments)

    monkeypatch.setattr(bulk, "save_record", breaks_after_100)
    with pytest.raises(OperationalError):
        FakeMet(range(1, 1001)).load(clean_engine)
    assert jobs(clean_engine) == {"done": 100, "waiting": 900}

    monkeypatch.setattr(bulk, "save_record", save_record)
    rest = FakeMet(range(1, 1001))
    assert rest.load(clean_engine) is True
    assert rest.requested.total() == 900
    assert count(clean_engine, artifacts) == 1000


def test_ctrl_c_saves_what_was_downloaded(
    clean_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    met = FakeMet(range(1, 5001))
    wait_for = bulk._Load._wait_for
    interrupted = threading.Event()

    def interrupt_once(self: Any, threads: list[threading.Thread]) -> None:
        if not interrupted.is_set():
            interrupted.set()
            raise KeyboardInterrupt
        wait_for(self, threads)

    monkeypatch.setattr(bulk._Load, "_wait_for", interrupt_once)

    assert met.load(clean_engine) is False
    done = jobs(clean_engine).get("done", 0)
    assert done == met.requested.total() == count(clean_engine, artifacts)
    assert done < 5000


def test_only_one_load_per_museum(clean_engine: Engine) -> None:
    with only_load(clean_engine, "met"):
        with pytest.raises(LoadAlreadyRunningError):
            FakeMet(range(1, 3)).load(clean_engine)
        with only_load(clean_engine, "cleveland"):
            pass

    assert FakeMet(range(1, 3)).load(clean_engine) is True


def test_jobs_keep_the_listed_order_and_belong_to_one_museum(
    clean_engine: Engine,
) -> None:
    assert add_jobs(clean_engine, "met", ["3", "1", "3", "2"]) == ["3", "1", "2"]
    assert add_jobs(clean_engine, "cleveland", ["1"]) == ["1"]
    assert add_jobs(clean_engine, "met", []) == []


def test_command_loads_a_department(clean_engine: Engine) -> None:
    met = FakeMet(range(1, 11))

    status = command.main(["met", "--department", "3", "--rate", "80"], httpx.MockTransport(met))

    assert status == 0
    assert count(clean_engine, artifacts) == 10


def test_command_explains_a_failed_listing(
    clean_engine: Engine, capsys: pytest.CaptureFixture[str]
) -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(503))

    assert command.main(["met", "--all"], transport) == 1
    assert "could not get the list of objects: http_503" in capsys.readouterr().err

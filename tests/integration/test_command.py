"""The ingestion command, with a fake museum and a real database."""

from typing import Any

import httpx
import pytest
from sqlalchemy import Engine, select, text

from app.ingestion import __main__ as command
from app.ingestion.__main__ import main
from app.storage.tables import artifacts, pending_artifacts
from tests.met_records import invalid_met_record, met_record

SEEDS = ["324062", "324063", "324064", "324065"]


def museum(*extra: dict[str, Any]) -> httpx.MockTransport:
    """A fake Met that knows the seeds and any extra records. Others are 404."""
    payloads = [met_record(int(object_id)).raw_payload for object_id in SEEDS]
    known = {str(payload["objectID"]): payload for payload in [*payloads, *extra]}

    def handler(request: httpx.Request) -> httpx.Response:
        payload = known.get(request.url.path.rsplit("/", 1)[-1])
        return httpx.Response(404 if payload is None else 200, json=payload)

    return httpx.MockTransport(handler)


@pytest.fixture(autouse=True)
def fast_and_logged(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(command, "DEFAULT_RATE", 80)
    caplog.set_level("INFO")


def test_seeds_are_ingested_and_can_be_repeated(
    clean_engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    assert main(["met", *SEEDS], museum()) == 0
    assert caplog.messages == [
        "met 324062 inserted",
        "met 324063 inserted",
        "met 324064 inserted",
        "met 324065 inserted",
        "summary inserted=4 updated=0 unchanged=0 skipped=0 pending=0"
        " fetch_failed=0 store_failed=0",
    ]

    caplog.clear()
    assert main(["met", *SEEDS], museum()) == 0
    assert "inserted=0 updated=0 unchanged=4" in caplog.messages[-1]


def test_one_bad_record_does_not_stop_the_others(
    clean_engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    invalid = invalid_met_record().raw_payload
    unstorable = met_record(324062, objectID=5, medium="bad \x00 text").raw_payload

    status = main(
        ["met", "404", "5", "999999999", "324062", "324062"],
        museum(invalid, unstorable),
    )

    assert status == 1
    assert caplog.messages[0] == "met 404 fetch_failed reason=not_found"
    assert caplog.messages[1].startswith("met 5 store_failed")
    assert caplog.messages[2:4] == [
        "met 999999999 pending reasons=no_meaningful_search_text",
        "met 324062 inserted",
    ]
    assert caplog.messages[4] == (
        "summary inserted=1 updated=0 unchanged=0 skipped=0 pending=1"
        " fetch_failed=1 store_failed=1"
    )
    assert caplog.messages[5] == "pending reason=no_meaningful_search_text records=1"
    with clean_engine.connect() as connection:
        ids = select(artifacts.c.source_object_id)
        pending_ids = select(pending_artifacts.c.source_object_id)
        assert connection.scalars(ids).all() == ["324062"]
        assert connection.scalars(pending_ids).all() == ["999999999"]


def test_pending_records_alone_are_not_an_error(clean_engine: Engine) -> None:
    assert main(["met", "999999999"], museum(invalid_met_record().raw_payload)) == 0


def test_unreviewed_materials_are_reported(
    clean_engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    extra = [
        met_record(324062, objectID=1, medium="Copper alloy").raw_payload,
        met_record(324062, objectID=2, medium="Steatite, silver").raw_payload,
        met_record(324062, objectID=3, medium="Steatite, silver").raw_payload,
    ]

    main(
        ["met", "1", "2", "3", "999999999"],
        museum(*extra, invalid_met_record().raw_payload),
    )

    assert caplog.messages[-4:] == [
        "pending reason=no_meaningful_search_text records=1",
        'review material word=silver records=2 example="Steatite, silver"',
        'review material word=copper records=1 example="Copper alloy"',
        'review material word=alloy records=1 example="Copper alloy"',
    ]


def test_missing_settings_stop_the_run(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)

    assert main(["met", "1"], museum()) == 2
    assert "DATABASE_URL is not set" in capsys.readouterr().err


def test_unreachable_database_stops_the_run(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://x:y@127.0.0.1:1/none")

    assert main(["met", "1"], museum()) == 2
    assert "docker compose up -d --wait" in capsys.readouterr().err


def test_missing_tables_stop_the_run(
    engine: Engine, capsys: pytest.CaptureFixture[str]
) -> None:
    with engine.begin() as connection:
        connection.execute(text("ALTER TABLE artifacts RENAME TO hidden"))
    try:
        assert main(["met", "1"], museum()) == 2
    finally:
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE hidden RENAME TO artifacts"))

    assert "alembic upgrade head" in capsys.readouterr().err


@pytest.mark.parametrize(
    "arguments",
    [
        [],
        ["met"],
        ["louvre", "1"],
        ["met", "1", "--all"],
        ["met", "--department", "3", "--all"],
        ["met", "--all", "--rate", "0"],
        ["met", "--all", "--rate", "81"],
    ],
)
def test_wrong_arguments_are_refused(arguments: list[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        main(arguments, museum())

    assert stopped.value.code == 2

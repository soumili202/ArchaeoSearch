"""Load many records from one museum, downloading several at the same time.

    waiting jobs -> downloaders -> small queue -> processors -> database

Downloaders spend their time waiting for the museum, and processors use our own
CPU and database. The queue between them is small on purpose: if saving falls
behind, downloading pauses instead of filling memory.
"""

import logging
import queue
import threading
import time
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, timedelta

import httpx
from sqlalchemy import Engine

from app.domain.artifact import Source
from app.ingestion.contracts import RawRecord
from app.ingestion.fetching import FetchError
from app.ingestion.run import FETCH_FAILED, FETCHERS, Report, save_record
from app.ingestion.sources.met.client import (
    list_changed_met_object_ids,
    list_met_object_ids,
)
from app.storage.job_store import (
    add_changed_jobs,
    add_jobs,
    finish_job,
    finish_update,
    last_update,
    only_load,
)

logger = logging.getLogger(__name__)

LISTERS: dict[Source, Callable[[httpx.Client, Sequence[int] | None], list[str]]] = {
    Source.MET: list_met_object_ids,
}

CHANGE_LISTERS: dict[Source, Callable[[httpx.Client, date], list[str]]] = {
    Source.MET: list_changed_met_object_ids,
}

DOWNLOADERS = 10
PROCESSORS = 4
QUEUE_SIZE = 200
PROGRESS_EVERY_SECONDS = 30.0
# This many failures in a row mean the museum is down or is refusing us.
MAX_FAILURES_IN_A_ROW = 20
_POLL_SECONDS = 0.1


class MuseumUnavailableError(Exception):
    """The museum stopped answering, so continuing would only waste requests."""


class NothingLoadedError(Exception):
    """There is no starting point for an update yet."""


def update(
    engine: Engine, http: httpx.Client, source: Source, every_days: int = 0
) -> bool:
    """Fetch what changed since the last update. Return whether all succeeded.

    With every_days, do nothing until that many days have passed since the last
    complete update. A schedule can then run daily and still catch up after a day
    when the computer was off or the museum was unavailable.
    """
    with only_load(engine, source.value):
        last = last_update(engine, source.value)
        if last is None:
            raise NothingLoadedError(
                "load the catalogue first: python -m app.ingestion met --catalogue"
            )
        today = datetime.now(UTC).date()
        if last.checked_at is not None:
            days = (today - last.checked_at.astimezone(UTC).date()).days
            if days < every_days:
                logger.info("%s updated %d days ago, nothing to do yet", source, days)
                return True

        # One day of overlap covers changes made late on the last day.
        since = last.changed_through - timedelta(days=1)
        changed = CHANGE_LISTERS[source](http, since)
        to_fetch = add_changed_jobs(engine, source.value, changed, today)
        logger.info(
            "%s changed_since=%s changed=%d to_fetch=%d",
            source,
            since,
            len(changed),
            len(to_fetch),
        )
        run = _Load(engine, http, source, to_fetch)
        succeeded = run.run()
        if not run.interrupted:
            finish_update(engine, source.value)
        return succeeded


def load(
    engine: Engine,
    http: httpx.Client,
    source: Source,
    departments: Sequence[int] | None = None,
) -> bool:
    """Load every listed record that is not done yet. Return whether all succeeded.

    Departments limit the load, and None means the whole museum.
    """
    with only_load(engine, source.value):
        logger.info("%s listing objects", source)
        listed = LISTERS[source](http, departments)
        to_fetch = add_jobs(engine, source.value, listed)
        logger.info(
            "%s listed=%d already_done=%d to_fetch=%d",
            source,
            len(listed),
            len(listed) - len(to_fetch),
            len(to_fetch),
        )
        return _Load(engine, http, source, to_fetch).run()


class _Load:
    def __init__(
        self, engine: Engine, http: httpx.Client, source: Source, object_ids: list[str]
    ) -> None:
        self._engine = engine
        self._http = http
        self._source = source
        self._total = len(object_ids)
        self.interrupted = False
        self._report = Report()

        self._object_ids: queue.SimpleQueue[str] = queue.SimpleQueue()
        for object_id in object_ids:
            self._object_ids.put(object_id)
        self._received: queue.Queue[tuple[str, RawRecord | FetchError]] = queue.Queue(
            QUEUE_SIZE
        )

        self._stop_downloading = threading.Event()
        self._downloads_finished = threading.Event()
        self._broken = threading.Event()
        self._error: Exception | None = None
        self._failures_in_a_row = 0
        self._lock = threading.Lock()
        self._started = self._last_progress = time.monotonic()

    def run(self) -> bool:
        downloaders = self._start(self._download, DOWNLOADERS)
        processors = self._start(self._process, PROCESSORS)
        try:
            self._wait_for(downloaders)
        except KeyboardInterrupt:
            self.interrupted = True
            self._stop_downloading.set()
            logger.warning("stopping after the current downloads are saved")
            self._wait_for(downloaders)
        self._downloads_finished.set()
        self._wait_for(processors)

        self._log_progress()
        self._report.log()
        if self._error is not None:
            raise self._error
        if self.interrupted:
            logger.warning("stopped early. Run the same command again to continue")
        return self._report.succeeded and not self.interrupted

    def _start(self, work: Callable[[], None], count: int) -> list[threading.Thread]:
        def guarded() -> None:
            try:
                work()
            except Exception as error:  # Raised again by run(), in the main thread.
                with self._lock:
                    self._error = self._error or error
                self._stop_downloading.set()
                self._broken.set()

        # Daemon threads let a second Ctrl+C end the program at once.
        threads = [threading.Thread(target=guarded, daemon=True) for _ in range(count)]
        for thread in threads:
            thread.start()
        return threads

    def _wait_for(self, threads: list[threading.Thread]) -> None:
        for thread in threads:
            while thread.is_alive():
                thread.join(_POLL_SECONDS)
                if time.monotonic() - self._last_progress >= PROGRESS_EVERY_SECONDS:
                    self._log_progress()

    def _log_progress(self) -> None:
        self._last_progress = time.monotonic()
        finished = self._report.finished
        logger.info(
            "progress %d/%d (%.1f per second)",
            finished,
            self._total,
            finished / max(self._last_progress - self._started, 0.001),
        )

    def _download(self) -> None:
        while not self._stop_downloading.is_set():
            try:
                object_id = self._object_ids.get_nowait()
            except queue.Empty:
                return
            received: RawRecord | FetchError
            try:
                received = FETCHERS[self._source](self._http, object_id)
            except FetchError as error:
                received = error
            self._hand_over(object_id, received)

    def _hand_over(self, object_id: str, received: RawRecord | FetchError) -> None:
        while not self._broken.is_set():
            try:
                self._received.put((object_id, received), timeout=_POLL_SECONDS)
                return
            except queue.Full:
                continue

    def _process(self) -> None:
        while not self._broken.is_set():
            # Check this first. Otherwise a last record could arrive in between.
            nothing_more_is_coming = self._downloads_finished.is_set()
            try:
                object_id, received = self._received.get(timeout=_POLL_SECONDS)
            except queue.Empty:
                if nothing_more_is_coming:
                    return
                continue

            if isinstance(received, FetchError):
                self._report.add(FETCH_FAILED)
                logger.error(
                    "%s %s %s reason=%s",
                    self._source,
                    object_id,
                    FETCH_FAILED,
                    received.reason,
                )
                error: str | None = received.reason
            else:
                error = save_record(self._engine, received, self._report)
            finish_job(self._engine, self._source.value, object_id, error)
            self._check_museum(received)

    def _check_museum(self, received: RawRecord | FetchError) -> None:
        answered = (
            not isinstance(received, FetchError) or received.reason == "not_found"
        )
        with self._lock:
            self._failures_in_a_row = 0 if answered else self._failures_in_a_row + 1
            failures = self._failures_in_a_row
        if failures >= MAX_FAILURES_IN_A_ROW:
            raise MuseumUnavailableError(
                f"{failures} downloads failed in a row. Wait a while, then run the "
                "same command again to continue. A lower --rate may help"
            )

"""Load a museum's whole catalogue from its published file."""

import logging
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
from sqlalchemy import Engine

from app.domain.artifact import Source
from app.ingestion.contracts import RawRecord
from app.ingestion.fetching import FetchError
from app.ingestion.run import FETCH_FAILED, Report, save_records
from app.ingestion.sources.met.catalogue import (
    download_met_catalogue,
    read_met_catalogue,
)
from app.storage.job_store import only_load, set_changed_through

logger = logging.getLogger(__name__)

PROCESSORS = 4
RECORDS_PER_BATCH = 200
MAX_BATCHES_IN_MEMORY = 2 * PROCESSORS
PROGRESS_EVERY_RECORDS = 25_000


@dataclass(frozen=True)
class Catalogue:
    download: Callable[[httpx.Client, Path], None]
    read: Callable[[Path], Iterator[RawRecord | FetchError]]


CATALOGUES: dict[Source, Catalogue] = {
    Source.MET: Catalogue(download_met_catalogue, read_met_catalogue),
}


def load_catalogue(engine: Engine, http: httpx.Client, source: Source) -> bool:
    """Load every record in the file. Return whether all could be read and saved.

    Running it again is safe. Records that are the same or newer in the database
    are left alone.
    """
    catalogue = CATALOGUES[source]
    with only_load(engine, source.value), TemporaryDirectory() as folder:
        path = Path(folder) / "catalogue"
        logger.info("%s downloading the catalogue, which can take minutes", source)
        catalogue.download(http, path)
        logger.info("%s downloaded %d MB", source, path.stat().st_size // 1_000_000)

        report = Report()
        newest = _save_all(engine, catalogue.read(path), report)
        report.log()
        if newest is not None:
            # From here on, updates only need to ask for later changes.
            set_changed_through(engine, source.value, newest)
        return report.succeeded


def _save_all(
    engine: Engine, records: Iterator[RawRecord | FetchError], report: Report
) -> date | None:
    """Save records in batches on several threads. Return the newest change date."""
    free_slots = threading.BoundedSemaphore(MAX_BATCHES_IN_MEMORY)
    failures: list[BaseException] = []
    newest: date | None = None
    started = time.monotonic()

    def finished(future: Future[None]) -> None:
        if error := future.exception():
            failures.append(error)
        free_slots.release()

    with ThreadPoolExecutor(PROCESSORS) as pool:

        def save(records: list[RawRecord]) -> None:
            free_slots.acquire()
            future = pool.submit(save_records, engine, records, report)
            future.add_done_callback(finished)

        batch: dict[str, RawRecord] = {}
        for number, record in enumerate(records, start=1):
            if failures:
                break
            if number % PROGRESS_EVERY_RECORDS == 0:
                rate = number / (time.monotonic() - started)
                logger.info("progress %d (%.0f per second)", number, rate)
            if isinstance(record, FetchError):
                report.add(FETCH_FAILED)
                logger.error("row %d %s reason=%s", number, FETCH_FAILED, record.reason)
                continue
            if record.source_updated_at is not None:
                changed = record.source_updated_at.date()
                newest = changed if newest is None else max(newest, changed)
            # A batch cannot hold the same object twice.
            if len(batch) == RECORDS_PER_BATCH or record.source_object_id in batch:
                save(list(batch.values()))
                batch = {}
            batch[record.source_object_id] = record
        if batch and not failures:
            save(list(batch.values()))
    if failures:
        raise failures[0]
    return newest

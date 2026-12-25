"""Save records, ingest a short list of them, and report what happened."""

import logging
import threading
from collections import Counter
from collections.abc import Callable, Iterable, Sequence

import httpx
from sqlalchemy import Engine
from sqlalchemy.exc import DataError

from app.domain.artifact import Artifact, Source
from app.ingestion.contracts import RawRecord, ValidationStatus
from app.ingestion.fetching import FetchError
from app.ingestion.normalization import unreviewed_material_words
from app.ingestion.pipeline import process_record, store_ready, store_result
from app.ingestion.sources.met.client import fetch_met_record
from app.storage.ingestion_store import Outcome

logger = logging.getLogger(__name__)

FETCHERS: dict[Source, Callable[[httpx.Client, str], RawRecord]] = {
    Source.MET: fetch_met_record,
}

FETCH_FAILED = "fetch_failed"
STORE_FAILED = "store_failed"
MATERIAL_WORDS_SHOWN = 30


class Report:
    """Counts for one run. Safe to share between threads."""

    def __init__(self, show_each: bool = False) -> None:
        self.show_each = show_each
        self._lock = threading.Lock()
        self._outcomes: Counter[str] = Counter()
        self._pending_reasons: Counter[str] = Counter()
        self._materials: Counter[str] = Counter()

    def add(
        self,
        outcome: str,
        pending_reasons: Iterable[str] = (),
        material_raw: str | None = None,
    ) -> None:
        with self._lock:
            self._outcomes[outcome] += 1
            self._pending_reasons.update(pending_reasons)
            if material_raw is not None:
                self._materials[material_raw] += 1

    @property
    def finished(self) -> int:
        with self._lock:
            return self._outcomes.total()

    @property
    def succeeded(self) -> bool:
        """A pending record was received and saved, so it is not a failure."""
        with self._lock:
            return not (self._outcomes[FETCH_FAILED] or self._outcomes[STORE_FAILED])

    def log(self) -> None:
        names = [*Outcome, FETCH_FAILED, STORE_FAILED]
        with self._lock:
            logger.info(
                "summary %s",
                " ".join(f"{name}={self._outcomes[name]}" for name in names),
            )
            for reason, records in self._pending_reasons.most_common():
                logger.info("pending reason=%s records=%d", reason, records)
            self._log_material_words()

    def _log_material_words(self) -> None:
        """List material words nobody has reviewed yet, the most common first."""
        words: Counter[str] = Counter()
        examples: dict[str, str] = {}
        for material_raw, records in self._materials.most_common():
            for word in unreviewed_material_words(material_raw):
                words[word] += records
                examples.setdefault(word, material_raw)

        for word, records in words.most_common(MATERIAL_WORDS_SHOWN):
            logger.info(
                'review material word=%s records=%d example="%s"',
                word,
                records,
                examples[word],
            )
        if len(words) > MATERIAL_WORDS_SHOWN:
            hidden = len(words) - MATERIAL_WORDS_SHOWN
            logger.info("review material %d less common words not shown", hidden)


def save_record(engine: Engine, record: RawRecord, report: Report) -> str | None:
    """Process and store one record. Return an error if it could not be stored."""
    result = process_record(record)
    material_raw = result.artifact.material_raw if result.artifact else None
    name = f"{record.source} {record.source_object_id}"
    try:
        outcome = store_result(engine, record, result)
    except DataError as error:
        # PostgreSQL cannot hold this value. Other records are not affected.
        report.add(STORE_FAILED, material_raw=material_raw)
        logger.error("%s %s: %s", name, STORE_FAILED, error.orig)
        return f"{STORE_FAILED}: {error.orig}"

    report.add(outcome, result.failure_reasons, material_raw)
    if report.show_each:
        reasons = ",".join(result.failure_reasons)
        logger.info("%s %s%s", name, outcome, f" reasons={reasons}" if reasons else "")
    return None


def save_records(engine: Engine, records: Sequence[RawRecord], report: Report) -> None:
    """Process records, and store those that are ready in one transaction.

    One commit for many records is much faster than one each. An object may appear
    only once.
    """
    ready: list[tuple[RawRecord, Artifact]] = []
    one_at_a_time: list[RawRecord] = []
    for record in records:
        result = process_record(record)
        if result.status is ValidationStatus.READY and result.artifact is not None:
            ready.append((record, result.artifact))
        else:
            one_at_a_time.append(record)

    try:
        outcomes = store_ready(engine, ready)
    except DataError:
        # PostgreSQL cannot hold a value in one of them, so it refused them all.
        # Saving them separately finds the bad one and keeps the rest.
        one_at_a_time += [record for record, _ in ready]
    else:
        for (_, artifact), outcome in zip(ready, outcomes, strict=True):
            report.add(outcome, material_raw=artifact.material_raw)

    for record in one_at_a_time:
        save_record(engine, record, report)


def ingest(
    engine: Engine, http: httpx.Client, source: Source, object_ids: Iterable[str]
) -> bool:
    """Process each record on its own. Return whether all were received and saved.

    A broken database stops the run, and running the same command again is safe.
    """
    report = Report(show_each=True)
    for object_id in dict.fromkeys(object_ids):
        try:
            record = FETCHERS[source](http, object_id)
        except FetchError as error:
            report.add(FETCH_FAILED)
            logger.error(
                "%s %s %s reason=%s", source, object_id, FETCH_FAILED, error.reason
            )
        else:
            save_record(engine, record, report)
    report.log()
    return report.succeeded

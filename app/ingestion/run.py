"""Ingest a list of records from one museum, and report what happened."""

import logging
from collections import Counter
from collections.abc import Callable, Iterable

import httpx
from sqlalchemy import Engine
from sqlalchemy.exc import DataError

from app.domain.artifact import Source
from app.ingestion.contracts import RawRecord
from app.ingestion.fetching import FetchError
from app.ingestion.normalization import unreviewed_material_words
from app.ingestion.pipeline import process_record, store_result
from app.ingestion.sources.met.client import fetch_met_record
from app.storage.ingestion_store import Outcome

logger = logging.getLogger(__name__)

FETCHERS: dict[Source, Callable[[httpx.Client, str], RawRecord]] = {
    Source.MET: fetch_met_record,
}

FETCH_FAILED = "fetch_failed"
STORE_FAILED = "store_failed"


def ingest(
    engine: Engine, http: httpx.Client, source: Source, object_ids: Iterable[str]
) -> bool:
    """Process each record on its own. Return whether all could be received and saved.

    A pending record counts as saved. A broken database stops the run, and running
    the same command again is safe.
    """
    fetch = FETCHERS[source]
    counts: Counter[str] = Counter()
    materials: Counter[str] = Counter()

    for object_id in dict.fromkeys(object_ids):
        try:
            record = fetch(http, object_id)
        except FetchError as error:
            counts[FETCH_FAILED] += 1
            logger.error(
                "%s %s %s reason=%s", source, object_id, FETCH_FAILED, error.reason
            )
            continue

        result = process_record(record)
        if result.artifact is not None and result.artifact.material_raw is not None:
            materials[result.artifact.material_raw] += 1

        try:
            outcome = store_result(engine, record, result)
        except DataError as error:
            # PostgreSQL cannot hold this value. Other records are not affected.
            counts[STORE_FAILED] += 1
            logger.error("%s %s %s: %s", source, object_id, STORE_FAILED, error.orig)
            continue

        counts[outcome] += 1
        reasons = ",".join(result.failure_reasons)
        suffix = f" reasons={reasons}" if reasons else ""
        logger.info("%s %s %s%s", source, object_id, outcome, suffix)

    names = [*Outcome, FETCH_FAILED, STORE_FAILED]
    logger.info("summary %s", " ".join(f"{name}={counts[name]}" for name in names))
    _report_materials(materials)
    return counts[FETCH_FAILED] == counts[STORE_FAILED] == 0


def _report_materials(materials: Counter[str]) -> None:
    """List material words nobody has reviewed yet, the most common texts first."""
    for material_raw, records in materials.most_common():
        if words := unreviewed_material_words(material_raw):
            logger.info(
                'review material "%s" records=%d words=%s',
                material_raw,
                records,
                ",".join(words),
            )

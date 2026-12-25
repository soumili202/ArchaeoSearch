"""Command line entry point: python -m app.ingestion met 324062 324063"""

import argparse
import logging
import sys
from collections.abc import Sequence

import httpx

from app.config import database_url
from app.domain.artifact import Source
from app.ingestion.fetching import TIMEOUT_SECONDS
from app.ingestion.run import FETCHERS, ingest
from app.storage.database import DatabaseNotReadyError, connect


def main(
    arguments: Sequence[str] | None = None,
    transport: httpx.BaseTransport | None = None,
) -> int:
    """Return 0 on success, 1 if a record failed and 2 if the run could not start.

    Tests pass a transport so that they never contact a museum.
    """
    parser = argparse.ArgumentParser(
        prog="python -m app.ingestion",
        description="Download museum records and save them to the database.",
    )
    parser.add_argument("source", choices=[source.value for source in FETCHERS])
    parser.add_argument("object_ids", nargs="+", metavar="object_id")
    options = parser.parse_args(arguments)

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    try:
        engine = connect(database_url())
    except (RuntimeError, DatabaseNotReadyError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    try:
        with httpx.Client(timeout=TIMEOUT_SECONDS, transport=transport) as http:
            succeeded = ingest(engine, http, Source(options.source), options.object_ids)
    finally:
        engine.dispose()
    return 0 if succeeded else 1


if __name__ == "__main__":
    sys.exit(main())

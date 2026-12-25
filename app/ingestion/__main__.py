"""Command line entry point.

    python -m app.ingestion met 324062 324063     Fetch these objects
    python -m app.ingestion met --department 3    Load whole departments
    python -m app.ingestion met --all             Load the whole museum
    python -m app.ingestion met --catalogue       Load the published catalogue file
    python -m app.ingestion met --changed         Fetch what changed since then
"""

import argparse
import logging
import sys
from collections.abc import Sequence

import httpx
from sqlalchemy.exc import OperationalError

from app.config import database_url
from app.domain.artifact import Source
from app.ingestion.bulk import (
    DOWNLOADERS,
    MuseumUnavailableError,
    NothingLoadedError,
    load,
    update,
)
from app.ingestion.catalogue import load_catalogue
from app.ingestion.fetching import TIMEOUT_SECONDS, FetchError
from app.ingestion.rate_limit import MINIMUM_RATE, RateLimitedTransport, RateLimiter
from app.ingestion.run import FETCHERS, ingest
from app.storage.database import DatabaseNotReadyError, connect
from app.storage.job_store import LoadAlreadyRunningError

# The Met documents 80 requests per second, but on 2026-12-25 its firewall refused
# us after about 80 per minute. This rate stays just below that.
DEFAULT_RATE = 1.2
MAXIMUM_RATE = 80.0


def _parse(arguments: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m app.ingestion",
        description="Download museum records and save them to the database.",
    )
    parser.add_argument("source", choices=[source.value for source in FETCHERS])
    parser.add_argument("object_ids", nargs="*", metavar="object_id")
    parser.add_argument(
        "--department",
        type=int,
        nargs="+",
        metavar="NUMBER",
        help="load every object in these departments",
    )
    parser.add_argument("--all", action="store_true", help="load the whole museum")
    parser.add_argument(
        "--catalogue",
        action="store_true",
        help="load the museum's published catalogue file (fastest, no image links)",
    )
    parser.add_argument(
        "--changed", action="store_true", help="fetch what changed since the last time"
    )
    parser.add_argument(
        "--every-days",
        type=int,
        default=0,
        metavar="N",
        help="with --changed, do nothing if the last update was under N days ago",
    )
    parser.add_argument(
        "--rate",
        type=float,
        default=DEFAULT_RATE,
        metavar="N",
        help=f"requests per second, up to {MAXIMUM_RATE:g} (default {DEFAULT_RATE})",
    )
    options = parser.parse_args(arguments)
    choices = [
        bool(options.object_ids),
        bool(options.department),
        options.all,
        options.catalogue,
        options.changed,
    ]
    if sum(choices) != 1:
        parser.error(
            "give object IDs, --department, --all, --catalogue or --changed, "
            "and only one of them"
        )
    if not MINIMUM_RATE <= options.rate <= MAXIMUM_RATE:
        parser.error(f"--rate must be from {MINIMUM_RATE:g} to {MAXIMUM_RATE:g}")
    return options


def main(
    arguments: Sequence[str] | None = None,
    transport: httpx.BaseTransport | None = None,
) -> int:
    """Return 0 on success, 1 if records are missing and 2 if the run cannot work.

    Tests pass a transport so that they never contact a museum.
    """
    options = _parse(arguments)
    source = Source(options.source)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)

    try:
        engine = connect(database_url())
    except (RuntimeError, DatabaseNotReadyError) as error:
        return _stop(error, 2)

    if transport is None:
        limits = httpx.Limits(
            max_connections=DOWNLOADERS, max_keepalive_connections=DOWNLOADERS
        )
        transport = httpx.HTTPTransport(limits=limits)
    transport = RateLimitedTransport(transport, RateLimiter(options.rate))

    try:
        with httpx.Client(timeout=TIMEOUT_SECONDS, transport=transport) as http:
            if options.object_ids:
                succeeded = ingest(engine, http, source, options.object_ids)
            elif options.catalogue:
                succeeded = load_catalogue(engine, http, source)
            elif options.changed:
                succeeded = update(engine, http, source, options.every_days)
            else:
                succeeded = load(engine, http, source, options.department)
    except FetchError as error:
        return _stop(f"could not get the list of objects: {error.reason}", 1)
    except MuseumUnavailableError as error:
        return _stop(error, 1)
    except (LoadAlreadyRunningError, NothingLoadedError) as error:
        return _stop(error, 2)
    except OperationalError as error:
        return _stop(f"the database stopped answering: {error.orig}", 2)
    finally:
        engine.dispose()
    return 0 if succeeded else 1


def _stop(error: Exception | str, status: int) -> int:
    print(f"error: {error}", file=sys.stderr)
    return status


if __name__ == "__main__":
    sys.exit(main())

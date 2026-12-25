"""The website and its API. Run it with: uv run --env-file .env uvicorn app.main:app"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError

from app.config import database_url
from app.routers import artifacts, collection, pages

logger = logging.getLogger(__name__)


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.engine = create_engine(database_url(), pool_pre_ping=True)
    yield
    app.state.engine.dispose()


app = FastAPI(
    title="ArchaeoSearch",
    version="1",
    description="Search archaeological artefacts from museum collections.",
    lifespan=_lifespan,
)
app.include_router(artifacts.router)
app.include_router(collection.router)
app.include_router(pages.router)
app.mount("/static", StaticFiles(directory=pages.WEB / "static"), name="static")


@app.exception_handler(OperationalError)
def _database_unavailable(request: Request, error: OperationalError) -> JSONResponse:
    logger.error("database unavailable: %s", error.orig)
    return JSONResponse({"detail": "The database is unavailable."}, status_code=503)

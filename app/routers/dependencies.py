"""Shared by the API routers."""

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import Engine


def _engine(request: Request) -> Engine:
    return request.app.state.engine


DatabaseEngine = Annotated[Engine, Depends(_engine)]

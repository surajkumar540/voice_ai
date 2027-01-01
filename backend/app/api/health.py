"""Health endpoint."""

from typing import Literal

from fastapi import APIRouter, Response, status
from pydantic import BaseModel

from app.db import session

router = APIRouter()


class Health(BaseModel):
    status: Literal["ok", "degraded"]
    database: Literal["up", "down"]


@router.get("/health")
def health(response: Response) -> Health:
    if session.database_is_up():
        return Health(status="ok", database="up")
    response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return Health(status="degraded", database="down")

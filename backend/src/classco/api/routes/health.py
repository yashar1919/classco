from typing import Any

from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError

from classco.core.database import check_database_connection

router = APIRouter(tags=["system"])


class HealthResponse(BaseModel):
    status: str
    service: str
    version: str


@router.get("/health", response_model=HealthResponse)
async def health(request: Request) -> HealthResponse:
    return HealthResponse(
        status="ok",
        service="classco-api",
        version=request.app.state.settings.api_version,
    )


@router.get("/ready", response_model=dict[str, Any])
async def readiness(request: Request) -> dict[str, Any] | JSONResponse:
    try:
        await check_database_connection(request.app.state.engine)
    except SQLAlchemyError:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "status": "not_ready",
                "checks": {"database": "failed"},
                "request_id": request.state.request_id,
            },
        )
    return {"status": "ready", "checks": {"database": "ok"}, "request_id": request.state.request_id}

from fastapi import APIRouter

from classco.api.routes.auth import router as auth_router
from classco.api.routes.education import router as education_router
from classco.api.routes.health import router as health_router
from classco.api.routes.me import router as me_router

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health_router)
api_router.include_router(auth_router)
api_router.include_router(me_router)
api_router.include_router(education_router)

from fastapi import APIRouter

from classco.api.routes.auth import router as auth_router
from classco.api.routes.billing import router as billing_router
from classco.api.routes.education import router as education_router
from classco.api.routes.finance import router as finance_router
from classco.api.routes.health import router as health_router
from classco.api.routes.me import router as me_router
from classco.api.routes.pricing import router as pricing_router
from classco.api.routes.scheduling import router as scheduling_router

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health_router)
api_router.include_router(auth_router)
api_router.include_router(me_router)
api_router.include_router(education_router)
api_router.include_router(scheduling_router)
api_router.include_router(pricing_router)
api_router.include_router(billing_router)
api_router.include_router(finance_router)

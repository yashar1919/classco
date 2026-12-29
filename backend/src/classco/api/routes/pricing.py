from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from classco.core.dependencies import get_current_identity, get_db_session
from classco.core.errors import AppError
from classco.modules.identity.models import Membership, Tenant, UserAccount
from classco.modules.pricing.calculator import PricingCalculationError, SessionFacts
from classco.modules.pricing.schemas import (
    CalculationLineResponse,
    ChargePreviewRequest,
    ChargePreviewResponse,
    DiscountLineResponse,
    PricingComponentCreate,
    PricingDiscountCreate,
    PricingPlanCreate,
    PricingPlanResponse,
    PricingVersionCreate,
    PricingVersionResponse,
)
from classco.modules.pricing.service import (
    add_component,
    add_discount,
    create_plan,
    create_version,
    preview,
)
from classco.modules.scheduling.service import require_mutation_csrf

router = APIRouter(tags=["pricing"])
Identity = tuple[UserAccount, Tenant, Membership]


@router.post(
    "/pricing-plans", response_model=PricingPlanResponse, status_code=status.HTTP_201_CREATED
)
async def create_pricing_plan_route(
    payload: PricingPlanCreate,
    request: Request,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> PricingPlanResponse:
    await require_mutation_csrf(request, session)
    plan = await create_plan(session, identity, payload)
    await session.commit()
    return PricingPlanResponse.model_validate(plan)


@router.post(
    "/pricing-plans/{plan_id}/versions",
    response_model=PricingVersionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_pricing_version_route(
    plan_id: UUID,
    payload: PricingVersionCreate,
    request: Request,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> PricingVersionResponse:
    await require_mutation_csrf(request, session)
    version = await create_version(session, identity, plan_id, payload)
    await session.commit()
    return PricingVersionResponse.model_validate(version)


@router.post("/pricing-versions/{version_id}/components", status_code=status.HTTP_201_CREATED)
async def add_pricing_component_route(
    version_id: UUID,
    payload: PricingComponentCreate,
    request: Request,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> dict[str, str]:
    await require_mutation_csrf(request, session)
    component = await add_component(session, identity, version_id, payload)
    await session.commit()
    return {"id": str(component.id)}


@router.post("/pricing-versions/{version_id}/discounts", status_code=status.HTTP_201_CREATED)
async def add_pricing_discount_route(
    version_id: UUID,
    payload: PricingDiscountCreate,
    request: Request,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> dict[str, str]:
    await require_mutation_csrf(request, session)
    discount = await add_discount(session, identity, version_id, payload)
    await session.commit()
    return {"id": str(discount.id)}


@router.post(
    "/charge-previews", response_model=ChargePreviewResponse, status_code=status.HTTP_200_OK
)
async def charge_preview_route(
    payload: ChargePreviewRequest,
    request: Request,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> ChargePreviewResponse:
    await require_mutation_csrf(request, session)
    try:
        result = await preview(
            session,
            identity[1].id,
            payload.version_id,
            SessionFacts(
                planned_minutes=payload.planned_minutes,
                delivered_minutes=payload.delivered_minutes,
                billable_minutes=payload.billable_minutes,
                outcome=payload.outcome,  # type: ignore[arg-type]
                billing_event=payload.billing_event,  # type: ignore[arg-type]
                calculation_date=payload.calculation_date,
                billing_period_start=payload.billing_period_start,
                billing_period_end=payload.billing_period_end,
            ),
        )
    except PricingCalculationError as exc:
        raise AppError("PRICING_CALCULATION_INVALID", str(exc)) from exc
    return ChargePreviewResponse(
        pricing_version_id=result.pricing_version_id,
        currency=result.currency,
        lines=[
            CalculationLineResponse(
                component_id=line.component_id,
                description=line.description,
                quantity=str(line.quantity),
                unit=line.unit,
                unit_rate_rial=str(line.unit_rate_rial),
                amount_rial=line.amount_rial,
            )
            for line in result.lines
        ],
        discounts=[
            DiscountLineResponse(
                discount_id=discount.discount_id,
                description=discount.description,
                amount_rial=discount.amount_rial,
            )
            for discount in result.discounts
        ],
        subtotal_rial=result.subtotal_rial,
        total_rial=result.total_rial,
        rounding=result.rounding,
        calculator_version=result.calculator_version,
        requires_approval=result.requires_approval,
        warnings=list(result.warnings),
    )

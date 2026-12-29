from dataclasses import replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from classco.core.errors import AppError
from classco.modules.identity.models import Membership, Tenant, UserAccount, utc_now
from classco.modules.pricing.calculator import (
    CalculationResult,
    CustomLineItem,
    PricingPlanSnapshot,
    SessionFacts,
    calculate_charge,
)
from classco.modules.pricing.calculator import PricingComponent as CalculatorComponent
from classco.modules.pricing.calculator import PricingDiscount as CalculatorDiscount
from classco.modules.pricing.models import (
    PricingComponent,
    PricingDiscount,
    PricingPlan,
    PricingVersion,
)
from classco.modules.pricing.schemas import (
    PricingComponentCreate,
    PricingDiscountCreate,
    PricingPlanCreate,
    PricingVersionCreate,
)
from classco.modules.scheduling.models import ScheduledOccurrence

Identity = tuple[UserAccount, Tenant, Membership]


def _not_found(message: str = "Pricing configuration not found") -> AppError:
    return AppError("PRICING_NOT_FOUND", message, 404)


async def create_plan(
    session: AsyncSession, identity: Identity, payload: PricingPlanCreate
) -> PricingPlan:
    user, tenant, _ = identity
    plan = PricingPlan(
        tenant_id=tenant.id,
        name=payload.name,
        created_by_user_id=user.id,
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    session.add(plan)
    await session.flush()
    return plan


async def create_version(
    session: AsyncSession, identity: Identity, plan_id: UUID, payload: PricingVersionCreate
) -> PricingVersion:
    user, tenant, _ = identity
    plan = await session.scalar(
        select(PricingPlan)
        .where(PricingPlan.tenant_id == tenant.id, PricingPlan.id == plan_id)
        .with_for_update()
    )
    if plan is None:
        raise _not_found()
    if payload.effective_until is not None and payload.effective_until <= payload.effective_from:
        raise AppError("INVALID_PRICING_DATES", "effective_until must be after effective_from")
    overlap_end = payload.effective_until or date.max
    overlap = await session.scalar(
        select(PricingVersion.id)
        .where(
            PricingVersion.tenant_id == tenant.id,
            PricingVersion.plan_id == plan_id,
            PricingVersion.effective_from < overlap_end,
            or_(
                PricingVersion.effective_until.is_(None),
                PricingVersion.effective_until > payload.effective_from,
            ),
        )
        .limit(1)
    )
    if overlap is not None:
        raise AppError(
            "PRICING_CONFIGURATION_AMBIGUOUS",
            "Pricing versions for a plan may not overlap",
        )
    number = await session.scalar(
        select(func.coalesce(func.max(PricingVersion.version_number), 0) + 1).where(
            PricingVersion.tenant_id == tenant.id, PricingVersion.plan_id == plan_id
        )
    )
    version = PricingVersion(
        tenant_id=tenant.id,
        plan_id=plan_id,
        version_number=int(number or 1),
        effective_from=payload.effective_from,
        effective_until=payload.effective_until,
        currency=payload.currency,
        calculator_version=payload.calculator_version,
        created_by_user_id=user.id,
        created_at=utc_now(),
    )
    session.add(version)
    await session.flush()
    return version


async def effective_version(
    session: AsyncSession, tenant_id: UUID, plan_id: UUID, on_date: date
) -> PricingVersion:
    version = await session.scalar(
        select(PricingVersion)
        .where(
            PricingVersion.tenant_id == tenant_id,
            PricingVersion.plan_id == plan_id,
            PricingVersion.effective_from <= on_date,
            (PricingVersion.effective_until.is_(None) | (PricingVersion.effective_until > on_date)),
        )
        .order_by(PricingVersion.effective_from.desc(), PricingVersion.version_number.desc())
    )
    if version is None:
        raise _not_found("No pricing version is effective on the requested date")
    return version


async def add_component(
    session: AsyncSession, identity: Identity, version_id: UUID, payload: PricingComponentCreate
) -> PricingComponent:
    _, tenant, _ = identity
    version = await session.scalar(
        select(PricingVersion).where(
            PricingVersion.tenant_id == tenant.id, PricingVersion.id == version_id
        )
    )
    if version is None:
        raise _not_found()
    component_values = payload.model_dump()
    custom_lines = component_values.pop("custom_lines")
    persisted_lines = []
    for line in custom_lines:
        quantity = Decimal(line["quantity"])
        unit_rate = Decimal(line["unit_rate_rial"])
        amount = int((quantity * unit_rate).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        persisted_lines.append(
            {
                "description": line["description"],
                "quantity": str(quantity),
                "unit_rate_rial": str(unit_rate),
                "amount_rial": amount,
            }
        )
    component = PricingComponent(
        tenant_id=tenant.id,
        pricing_version_id=version_id,
        **component_values,
        metadata_json={
            "custom_lines": persisted_lines,
        },
        created_at=utc_now(),
    )
    session.add(component)
    await session.flush()
    return component


async def add_discount(
    session: AsyncSession, identity: Identity, version_id: UUID, payload: PricingDiscountCreate
) -> PricingDiscount:
    _, tenant, _ = identity
    version = await session.scalar(
        select(PricingVersion).where(
            PricingVersion.tenant_id == tenant.id, PricingVersion.id == version_id
        )
    )
    if version is None:
        raise _not_found()
    if payload.scope == "plan" and payload.target_plan_id != version.plan_id:
        raise AppError(
            "INVALID_PRICING_DISCOUNT", "The discount plan target must match the version."
        )
    if payload.scope == "component":
        component = await session.scalar(
            select(PricingComponent).where(
                PricingComponent.tenant_id == tenant.id,
                PricingComponent.pricing_version_id == version_id,
                PricingComponent.id == payload.target_component_id,
            )
        )
        if component is None:
            raise AppError("INVALID_PRICING_DISCOUNT", "The component target is invalid.")
    if payload.scope == "session":
        occurrence = await session.scalar(
            select(ScheduledOccurrence).where(
                ScheduledOccurrence.tenant_id == tenant.id,
                ScheduledOccurrence.id == payload.target_occurrence_id,
            )
        )
        if occurrence is None:
            raise AppError("INVALID_PRICING_DISCOUNT", "The session target is invalid.")
    if (
        payload.scope == "period"
        and payload.target_period_start is not None
        and payload.target_period_end is not None
        and payload.target_period_end <= payload.target_period_start
    ):
        raise AppError("INVALID_PRICING_DISCOUNT", "The discount period must be non-empty.")
    discount = PricingDiscount(
        tenant_id=tenant.id,
        pricing_version_id=version_id,
        **payload.model_dump(),
        created_at=utc_now(),
    )
    session.add(discount)
    await session.flush()
    return discount


async def get_version_snapshot(
    session: AsyncSession, tenant_id: UUID, version_id: UUID
) -> PricingPlanSnapshot:
    version = await session.scalar(
        select(PricingVersion).where(
            PricingVersion.tenant_id == tenant_id, PricingVersion.id == version_id
        )
    )
    if version is None:
        raise _not_found()
    components = list(
        (
            await session.scalars(
                select(PricingComponent).where(
                    PricingComponent.tenant_id == tenant_id,
                    PricingComponent.pricing_version_id == version_id,
                )
            )
        ).all()
    )
    discounts = list(
        (
            await session.scalars(
                select(PricingDiscount).where(
                    PricingDiscount.tenant_id == tenant_id,
                    PricingDiscount.pricing_version_id == version_id,
                )
            )
        ).all()
    )
    return PricingPlanSnapshot(
        version_id=str(version.id),
        version_number=version.version_number,
        currency=version.currency,
        calculator_version=version.calculator_version,
        plan_id=str(version.plan_id),
        components=tuple(
            CalculatorComponent(
                id=str(component.id),
                name=component.name,
                model=component.model,  # type: ignore[arg-type]
                amount_rial=component.amount_rial,
                rate_per_minute_rial=(
                    None
                    if component.rate_per_minute_rial is None
                    else Decimal(component.rate_per_minute_rial)
                ),
                included_minutes=component.included_minutes,
                included_sessions=component.included_sessions,
                adds_charge=component.adds_charge,
                consumes_entitlement=component.consumes_entitlement,
                informational_only=component.informational_only,
                custom_lines=tuple(
                    CustomLineItem(
                        description=item["description"],
                        quantity=Decimal(item["quantity"]),
                        unit_rate_rial=Decimal(item["unit_rate_rial"]),
                    )
                    for item in component.metadata_json.get("custom_lines", [])
                ),
            )
            for component in components
        ),
        discounts=tuple(
            CalculatorDiscount(
                id=str(discount.id),
                name=discount.name,
                discount_type=discount.discount_type,  # type: ignore[arg-type]
                value=Decimal(discount.value),
                stacking=discount.stacking,  # type: ignore[arg-type]
                scope=discount.scope,  # type: ignore[arg-type]
                target_plan_id=(
                    None if discount.target_plan_id is None else str(discount.target_plan_id)
                ),
                target_period_start=discount.target_period_start,
                target_period_end=discount.target_period_end,
                target_occurrence_id=(
                    None
                    if discount.target_occurrence_id is None
                    else str(discount.target_occurrence_id)
                ),
                target_component_id=(
                    None
                    if discount.target_component_id is None
                    else str(discount.target_component_id)
                ),
                valid_from=discount.valid_from,
                valid_until=discount.valid_until,
            )
            for discount in discounts
        ),
    )


async def preview(
    session: AsyncSession, tenant_id: UUID, version_id: UUID, facts: SessionFacts
) -> CalculationResult:
    snapshot = await get_version_snapshot(session, tenant_id, version_id)
    return calculate_charge(snapshot, replace(facts, pricing_plan_id=snapshot.plan_id))

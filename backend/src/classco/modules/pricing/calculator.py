"""Pure pricing calculation domain service."""

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

PricingModel = Literal[
    "hourly",
    "per_session",
    "monthly_fixed",
    "package_sessions",
    "package_duration",
    "stored_value",
    "custom",
    "manual",
    "hybrid",
]
DiscountType = Literal["fixed", "percentage"]


class PricingCalculationError(ValueError):
    """Raised when a pricing input cannot produce a safe calculation."""


@dataclass(frozen=True, slots=True)
class PricingDiscount:
    id: str
    name: str
    discount_type: DiscountType
    value: Decimal
    stacking: Literal["stack", "best_of", "exclusive", "sequential"] = "sequential"
    scope: Literal["plan", "period", "session", "component"] = "plan"
    target_plan_id: str | None = None
    target_period_start: date | None = None
    target_period_end: date | None = None
    target_occurrence_id: str | None = None
    target_component_id: str | None = None
    valid_from: date | None = None
    valid_until: date | None = None


@dataclass(frozen=True, slots=True)
class PricingComponent:
    id: str
    name: str
    model: PricingModel
    amount_rial: int = 0
    rate_per_minute_rial: Decimal | None = None
    included_minutes: int | None = None
    included_sessions: int | None = None
    adds_charge: bool = True
    consumes_entitlement: bool = False
    informational_only: bool = False
    custom_lines: tuple["CustomLineItem", ...] = ()


@dataclass(frozen=True, slots=True)
class CustomLineItem:
    description: str
    quantity: Decimal
    unit_rate_rial: Decimal


@dataclass(frozen=True, slots=True)
class PricingPlanSnapshot:
    version_id: str
    version_number: int
    currency: str
    components: tuple[PricingComponent, ...]
    discounts: tuple[PricingDiscount, ...] = ()
    calculator_version: str = "pricing-v1"
    plan_id: str | None = None


@dataclass(frozen=True, slots=True)
class SessionFacts:
    planned_minutes: int
    delivered_minutes: int | None = None
    outcome: Literal["delivered", "partial", "cancelled", "no_show", "scheduled"] = "delivered"
    billable_minutes: int | None = None
    billing_event: Literal["session", "monthly_period", "package_purchase"] = "session"
    calculation_date: date | None = None
    pricing_plan_id: str | None = None
    occurrence_id: str | None = None
    billing_period_start: date | None = None
    billing_period_end: date | None = None


@dataclass(frozen=True, slots=True)
class CalculationLine:
    component_id: str
    description: str
    quantity: Decimal
    unit: str
    unit_rate_rial: Decimal
    amount_rial: int


@dataclass(frozen=True, slots=True)
class DiscountLine:
    discount_id: str
    description: str
    amount_rial: int


@dataclass(frozen=True, slots=True)
class CalculationResult:
    pricing_version_id: str
    currency: str
    lines: tuple[CalculationLine, ...]
    discounts: tuple[DiscountLine, ...]
    subtotal_rial: int
    total_rial: int
    rounding: str
    calculator_version: str
    requires_approval: bool
    warnings: tuple[str, ...]


def _money(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _validate(snapshot: PricingPlanSnapshot, facts: SessionFacts) -> None:
    if snapshot.currency != "IRR":
        raise PricingCalculationError("Only integer Rial (IRR) is supported")
    if facts.planned_minutes <= 0:
        raise PricingCalculationError("planned_minutes must be positive")
    if facts.delivered_minutes is not None and facts.delivered_minutes < 0:
        raise PricingCalculationError("delivered_minutes cannot be negative")
    if facts.billable_minutes is not None and facts.billable_minutes < 0:
        raise PricingCalculationError("billable_minutes cannot be negative")
    for component in snapshot.components:
        if component.amount_rial < 0:
            raise PricingCalculationError("component amounts cannot be negative")
        if component.rate_per_minute_rial is not None and component.rate_per_minute_rial < 0:
            raise PricingCalculationError("component rates cannot be negative")
        if component.informational_only and component.adds_charge:
            raise PricingCalculationError("informational components cannot add charges")


def _minutes(facts: SessionFacts) -> int:
    if facts.billable_minutes is not None:
        return facts.billable_minutes
    if facts.delivered_minutes is not None:
        return facts.delivered_minutes
    return facts.planned_minutes


def _discount_applies(
    discount: PricingDiscount, snapshot: PricingPlanSnapshot, facts: SessionFacts
) -> bool:
    if facts.calculation_date is not None:
        if discount.valid_from is not None and facts.calculation_date < discount.valid_from:
            return False
        if discount.valid_until is not None and facts.calculation_date >= discount.valid_until:
            return False
    elif discount.valid_from is not None or discount.valid_until is not None:
        raise PricingCalculationError("discount validity requires a calculation date")
    if discount.scope == "plan":
        return facts.pricing_plan_id == discount.target_plan_id == snapshot.plan_id
    if discount.scope == "period":
        return (
            facts.billing_period_start == discount.target_period_start
            and facts.billing_period_end == discount.target_period_end
        )
    if discount.scope == "session":
        return facts.occurrence_id == discount.target_occurrence_id
    if discount.scope == "component":
        return any(
            component.id == discount.target_component_id for component in snapshot.components
        )
    raise PricingCalculationError(f"unsupported discount scope: {discount.scope}")


def calculate_charge(snapshot: PricingPlanSnapshot, facts: SessionFacts) -> CalculationResult:
    """Calculate a charge without database, HTTP, or floating-point dependencies."""
    _validate(snapshot, facts)
    minutes = _minutes(facts)
    lines: list[CalculationLine] = []
    warnings: list[str] = []

    for component in snapshot.components:
        if component.informational_only or not component.adds_charge:
            continue
        if component.model == "hourly":
            rate = component.rate_per_minute_rial
            if rate is None:
                raise PricingCalculationError(f"{component.model} requires a per-minute rate")
            quantity = Decimal(minutes)
            amount = _money(quantity * rate)
            description = f"{component.name} ({minutes} minutes)"
            lines.append(
                CalculationLine(component.id, description, quantity, "minute", rate, amount)
            )
        elif component.model == "monthly_fixed":
            if facts.billing_event != "monthly_period":
                warnings.append(
                    f"{component.name} applies only to an explicit monthly billing period"
                )
                continue
            lines.append(
                CalculationLine(
                    component.id,
                    component.name,
                    Decimal(1),
                    "billing_period",
                    Decimal(component.amount_rial),
                    component.amount_rial,
                )
            )
        elif component.model in {"package_sessions", "package_duration", "stored_value"}:
            if facts.billing_event != "package_purchase":
                if component.consumes_entitlement:
                    warnings.append(
                        f"{component.name} consumes entitlement and is not charged per session"
                    )
                    continue
                raise PricingCalculationError(
                    f"{component.model} requires an explicit package purchase"
                )
            lines.append(
                CalculationLine(
                    component.id,
                    component.name,
                    Decimal(1),
                    "package",
                    Decimal(component.amount_rial),
                    component.amount_rial,
                )
            )
        elif component.model in {"per_session", "manual"}:
            lines.append(
                CalculationLine(
                    component.id,
                    component.name,
                    Decimal(1),
                    "session",
                    Decimal(component.amount_rial),
                    component.amount_rial,
                )
            )
        elif component.model == "custom":
            if not component.custom_lines:
                raise PricingCalculationError("custom requires structured named line items")
            for custom_line in component.custom_lines:
                if custom_line.quantity <= 0:
                    raise PricingCalculationError("custom line quantities must be positive")
                if custom_line.unit_rate_rial < 0:
                    raise PricingCalculationError("custom line unit rates cannot be negative")
                amount = _money(custom_line.quantity * custom_line.unit_rate_rial)
                lines.append(
                    CalculationLine(
                        component.id,
                        custom_line.description,
                        custom_line.quantity,
                        "line_item",
                        custom_line.unit_rate_rial,
                        amount,
                    )
                )
        elif component.model == "hybrid":
            if component.rate_per_minute_rial is None and component.amount_rial == 0:
                raise PricingCalculationError("hybrid requires a base amount or per-minute rate")
            quantity = Decimal(minutes)
            amount = _money(
                Decimal(component.amount_rial)
                + quantity * (component.rate_per_minute_rial or Decimal(0))
            )
            lines.append(
                CalculationLine(
                    component.id,
                    component.name,
                    quantity,
                    "minute",
                    component.rate_per_minute_rial or Decimal(0),
                    amount,
                )
            )
        else:
            raise PricingCalculationError(f"unsupported pricing model: {component.model}")

    if not lines:
        if warnings:
            return CalculationResult(
                pricing_version_id=snapshot.version_id,
                currency=snapshot.currency,
                lines=(),
                discounts=(),
                subtotal_rial=0,
                total_rial=0,
                rounding="IRR integer, ROUND_HALF_UP at line and discount boundaries",
                calculator_version=snapshot.calculator_version,
                requires_approval=True,
                warnings=tuple(warnings),
            )
        raise PricingCalculationError("pricing configuration has no chargeable component")

    subtotal = sum(line.amount_rial for line in lines)
    sequential_total = Decimal(subtotal)
    discount_lines: list[DiscountLine] = []
    discounts = tuple(
        discount
        for discount in snapshot.discounts
        if _discount_applies(discount, snapshot, facts)
    )
    if any(discount.stacking == "exclusive" for discount in discounts) and len(discounts) > 1:
        raise PricingCalculationError("exclusive discounts cannot be combined")
    if discounts and all(discount.stacking == "best_of" for discount in discounts):
        discounts = (max(discounts, key=lambda discount: discount.value),)
    for discount in discounts:
        if discount.value < 0:
            raise PricingCalculationError("discount values cannot be negative")
        if discount.discount_type == "fixed":
            discount_base = sequential_total
            if discount.scope == "component":
                discount_base = Decimal(
                    sum(
                        line.amount_rial
                        for line in lines
                        if line.component_id == discount.target_component_id
                    )
                )
            amount = min(_money(discount.value), _money(discount_base))
        elif discount.discount_type == "percentage":
            if discount.value > 100:
                raise PricingCalculationError("percentage discounts cannot exceed 100")
            discount_base = sequential_total
            if discount.scope == "component":
                discount_base = Decimal(
                    sum(
                        line.amount_rial
                        for line in lines
                        if line.component_id == discount.target_component_id
                    )
                )
            amount = _money(discount_base * discount.value / Decimal(100))
        else:
            raise PricingCalculationError(f"unsupported discount type: {discount.discount_type}")
        amount = min(amount, _money(sequential_total))
        discount_lines.append(DiscountLine(discount.id, discount.name, amount))
        if discount.stacking == "stack":
            sequential_total -= Decimal(amount)
        else:
            sequential_total -= Decimal(amount)

    total = max(0, _money(sequential_total))
    if facts.outcome in {"cancelled", "no_show"}:
        warnings.append("Cancellation treatment requires explicit approval")
    return CalculationResult(
        pricing_version_id=snapshot.version_id,
        currency=snapshot.currency,
        lines=tuple(lines),
        discounts=tuple(discount_lines),
        subtotal_rial=subtotal,
        total_rial=total,
        rounding="IRR integer, ROUND_HALF_UP at line and discount boundaries",
        calculator_version=snapshot.calculator_version,
        requires_approval=bool(warnings),
        warnings=tuple(warnings),
    )

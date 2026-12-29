from dataclasses import replace
from datetime import date
from decimal import Decimal
from uuid import UUID

import pytest

from classco.modules.pricing.calculator import (
    CustomLineItem,
    PricingCalculationError,
    PricingComponent,
    PricingDiscount,
    PricingPlanSnapshot,
    SessionFacts,
    calculate_charge,
)
from classco.modules.pricing.schemas import PricingDiscountCreate


def snapshot(
    *components: PricingComponent, discounts: tuple[PricingDiscount, ...] = ()
) -> PricingPlanSnapshot:
    return PricingPlanSnapshot("version-1", 1, "IRR", tuple(components), discounts)


def test_hourly_uses_decimal_minute_rate_and_rounds_once() -> None:
    result = calculate_charge(
        snapshot(
            PricingComponent("hourly", "Hourly", "hourly", rate_per_minute_rial=Decimal("125.5"))
        ),
        SessionFacts(planned_minutes=60),
    )
    assert result.subtotal_rial == 7530
    assert result.total_rial == 7530


def test_per_session_does_not_depend_on_duration() -> None:
    plan = snapshot(PricingComponent("session", "Session", "per_session", amount_rial=100000))
    assert calculate_charge(plan, SessionFacts(planned_minutes=30)).total_rial == 100000
    assert calculate_charge(plan, SessionFacts(planned_minutes=120)).total_rial == 100000


def test_percentage_discount_is_capped_and_sequential() -> None:
    result = calculate_charge(
        snapshot(
            PricingComponent("session", "Session", "per_session", amount_rial=100000),
            discounts=(PricingDiscount("discount", "Ten percent", "percentage", Decimal("10")),),
        ),
        SessionFacts(planned_minutes=60),
    )
    assert result.discounts[0].amount_rial == 10000
    assert result.total_rial == 90000


def test_monthly_requires_monthly_billing_event() -> None:
    plan = snapshot(
        PricingComponent("monthly", "Monthly", "monthly_fixed", amount_rial=500000)
    )
    session_result = calculate_charge(plan, SessionFacts(planned_minutes=60))
    assert session_result.total_rial == 0
    assert session_result.requires_approval is True
    assert (
        calculate_charge(
            plan, SessionFacts(planned_minutes=60, billing_event="monthly_period")
        ).total_rial
        == 500000
    )


def test_custom_uses_structured_named_line_items() -> None:
    plan = snapshot(
        PricingComponent(
            "custom",
            "Materials",
            "custom",
            custom_lines=(
                CustomLineItem("Workbook", Decimal("2"), Decimal("6000")),
                CustomLineItem("Markers", Decimal("4"), Decimal("2000")),
            ),
        )
    )
    result = calculate_charge(plan, SessionFacts(planned_minutes=60))
    assert result.total_rial == 20000
    assert [line.description for line in result.lines] == ["Workbook", "Markers"]
    assert [line.amount_rial for line in result.lines] == [12000, 8000]


def test_custom_rejects_zero_quantity_and_negative_unit_rate() -> None:
    with pytest.raises(PricingCalculationError):
        calculate_charge(
            snapshot(
                PricingComponent(
                    "custom",
                    "Materials",
                    "custom",
                    custom_lines=(CustomLineItem("Invalid", Decimal("0"), Decimal("1")),),
                )
            ),
            SessionFacts(planned_minutes=1),
        )
    with pytest.raises(PricingCalculationError):
        calculate_charge(
            snapshot(
                PricingComponent(
                    "custom",
                    "Materials",
                    "custom",
                    custom_lines=(CustomLineItem("Invalid", Decimal("1"), Decimal("-1")),),
                )
            ),
            SessionFacts(planned_minutes=1),
        )


def test_custom_rounds_decimal_line_amount_half_up() -> None:
    result = calculate_charge(
        snapshot(
            PricingComponent(
                "custom",
                "Materials",
                "custom",
                custom_lines=(CustomLineItem("Rounded", Decimal("1.5"), Decimal("1.5")),),
            )
        ),
        SessionFacts(planned_minutes=1),
    )
    assert result.lines[0].amount_rial == 2


def test_discount_scopes_and_validity_boundaries() -> None:
    components = (
        PricingComponent("first", "First", "per_session", amount_rial=10000),
        PricingComponent("second", "Second", "per_session", amount_rial=20000),
    )
    discounts = (
        PricingDiscount(
            "plan", "Plan", "fixed", Decimal("1000"), target_plan_id="plan-1"
        ),
        PricingDiscount(
            "period",
            "Period",
            "fixed",
            Decimal("1000"),
            scope="period",
            target_period_start=date(2027, 1, 1),
            target_period_end=date(2027, 2, 1),
        ),
        PricingDiscount(
            "session",
            "Session",
            "fixed",
            Decimal("1000"),
            scope="session",
            target_occurrence_id="occurrence-1",
        ),
        PricingDiscount(
            "component",
            "Component",
            "percentage",
            Decimal("10"),
            scope="component",
            target_component_id="first",
        ),
        PricingDiscount(
            "bounded",
            "Bounded",
            "fixed",
            Decimal("500"),
            target_plan_id="plan-1",
            valid_from=date(2027, 1, 1),
            valid_until=date(2027, 2, 1),
        ),
    )
    plan = PricingPlanSnapshot("version-1", 1, "IRR", components, discounts, plan_id="plan-1")
    facts = SessionFacts(
        planned_minutes=1,
        pricing_plan_id="plan-1",
        occurrence_id="occurrence-1",
        billing_period_start=date(2027, 1, 1),
        billing_period_end=date(2027, 2, 1),
        calculation_date=date(2027, 1, 1),
    )
    result = calculate_charge(plan, facts)
    assert {line.discount_id for line in result.discounts} == {
        "plan",
        "period",
        "session",
        "component",
        "bounded",
    }
    assert result.discounts[-1].amount_rial == 500

    after_end = calculate_charge(
        plan, replace(facts, calculation_date=date(2027, 2, 1))
    )
    assert "bounded" not in {line.discount_id for line in after_end.discounts}


def test_discount_schema_rejects_charge_and_wrong_scope_targets() -> None:
    with pytest.raises(ValueError):
        PricingDiscountCreate(
            name="Charge",
            discount_type="fixed",
            value=100,
            scope="charge",  # type: ignore[arg-type]
            target_plan_id=UUID("00000000-0000-0000-0000-000000000001"),
        )
    with pytest.raises(ValueError):
        PricingDiscountCreate(
            name="Mixed",
            discount_type="fixed",
            value=100,
            scope="plan",
            target_plan_id=UUID("00000000-0000-0000-0000-000000000001"),
            target_occurrence_id=UUID("00000000-0000-0000-0000-000000000002"),
        )


def test_cancellation_requires_approval() -> None:
    result = calculate_charge(
        snapshot(PricingComponent("session", "Session", "per_session", amount_rial=100000)),
        SessionFacts(planned_minutes=60, outcome="cancelled"),
    )
    assert result.requires_approval is True
    assert result.total_rial == 100000

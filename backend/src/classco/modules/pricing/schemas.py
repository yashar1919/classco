from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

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


class CustomLineItemCreate(BaseModel):
    description: str = Field(min_length=1, max_length=240)
    quantity: Decimal = Field(gt=0)
    unit_rate_rial: Decimal = Field(ge=0)


class PricingPlanCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)


class PricingVersionCreate(BaseModel):
    effective_from: date
    effective_until: date | None = None
    currency: str = "IRR"
    calculator_version: str = Field(default="pricing-v1", max_length=32)

    @field_validator("currency")
    @classmethod
    def validate_currency(cls, value: str) -> str:
        if value != "IRR":
            raise ValueError("only IRR is currently supported")
        return value


class PricingComponentCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    model: PricingModel
    amount_rial: int = Field(default=0, ge=0)
    rate_per_minute_rial: int | None = Field(default=None, ge=0)
    included_minutes: int | None = Field(default=None, ge=0)
    included_sessions: int | None = Field(default=None, ge=0)
    adds_charge: bool = True
    consumes_entitlement: bool = False
    informational_only: bool = False
    custom_lines: list["CustomLineItemCreate"] = Field(default_factory=list)


class PricingDiscountCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    discount_type: Literal["fixed", "percentage"]
    value: int = Field(ge=0)
    stacking: Literal["stack", "best_of", "exclusive", "sequential"] = "sequential"
    scope: Literal["plan", "period", "session", "component"]
    target_plan_id: UUID | None = None
    target_period_start: date | None = None
    target_period_end: date | None = None
    target_occurrence_id: UUID | None = None
    target_component_id: UUID | None = None
    valid_from: date | None = None
    valid_until: date | None = None

    @model_validator(mode="after")
    def validate_scope_target(self) -> "PricingDiscountCreate":
        targets = {
            "plan": self.target_plan_id,
            "period": self.target_period_start,
            "session": self.target_occurrence_id,
            "component": self.target_component_id,
        }
        if targets[self.scope] is None:
            raise ValueError(f"{self.scope} scope requires its target")
        if any(
            value is not None
            for scope, value in targets.items()
            if scope != self.scope
        ):
            raise ValueError("only the selected scope target may be provided")
        if self.scope == "period" and self.target_period_end is None:
            raise ValueError("period scope requires target_period_end")
        if self.scope != "period" and (
            self.target_period_end is not None
            or self.target_period_start is not None
        ):
            raise ValueError("period targets are only valid for period scope")
        if self.valid_until is not None and self.valid_from is not None:
            if self.valid_until <= self.valid_from:
                raise ValueError("valid_until must be after valid_from")
        return self


class PricingPlanResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    name: str
    status: str
    created_at: datetime
    updated_at: datetime


class PricingVersionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    plan_id: UUID
    version_number: int
    effective_from: date
    effective_until: date | None
    currency: str
    calculator_version: str
    created_at: datetime


class ChargePreviewRequest(BaseModel):
    version_id: UUID
    planned_minutes: int = Field(gt=0)
    delivered_minutes: int | None = Field(default=None, ge=0)
    billable_minutes: int | None = Field(default=None, ge=0)
    outcome: str = "delivered"
    billing_event: str = "session"
    calculation_date: date | None = None
    billing_period_start: date | None = None
    billing_period_end: date | None = None


class CalculationLineResponse(BaseModel):
    component_id: str
    description: str
    quantity: str
    unit: str
    unit_rate_rial: str
    amount_rial: int


class DiscountLineResponse(BaseModel):
    discount_id: str
    description: str
    amount_rial: int


class ChargePreviewResponse(BaseModel):
    pricing_version_id: str
    currency: str
    lines: list[CalculationLineResponse]
    discounts: list[DiscountLineResponse]
    subtotal_rial: int
    total_rial: int
    rounding: str
    calculator_version: str
    requires_approval: bool
    warnings: list[str]

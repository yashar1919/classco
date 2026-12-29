from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


class ChargeSuggestionCreate(BaseModel):
    version_id: UUID
    planned_minutes: int | None = Field(default=None, gt=0)
    delivered_minutes: int | None = Field(default=None, ge=0)
    billable_minutes: int | None = Field(default=None, ge=0)
    outcome: str = "delivered"
    billing_event: str = "session"
    student_id: UUID | None = None
    class_id: UUID | None = None
    enrollment_id: UUID | None = None
    occurrence_id: UUID | None = None
    calculation_date: date | None = None
    billing_period_start: date | None = None
    billing_period_end: date | None = None

    @model_validator(mode="after")
    def validate_duration_source(self) -> "ChargeSuggestionCreate":
        if self.occurrence_id is None and self.planned_minutes is None:
            raise ValueError("planned_minutes is required without occurrence_id")
        return self


class ChargeApproveRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class ChargeSuggestionResponse(BaseModel):
    id: UUID
    tenant_id: UUID
    pricing_version_id: UUID
    snapshot_id: UUID
    amount_rial: int
    currency: str
    status: str
    requires_approval: bool
    student_id: UUID | None
    class_id: UUID | None
    enrollment_id: UUID | None
    occurrence_id: UUID | None
    created_at: datetime


class ChargeResponse(BaseModel):
    id: UUID
    tenant_id: UUID
    suggestion_id: UUID
    snapshot_id: UUID
    amount_rial: int
    currency: str
    status: str
    idempotency_key: str
    approved_by_user_id: UUID
    approved_at: datetime
    approval_reason: str | None

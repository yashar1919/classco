from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, Field


class ChargePostResponse(BaseModel):
    journal_id: UUID
    charge_id: UUID
    amount_rial: int
    status: str


class PaymentCreate(BaseModel):
    student_id: UUID | None = None
    amount_rial: int = Field(gt=0)
    method: str = Field(min_length=1, max_length=32)
    payer: str | None = Field(default=None, max_length=240)
    external_reference: str | None = Field(default=None, max_length=200)
    note: str | None = Field(default=None, max_length=500)
    received_at: datetime


class PaymentResponse(BaseModel):
    id: UUID
    tenant_id: UUID
    student_id: UUID | None
    amount_rial: int
    currency: str
    method: str
    payer: str | None
    external_reference: str | None
    note: str | None
    status: str
    idempotency_key: str
    received_at: datetime
    posted_at: datetime

    model_config = {"from_attributes": True}


class AllocationCreate(BaseModel):
    charge_id: UUID
    amount_rial: int = Field(gt=0)


class AllocationResponse(BaseModel):
    id: UUID
    payment_id: UUID | None
    credit_account_id: UUID | None
    charge_id: UUID
    amount_rial: int
    idempotency_key: str
    created_at: datetime

    model_config = {"from_attributes": True}


class CustomerCreditResponse(BaseModel):
    id: UUID
    tenant_id: UUID
    student_id: UUID
    balance_rial: int


class CustomerCreditAllocationCreate(BaseModel):
    charge_id: UUID
    amount_rial: int = Field(gt=0)


class RefundCreate(BaseModel):
    amount_rial: int | None = Field(default=None, gt=0)
    package_purchase_id: UUID | None = None
    quantity: int | None = Field(default=None, gt=0)
    reason: str = Field(min_length=1, max_length=500)


class RefundResponse(BaseModel):
    id: UUID
    payment_id: UUID
    package_purchase_id: UUID | None
    grant_id: UUID | None
    amount_rial: int
    refunded_quantity: int | None
    reason: str
    status: str
    idempotency_key: str
    created_at: datetime

    model_config = {"from_attributes": True}


class PackagePurchaseCreate(BaseModel):
    pricing_version_id: UUID
    component_id: UUID
    student_id: UUID
    enrollment_id: UUID
    payment_id: UUID | None = None
    expires_at: date | None = None


class PackagePurchaseResponse(BaseModel):
    id: UUID
    pricing_version_id: UUID
    component_id: UUID
    payment_id: UUID | None
    student_id: UUID
    enrollment_id: UUID
    quantity: int
    amount_rial: int
    unit: str
    expires_at: date | None
    idempotency_key: str
    created_at: datetime

    model_config = {"from_attributes": True}


class EntitlementConsumeCreate(BaseModel):
    quantity: int = Field(gt=0)
    occurrence_id: UUID | None = None
    reason: str = Field(min_length=1, max_length=500)
    source_movement_id: UUID | None = None


class ExternalRefundSettlementCreate(BaseModel):
    external_reference: str = Field(min_length=1, max_length=200)
    note: str | None = Field(default=None, max_length=500)


class ExternalRefundSettlementResponse(BaseModel):
    id: UUID
    refund_id: UUID
    external_reference: str
    note: str | None
    reported_at: datetime

    model_config = {"from_attributes": True}


class EntitlementMovementResponse(BaseModel):
    id: UUID
    account_id: UUID
    grant_id: UUID | None
    operation_id: UUID
    reversal_of_movement_id: UUID | None
    occurrence_id: UUID | None
    movement_type: str
    quantity: int
    reason: str
    idempotency_key: str
    effective_at: datetime
    created_at: datetime

    model_config = {"from_attributes": True}

from datetime import date, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from classco.infrastructure.persistence.base import Base
from classco.modules.identity.models import utc_now


class FinancialJournal(Base):
    __tablename__ = "financial_journals"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="financial_journals_tenant_id_id_key"),
        UniqueConstraint(
            "tenant_id", "idempotency_key", name="financial_journals_tenant_id_idempotency_key_key"
        ),
        UniqueConstraint(
            "tenant_id", "charge_id", name="financial_journals_tenant_id_charge_id_key"
        ),
        Index(
            "uq_financial_journal_payment_type_non_refund",
            "tenant_id",
            "payment_id",
            "entry_type",
            unique=True,
            postgresql_where=text("entry_type NOT IN ('refund', 'allocation')"),
        ),
        CheckConstraint(
            "status IN ('draft', 'posted', 'reversed')", name="ck_financial_journal_status"
        ),
        CheckConstraint("entry_type <> ''", name="ck_financial_journal_entry_type"),
        ForeignKeyConstraint(
            ["tenant_id", "charge_id"],
            ["charges.tenant_id", "charges.id"],
            ondelete="RESTRICT",
            name="fk_financial_journal_charge_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "payment_id"],
            ["payments.tenant_id", "payments.id"],
            ondelete="RESTRICT",
            name="fk_financial_journal_payment_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "refund_id"],
            ["refunds.tenant_id", "refunds.id"],
            ondelete="RESTRICT",
            name="fk_financial_journal_refund_tenant",
        ),
        Index("ix_financial_journals_tenant_posted", "tenant_id", "posted_at"),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    entry_type: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="posted", nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="IRR", nullable=False)
    charge_id: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    payment_id: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    refund_id: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), default=dict, nullable=False
    )
    posted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    created_by_user_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("user_accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )


class FinancialJournalLine(Base):
    __tablename__ = "financial_journal_lines"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="financial_journal_lines_tenant_id_id_key"),
        CheckConstraint(
            "account IN ("
            "'receivable', 'revenue', 'received_funds', 'customer_credit', "
            "'discount', 'refund', 'adjustment')",
            name="ck_financial_journal_line_account",
        ),
        CheckConstraint(
            "direction IN ('debit', 'credit')", name="ck_financial_journal_line_direction"
        ),
        CheckConstraint("amount_rial > 0", name="ck_financial_journal_line_amount"),
        ForeignKeyConstraint(
            ["tenant_id", "journal_id"],
            ["financial_journals.tenant_id", "financial_journals.id"],
            ondelete="RESTRICT",
            name="fk_financial_journal_line_journal_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "credit_account_id"],
            ["customer_credit_accounts.tenant_id", "customer_credit_accounts.id"],
            ondelete="RESTRICT",
            name="fk_financial_journal_line_credit_account_tenant",
        ),
        Index("ix_financial_journal_lines_tenant_journal", "tenant_id", "journal_id"),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    journal_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    credit_account_id: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    account: Mapped[str] = mapped_column(String(32), nullable=False)
    direction: Mapped[str] = mapped_column(String(8), nullable=False)
    amount_rial: Mapped[int] = mapped_column(BigInteger, nullable=False)
    description: Mapped[str] = mapped_column(String(500), nullable=False)


class Payment(Base):
    __tablename__ = "payments"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="payments_tenant_id_id_key"),
        UniqueConstraint(
            "tenant_id", "idempotency_key", name="payments_tenant_id_idempotency_key_key"
        ),
        CheckConstraint("amount_rial > 0", name="ck_payment_amount"),
        CheckConstraint("status IN ('posted', 'reversed')", name="ck_payment_status"),
        ForeignKeyConstraint(
            ["tenant_id", "student_id"],
            ["students.tenant_id", "students.id"],
            ondelete="RESTRICT",
            name="fk_payment_student_tenant",
        ),
        Index("ix_payments_tenant_received", "tenant_id", "received_at"),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    student_id: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    amount_rial: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="IRR", nullable=False)
    method: Mapped[str] = mapped_column(String(32), nullable=False)
    payer: Mapped[str | None] = mapped_column(String(240))
    external_reference: Mapped[str | None] = mapped_column(String(200))
    note: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(16), default="posted", nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    posted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    created_by_user_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("user_accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )


class PaymentAllocation(Base):
    __tablename__ = "payment_allocations"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="payment_allocations_tenant_id_id_key"),
        UniqueConstraint(
            "tenant_id", "idempotency_key", name="payment_allocations_tenant_id_idempotency_key_key"
        ),
        CheckConstraint("amount_rial > 0", name="ck_payment_allocation_amount"),
        ForeignKeyConstraint(
            ["tenant_id", "payment_id"],
            ["payments.tenant_id", "payments.id"],
            ondelete="RESTRICT",
            name="fk_payment_allocation_payment_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "credit_account_id"],
            ["customer_credit_accounts.tenant_id", "customer_credit_accounts.id"],
            ondelete="RESTRICT",
            name="fk_payment_allocation_credit_account_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "charge_id"],
            ["charges.tenant_id", "charges.id"],
            ondelete="RESTRICT",
            name="fk_payment_allocation_charge_tenant",
        ),
        Index("ix_payment_allocations_tenant_payment", "tenant_id", "payment_id"),
        Index("ix_payment_allocations_tenant_charge", "tenant_id", "charge_id"),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    payment_id: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    credit_account_id: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    charge_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    amount_rial: Mapped[int] = mapped_column(BigInteger, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by_user_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("user_accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class RefundSourceAllocation(Base):
    __tablename__ = "refund_source_allocations"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="refund_source_allocations_tenant_id_id_key"),
        UniqueConstraint(
            "tenant_id",
            "refund_id",
            "payment_allocation_id",
            name="refund_source_allocations_tenant_refund_allocation_key",
        ),
        CheckConstraint("amount_rial > 0", name="ck_refund_source_allocation_amount"),
        ForeignKeyConstraint(
            ["tenant_id", "refund_id"],
            ["refunds.tenant_id", "refunds.id"],
            ondelete="RESTRICT",
            name="fk_refund_source_allocation_refund_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "payment_allocation_id"],
            ["payment_allocations.tenant_id", "payment_allocations.id"],
            ondelete="RESTRICT",
            name="fk_refund_source_allocation_payment_allocation_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "source_journal_line_id"],
            ["financial_journal_lines.tenant_id", "financial_journal_lines.id"],
            ondelete="RESTRICT",
            name="fk_refund_source_allocation_journal_line_tenant",
        ),
        Index("ix_refund_source_allocations_tenant_refund", "tenant_id", "refund_id"),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    refund_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    payment_allocation_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), nullable=False
    )
    source_journal_line_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), nullable=False
    )
    amount_rial: Mapped[int] = mapped_column(BigInteger, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class Refund(Base):
    __tablename__ = "refunds"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="refunds_tenant_id_id_key"),
        UniqueConstraint(
            "tenant_id", "idempotency_key", name="refunds_tenant_id_idempotency_key_key"
        ),
        CheckConstraint("amount_rial > 0", name="ck_refund_amount"),
        CheckConstraint("status IN ('posted', 'reversed')", name="ck_refund_status"),
        ForeignKeyConstraint(
            ["tenant_id", "payment_id"],
            ["payments.tenant_id", "payments.id"],
            ondelete="RESTRICT",
            name="fk_refund_payment_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "package_purchase_id"],
            ["package_purchases.tenant_id", "package_purchases.id"],
            ondelete="RESTRICT",
            name="fk_refund_package_purchase_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "grant_id"],
            ["entitlement_grants.tenant_id", "entitlement_grants.id"],
            ondelete="RESTRICT",
            name="fk_refund_grant_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "credit_account_id"],
            ["customer_credit_accounts.tenant_id", "customer_credit_accounts.id"],
            ondelete="RESTRICT",
            name="fk_refund_credit_account_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "source_charge_id"],
            ["charges.tenant_id", "charges.id"],
            ondelete="RESTRICT",
            name="fk_refund_source_charge_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "source_journal_id"],
            ["financial_journals.tenant_id", "financial_journals.id"],
            ondelete="RESTRICT",
            name="fk_refund_source_journal_tenant",
        ),
        Index("ix_refunds_tenant_payment", "tenant_id", "payment_id"),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    payment_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    package_purchase_id: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    grant_id: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    credit_account_id: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    source_charge_id: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    source_journal_id: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    amount_rial: Mapped[int] = mapped_column(BigInteger, nullable=False)
    refunded_quantity: Mapped[int | None] = mapped_column(BigInteger)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="posted", nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by_user_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("user_accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class PackagePurchase(Base):
    __tablename__ = "package_purchases"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="package_purchases_tenant_id_id_key"),
        UniqueConstraint(
            "tenant_id", "idempotency_key", name="package_purchases_tenant_id_idempotency_key_key"
        ),
        CheckConstraint("quantity > 0", name="ck_package_purchase_quantity"),
        CheckConstraint("amount_rial >= 0", name="ck_package_purchase_amount"),
        ForeignKeyConstraint(
            ["tenant_id", "pricing_version_id"],
            ["pricing_versions.tenant_id", "pricing_versions.id"],
            ondelete="RESTRICT",
            name="fk_package_purchase_version_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "component_id"],
            ["pricing_components.tenant_id", "pricing_components.id"],
            ondelete="RESTRICT",
            name="fk_package_purchase_component_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "payment_id"],
            ["payments.tenant_id", "payments.id"],
            ondelete="RESTRICT",
            name="fk_package_purchase_payment_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "student_id"],
            ["students.tenant_id", "students.id"],
            ondelete="RESTRICT",
            name="fk_package_purchase_student_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "enrollment_id"],
            ["class_enrollments.tenant_id", "class_enrollments.id"],
            ondelete="RESTRICT",
            name="fk_package_purchase_enrollment_tenant",
        ),
        Index("ix_package_purchases_tenant_student", "tenant_id", "student_id"),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    pricing_version_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    component_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    payment_id: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    student_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    enrollment_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    amount_rial: Mapped[int] = mapped_column(BigInteger, nullable=False)
    unit: Mapped[str] = mapped_column(String(16), nullable=False)
    expires_at: Mapped[date | None] = mapped_column(Date)
    snapshot_json: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False
    )
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by_user_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("user_accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class CustomerCreditAccount(Base):
    __tablename__ = "customer_credit_accounts"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="customer_credit_accounts_tenant_id_id_key"),
        UniqueConstraint(
            "tenant_id", "student_id", name="customer_credit_accounts_tenant_id_student_id_key"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "student_id"],
            ["students.tenant_id", "students.id"],
            ondelete="RESTRICT",
            name="fk_customer_credit_account_student_tenant",
        ),
        Index("ix_customer_credit_accounts_tenant_student", "tenant_id", "student_id"),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    student_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class EntitlementAccount(Base):
    __tablename__ = "entitlement_accounts"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="entitlement_accounts_tenant_id_id_key"),
        UniqueConstraint(
            "tenant_id",
            "enrollment_id",
            "entitlement_type",
            "unit",
            name="entitlement_accounts_tenant_id_enrollment_id_entitlement_ty_key",
        ),
        CheckConstraint(
            "entitlement_type IN ('sessions', 'minutes', 'stored_value')",
            name="ck_entitlement_account_type",
        ),
        CheckConstraint("unit <> ''", name="ck_entitlement_account_unit"),
        ForeignKeyConstraint(
            ["tenant_id", "enrollment_id"],
            ["class_enrollments.tenant_id", "class_enrollments.id"],
            ondelete="RESTRICT",
            name="fk_entitlement_account_enrollment_tenant",
        ),
        Index("ix_entitlement_accounts_tenant_enrollment", "tenant_id", "enrollment_id"),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    enrollment_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    entitlement_type: Mapped[str] = mapped_column(String(16), nullable=False)
    unit: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class EntitlementGrant(Base):
    __tablename__ = "entitlement_grants"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="entitlement_grants_tenant_id_id_key"),
        CheckConstraint("quantity > 0", name="ck_entitlement_grant_quantity"),
        ForeignKeyConstraint(
            ["tenant_id", "account_id"],
            ["entitlement_accounts.tenant_id", "entitlement_accounts.id"],
            ondelete="RESTRICT",
            name="fk_entitlement_grant_account_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "purchase_id"],
            ["package_purchases.tenant_id", "package_purchases.id"],
            ondelete="RESTRICT",
            name="fk_entitlement_grant_purchase_tenant",
        ),
        Index("ix_entitlement_grants_tenant_expiry", "tenant_id", "expires_at"),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    account_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    purchase_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    quantity: Mapped[int] = mapped_column(BigInteger, nullable=False)
    expires_at: Mapped[date | None] = mapped_column(Date)
    policy_snapshot: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class EntitlementMovement(Base):
    __tablename__ = "entitlement_movements"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="entitlement_movements_tenant_id_id_key"),
        UniqueConstraint(
            "tenant_id",
            "idempotency_key",
            name="entitlement_movements_tenant_id_idempotency_key_key",
        ),
        CheckConstraint(
            "movement_type IN ('grant', 'consume', 'restore', 'expire', 'adjust', 'reverse')",
            name="ck_entitlement_movement_type",
        ),
        CheckConstraint("quantity > 0", name="ck_entitlement_movement_quantity"),
        ForeignKeyConstraint(
            ["tenant_id", "account_id"],
            ["entitlement_accounts.tenant_id", "entitlement_accounts.id"],
            ondelete="RESTRICT",
            name="fk_entitlement_movement_account_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "grant_id"],
            ["entitlement_grants.tenant_id", "entitlement_grants.id"],
            ondelete="RESTRICT",
            name="fk_entitlement_movement_grant_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "operation_id"],
            ["entitlement_operations.tenant_id", "entitlement_operations.id"],
            ondelete="RESTRICT",
            name="fk_entitlement_movement_operation_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "reversal_of_movement_id"],
            ["entitlement_movements.tenant_id", "entitlement_movements.id"],
            ondelete="RESTRICT",
            name="fk_entitlement_movement_reversal_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "occurrence_id"],
            ["scheduled_occurrences.tenant_id", "scheduled_occurrences.id"],
            ondelete="RESTRICT",
            name="fk_entitlement_movement_occurrence_tenant",
        ),
        Index("ix_entitlement_movements_tenant_account", "tenant_id", "account_id", "effective_at"),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    account_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    grant_id: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    operation_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), default=uuid4, nullable=False
    )
    reversal_of_movement_id: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    occurrence_id: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    movement_type: Mapped[str] = mapped_column(String(16), nullable=False)
    quantity: Mapped[int] = mapped_column(BigInteger, nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    effective_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    created_by_user_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("user_accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class EntitlementOperation(Base):
    __tablename__ = "entitlement_operations"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="entitlement_operations_tenant_id_id_key"),
        UniqueConstraint(
            "tenant_id",
            "idempotency_key",
            name="entitlement_operations_tenant_id_idempotency_key_key",
        ),
        CheckConstraint("quantity > 0", name="ck_entitlement_operation_quantity"),
        ForeignKeyConstraint(
            ["tenant_id", "account_id"],
            ["entitlement_accounts.tenant_id", "entitlement_accounts.id"],
            ondelete="RESTRICT",
            name="fk_entitlement_operation_account_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "occurrence_id"],
            ["scheduled_occurrences.tenant_id", "scheduled_occurrences.id"],
            ondelete="RESTRICT",
            name="fk_entitlement_operation_occurrence_tenant",
        ),
        Index("ix_entitlement_operations_tenant_account", "tenant_id", "account_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    account_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    movement_type: Mapped[str] = mapped_column(String(16), nullable=False)
    quantity: Mapped[int] = mapped_column(BigInteger, nullable=False)
    occurrence_id: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by_user_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("user_accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class ExternalRefundSettlement(Base):
    __tablename__ = "external_refund_settlements"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "refund_id", name="external_refund_settlements_tenant_id_refund_id_key"
        ),
        UniqueConstraint(
            "tenant_id", "idempotency_key", name="uq_external_refund_settlement_idempotency"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "refund_id"],
            ["refunds.tenant_id", "refunds.id"],
            ondelete="RESTRICT",
            name="fk_external_refund_settlement_refund_tenant",
        ),
        Index("ix_external_refund_settlements_tenant_reported", "tenant_id", "reported_at"),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    refund_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    external_reference: Mapped[str] = mapped_column(String(200), nullable=False)
    note: Mapped[str | None] = mapped_column(String(500))
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    reported_by_user_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("user_accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    reported_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

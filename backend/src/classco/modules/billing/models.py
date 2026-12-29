from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from classco.infrastructure.persistence.base import Base
from classco.modules.identity.models import utc_now


class ChargeCalculationSnapshot(Base):
    __tablename__ = "charge_calculation_snapshots"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_charge_snapshot_tenant_id"),
        CheckConstraint("amount_rial >= 0", name="ck_charge_snapshot_amount"),
        Index("ix_charge_snapshots_tenant_created", "tenant_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    amount_rial: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    snapshot_json: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False
    )
    created_by_user_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("user_accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class ChargeSuggestion(Base):
    __tablename__ = "charge_suggestions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_charge_suggestion_tenant_id"),
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_charge_suggestion_idempotency"),
        UniqueConstraint(
            "tenant_id", "idempotency_key", "request_hash",
            name="uq_charge_suggestion_idempotency_hash",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "pricing_version_id"],
            ["pricing_versions.tenant_id", "pricing_versions.id"],
            ondelete="RESTRICT",
            name="fk_charge_suggestion_pricing_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "snapshot_id"],
            ["charge_calculation_snapshots.tenant_id", "charge_calculation_snapshots.id"],
            ondelete="RESTRICT",
            name="fk_charge_suggestion_snapshot_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "student_id"],
            ["students.tenant_id", "students.id"],
            ondelete="RESTRICT",
            name="fk_charge_suggestion_student_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "class_id"],
            ["classes.tenant_id", "classes.id"],
            ondelete="RESTRICT",
            name="fk_charge_suggestion_class_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "enrollment_id"],
            ["class_enrollments.tenant_id", "class_enrollments.id"],
            ondelete="RESTRICT",
            name="fk_charge_suggestion_enrollment_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "occurrence_id"],
            ["scheduled_occurrences.tenant_id", "scheduled_occurrences.id"],
            ondelete="RESTRICT",
            name="fk_charge_suggestion_occurrence_tenant",
        ),
        CheckConstraint(
            "status IN ('suggested', 'approved', 'deferred', 'invalidated')",
            name="ck_charge_suggestion_status",
        ),
        CheckConstraint("amount_rial >= 0", name="ck_charge_suggestion_amount"),
        Index("ix_charge_suggestions_tenant_status", "tenant_id", "status"),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    pricing_version_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    snapshot_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    student_id: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    class_id: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    enrollment_id: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    occurrence_id: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    amount_rial: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="suggested", nullable=False)
    requires_approval: Mapped[bool] = mapped_column(nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    invalidated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    invalidation_reason: Mapped[str | None] = mapped_column(String(500))
    created_by_user_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("user_accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class Charge(Base):
    __tablename__ = "charges"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_charge_tenant_id"),
        UniqueConstraint("tenant_id", "suggestion_id", name="uq_charge_suggestion"),
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_charge_idempotency"),
        ForeignKeyConstraint(
            ["tenant_id", "suggestion_id"],
            ["charge_suggestions.tenant_id", "charge_suggestions.id"],
            ondelete="RESTRICT",
            name="fk_charge_suggestion_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "snapshot_id"],
            ["charge_calculation_snapshots.tenant_id", "charge_calculation_snapshots.id"],
            ondelete="RESTRICT",
            name="fk_charge_snapshot_tenant",
        ),
        CheckConstraint("status IN ('approved', 'voided', 'reversed')", name="ck_charge_status"),
        CheckConstraint("amount_rial >= 0", name="ck_charge_amount"),
        Index("ix_charges_tenant_status", "tenant_id", "status"),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    suggestion_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    snapshot_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    amount_rial: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="approved", nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    approved_by_user_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("user_accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    approval_reason: Mapped[str | None] = mapped_column(String(500))
    approved_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_audit_event_tenant_id"),
        Index("ix_audit_events_tenant_created", "tenant_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    actor_user_id: Mapped[UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("user_accounts.id", ondelete="RESTRICT")
    )
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(500))
    before_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSON().with_variant(JSONB, "postgresql")
    )
    after_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSON().with_variant(JSONB, "postgresql")
    )
    request_id: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

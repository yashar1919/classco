from datetime import date, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    Boolean,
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
from sqlalchemy.dialects.postgresql import JSONB, ExcludeConstraint
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from classco.infrastructure.persistence.base import Base
from classco.modules.identity.models import utc_now


class PricingPlan(Base):
    __tablename__ = "pricing_plans"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_pricing_plan_tenant_id"),
        Index("ix_pricing_plans_tenant_status", "tenant_id", "status"),
        CheckConstraint("status IN ('active', 'archived')", name="ck_pricing_plan_status"),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)
    created_by_user_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("user_accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class PricingVersion(Base):
    __tablename__ = "pricing_versions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_pricing_version_tenant_id"),
        UniqueConstraint(
            "tenant_id", "plan_id", "version_number", name="uq_pricing_version_number"
        ),
        CheckConstraint(
            "effective_until IS NULL OR effective_until > effective_from",
            name="ck_pricing_version_dates",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "plan_id"],
            ["pricing_plans.tenant_id", "pricing_plans.id"],
            ondelete="RESTRICT",
            name="fk_pricing_version_plan_tenant",
        ),
        Index("ix_pricing_versions_tenant_plan_dates", "tenant_id", "plan_id", "effective_from"),
        ExcludeConstraint(
            ("tenant_id", "="),
            ("plan_id", "="),
            (
                text(
                    "daterange(effective_from, COALESCE(effective_until, "
                    "'infinity'::date), '[)')"
                ),
                "&&",
            ),
            name="ex_pricing_version_effective_period",
        ),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    plan_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_until: Mapped[date | None] = mapped_column(Date)
    currency: Mapped[str] = mapped_column(String(3), default="IRR", nullable=False)
    calculator_version: Mapped[str] = mapped_column(
        String(32), default="pricing-v1", nullable=False
    )
    created_by_user_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("user_accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class PricingComponent(Base):
    __tablename__ = "pricing_components"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_pricing_component_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "pricing_version_id"],
            ["pricing_versions.tenant_id", "pricing_versions.id"],
            ondelete="RESTRICT",
            name="fk_pricing_component_version_tenant",
        ),
        CheckConstraint(
            "model IN ('hourly', 'per_session', 'monthly_fixed', 'package_sessions', "
            "'package_duration', 'stored_value', 'custom', 'manual', 'hybrid')",
            name="ck_pricing_component_model",
        ),
        CheckConstraint("amount_rial >= 0", name="ck_pricing_component_amount"),
        Index("ix_pricing_components_tenant_version", "tenant_id", "pricing_version_id"),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    pricing_version_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    model: Mapped[str] = mapped_column(String(32), nullable=False)
    amount_rial: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rate_per_minute_rial: Mapped[int | None] = mapped_column(Integer)
    included_minutes: Mapped[int | None] = mapped_column(Integer)
    included_sessions: Mapped[int | None] = mapped_column(Integer)
    adds_charge: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    consumes_entitlement: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    informational_only: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), default=dict, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class PricingDiscount(Base):
    __tablename__ = "pricing_discounts"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_pricing_discount_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "pricing_version_id"],
            ["pricing_versions.tenant_id", "pricing_versions.id"],
            ondelete="RESTRICT",
            name="fk_pricing_discount_version_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "target_plan_id"],
            ["pricing_plans.tenant_id", "pricing_plans.id"],
            ondelete="RESTRICT",
            name="fk_pricing_discount_target_plan_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "target_occurrence_id"],
            ["scheduled_occurrences.tenant_id", "scheduled_occurrences.id"],
            ondelete="RESTRICT",
            name="fk_pricing_discount_target_occurrence_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "target_component_id"],
            ["pricing_components.tenant_id", "pricing_components.id"],
            ondelete="RESTRICT",
            name="fk_pricing_discount_target_component_tenant",
        ),
        CheckConstraint(
            "discount_type IN ('fixed', 'percentage')", name="ck_pricing_discount_type"
        ),
        CheckConstraint("value >= 0", name="ck_pricing_discount_value"),
        CheckConstraint(
            "stacking IN ('stack', 'best_of', 'exclusive', 'sequential')",
            name="ck_pricing_discount_stacking",
        ),
        CheckConstraint(
            "scope IN ('plan', 'period', 'session', 'component')",
            name="ck_pricing_discount_scope",
        ),
        CheckConstraint(
            "valid_until IS NULL OR valid_from IS NULL OR valid_until > valid_from",
            name="ck_pricing_discount_validity",
        ),
        Index("ix_pricing_discounts_tenant_version", "tenant_id", "pricing_version_id"),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    pricing_version_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    discount_type: Mapped[str] = mapped_column(String(16), nullable=False)
    value: Mapped[int] = mapped_column(Integer, nullable=False)
    stacking: Mapped[str] = mapped_column(String(16), default="sequential", nullable=False)
    scope: Mapped[str] = mapped_column(String(16), default="plan", nullable=False)
    target_plan_id: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    target_period_start: Mapped[date | None] = mapped_column(Date)
    target_period_end: Mapped[date | None] = mapped_column(Date)
    target_occurrence_id: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    target_component_id: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    valid_from: Mapped[date | None] = mapped_column(Date)
    valid_until: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

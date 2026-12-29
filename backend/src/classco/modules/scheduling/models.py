from datetime import date, datetime, time
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    SmallInteger,
    String,
    Time,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from classco.infrastructure.persistence.base import Base
from classco.modules.identity.models import utc_now


class RecurringSchedule(Base):
    __tablename__ = "recurring_schedules"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'inactive')", name="ck_schedule_status"),
        UniqueConstraint("tenant_id", "id", name="uq_schedule_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "class_id"],
            ["classes.tenant_id", "classes.id"],
            ondelete="RESTRICT",
            name="fk_schedule_class_tenant",
        ),
        Index("ix_schedules_tenant_class_status", "tenant_id", "class_id", "status"),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    class_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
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


class ScheduleVersion(Base):
    __tablename__ = "schedule_versions"
    __table_args__ = (
        CheckConstraint(
            "effective_until IS NULL OR effective_until > effective_from",
            name="ck_schedule_version_dates",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_schedule_version_tenant_id"),
        UniqueConstraint(
            "tenant_id", "schedule_id", "version_number", name="uq_schedule_version_number"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "schedule_id"],
            ["recurring_schedules.tenant_id", "recurring_schedules.id"],
            ondelete="RESTRICT",
            name="fk_schedule_version_schedule_tenant",
        ),
        Index(
            "ix_schedule_versions_tenant_schedule_dates",
            "tenant_id",
            "schedule_id",
            "effective_from",
        ),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    schedule_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_until: Mapped[date | None] = mapped_column(Date)
    created_by_user_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("user_accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class ScheduleSlot(Base):
    __tablename__ = "schedule_slots"
    __table_args__ = (
        CheckConstraint("weekday BETWEEN 1 AND 7", name="ck_schedule_slot_weekday"),
        CheckConstraint(
            "duration_minutes > 0 AND duration_minutes < 1440",
            name="ck_schedule_slot_duration",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_schedule_slot_tenant_id"),
        UniqueConstraint(
            "tenant_id",
            "schedule_version_id",
            "weekday",
            "local_start_time",
            name="uq_schedule_slot_identity",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "schedule_version_id"],
            ["schedule_versions.tenant_id", "schedule_versions.id"],
            ondelete="RESTRICT",
            name="fk_schedule_slot_version_tenant",
        ),
        Index(
            "ix_schedule_slots_tenant_version_weekday",
            "tenant_id",
            "schedule_version_id",
            "weekday",
        ),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    schedule_version_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    weekday: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    local_start_time: Mapped[time] = mapped_column(Time, nullable=False)
    duration_minutes: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class ScheduledOccurrence(Base):
    __tablename__ = "scheduled_occurrences"
    __table_args__ = (
        CheckConstraint(
            "source_type IN ('recurring', 'one_off', 'replacement')",
            name="ck_occurrence_source_type",
        ),
        CheckConstraint(
            "status IN ('scheduled', 'rescheduled', 'cancelled')",
            name="ck_occurrence_status",
        ),
        CheckConstraint("planned_end_at > planned_start_at", name="ck_occurrence_times"),
        CheckConstraint(
            "(source_type = 'recurring' AND schedule_version_id IS NOT NULL "
            "AND schedule_slot_id IS NOT NULL AND local_occurrence_date IS NOT NULL "
            "AND recurrence_sequence IS NOT NULL AND recurrence_sequence > 0 "
            "AND source_occurrence_id IS NULL) OR "
            "(source_type = 'one_off' AND schedule_version_id IS NULL "
            "AND schedule_slot_id IS NULL AND local_occurrence_date IS NOT NULL "
            "AND recurrence_sequence IS NULL AND source_occurrence_id IS NULL) OR "
            "(source_type = 'replacement' AND schedule_version_id IS NULL "
            "AND schedule_slot_id IS NULL AND local_occurrence_date IS NOT NULL "
            "AND recurrence_sequence IS NULL AND source_occurrence_id IS NOT NULL)",
            name="ck_occurrence_source_fields",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_occurrence_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "class_id"],
            ["classes.tenant_id", "classes.id"],
            ondelete="RESTRICT",
            name="fk_occurrence_class_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "schedule_version_id"],
            ["schedule_versions.tenant_id", "schedule_versions.id"],
            ondelete="RESTRICT",
            name="fk_occurrence_version_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "schedule_slot_id"],
            ["schedule_slots.tenant_id", "schedule_slots.id"],
            ondelete="RESTRICT",
            name="fk_occurrence_slot_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "source_occurrence_id"],
            ["scheduled_occurrences.tenant_id", "scheduled_occurrences.id"],
            ondelete="RESTRICT",
            name="fk_occurrence_source_tenant",
        ),
        Index(
            "uq_recurring_occurrence_identity",
            "tenant_id",
            "schedule_version_id",
            "schedule_slot_id",
            "local_occurrence_date",
            "recurrence_sequence",
            unique=True,
            postgresql_where=(
                "schedule_version_id IS NOT NULL AND schedule_slot_id IS NOT NULL "
                "AND local_occurrence_date IS NOT NULL"
            ),
        ),
        Index(
            "ix_occurrences_tenant_start_status",
            "tenant_id",
            "planned_start_at",
            "status",
        ),
        Index("ix_occurrences_tenant_class_start", "tenant_id", "class_id", "planned_start_at"),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    class_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    schedule_version_id: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    schedule_slot_id: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    source_occurrence_id: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    source_type: Mapped[str] = mapped_column(String(16), nullable=False)
    local_occurrence_date: Mapped[date | None] = mapped_column(Date)
    recurrence_sequence: Mapped[int | None] = mapped_column(Integer)
    configured_local_start_time: Mapped[time | None] = mapped_column(Time)
    resolved_local_start_time: Mapped[time | None] = mapped_column(Time)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    timezone_resolution: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), default=dict, nullable=False
    )
    planned_start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    planned_end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    original_planned_start_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    original_planned_end_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    status: Mapped[str] = mapped_column(String(16), default="scheduled", nullable=False)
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


class ScheduleException(Base):
    __tablename__ = "schedule_exceptions"
    __table_args__ = (
        CheckConstraint(
            "exception_type IN ("
            "'skip', 'reschedule', 'cancel', 'shorten', 'extend', 'replace', "
            "'custom', 'conflict_override')",
            name="ck_schedule_exception_type",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_schedule_exception_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "occurrence_id"],
            ["scheduled_occurrences.tenant_id", "scheduled_occurrences.id"],
            ondelete="RESTRICT",
            name="fk_exception_occurrence_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "replacement_occurrence_id"],
            ["scheduled_occurrences.tenant_id", "scheduled_occurrences.id"],
            ondelete="RESTRICT",
            name="fk_exception_replacement_tenant",
        ),
        Index(
            "ix_schedule_exceptions_tenant_occurrence", "tenant_id", "occurrence_id", "created_at"
        ),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    occurrence_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    replacement_occurrence_id: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    exception_type: Mapped[str] = mapped_column(String(24), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(500))
    exception_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSON().with_variant(JSONB, "postgresql"), default=dict, nullable=False
    )
    original_planned_start_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    original_planned_end_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    actor_user_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("user_accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

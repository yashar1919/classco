"""Add scheduling versions, slots, occurrences, and exceptions.

Revision ID: 20261229_03
Revises: 20261229_02
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261229_03"
down_revision: str | None = "20261229_02"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    uuid_type = postgresql.UUID(as_uuid=True)
    timestamp_type = sa.DateTime(timezone=True)
    json_type = postgresql.JSONB()

    op.create_table(
        "recurring_schedules",
        sa.Column("id", uuid_type, primary_key=True, nullable=False),
        sa.Column("tenant_id", uuid_type, nullable=False),
        sa.Column("class_id", uuid_type, nullable=False),
        sa.Column("status", sa.String(length=16), server_default="active", nullable=False),
        sa.Column("created_by_user_id", uuid_type, nullable=False),
        sa.Column("created_at", timestamp_type, server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", timestamp_type, server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "class_id"],
            ["classes.tenant_id", "classes.id"],
            ondelete="RESTRICT",
            name="fk_schedule_class_tenant",
        ),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["user_accounts.id"], ondelete="RESTRICT"),
        sa.CheckConstraint("status IN ('active', 'inactive')", name="ck_schedule_status"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_schedule_tenant_id"),
    )
    op.create_index(
        "ix_schedules_tenant_class_status",
        "recurring_schedules",
        ["tenant_id", "class_id", "status"],
    )

    op.create_table(
        "schedule_versions",
        sa.Column("id", uuid_type, primary_key=True, nullable=False),
        sa.Column("tenant_id", uuid_type, nullable=False),
        sa.Column("schedule_id", uuid_type, nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_until", sa.Date(), nullable=True),
        sa.Column("created_by_user_id", uuid_type, nullable=False),
        sa.Column("created_at", timestamp_type, server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "schedule_id"],
            ["recurring_schedules.tenant_id", "recurring_schedules.id"],
            ondelete="RESTRICT",
            name="fk_schedule_version_schedule_tenant",
        ),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["user_accounts.id"], ondelete="RESTRICT"),
        sa.CheckConstraint(
            "effective_until IS NULL OR effective_until > effective_from",
            name="ck_schedule_version_dates",
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_schedule_version_tenant_id"),
        sa.UniqueConstraint(
            "tenant_id", "schedule_id", "version_number", name="uq_schedule_version_number"
        ),
    )
    op.create_index(
        "ix_schedule_versions_tenant_schedule_dates",
        "schedule_versions",
        ["tenant_id", "schedule_id", "effective_from"],
    )

    op.create_table(
        "schedule_slots",
        sa.Column("id", uuid_type, primary_key=True, nullable=False),
        sa.Column("tenant_id", uuid_type, nullable=False),
        sa.Column("schedule_version_id", uuid_type, nullable=False),
        sa.Column("weekday", sa.SmallInteger(), nullable=False),
        sa.Column("local_start_time", sa.Time(), nullable=False),
        sa.Column("duration_minutes", sa.SmallInteger(), nullable=False),
        sa.Column("timezone", sa.String(length=64), nullable=False),
        sa.Column("created_at", timestamp_type, server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "schedule_version_id"],
            ["schedule_versions.tenant_id", "schedule_versions.id"],
            ondelete="RESTRICT",
            name="fk_schedule_slot_version_tenant",
        ),
        sa.CheckConstraint("weekday BETWEEN 1 AND 7", name="ck_schedule_slot_weekday"),
        sa.CheckConstraint(
            "duration_minutes > 0 AND duration_minutes < 1440",
            name="ck_schedule_slot_duration",
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_schedule_slot_tenant_id"),
        sa.UniqueConstraint(
            "tenant_id",
            "schedule_version_id",
            "weekday",
            "local_start_time",
            name="uq_schedule_slot_identity",
        ),
    )
    op.create_index(
        "ix_schedule_slots_tenant_version_weekday",
        "schedule_slots",
        ["tenant_id", "schedule_version_id", "weekday"],
    )

    op.create_table(
        "scheduled_occurrences",
        sa.Column("id", uuid_type, primary_key=True, nullable=False),
        sa.Column("tenant_id", uuid_type, nullable=False),
        sa.Column("class_id", uuid_type, nullable=False),
        sa.Column("schedule_version_id", uuid_type, nullable=True),
        sa.Column("schedule_slot_id", uuid_type, nullable=True),
        sa.Column("source_occurrence_id", uuid_type, nullable=True),
        sa.Column("source_type", sa.String(length=16), nullable=False),
        sa.Column("local_occurrence_date", sa.Date(), nullable=True),
        sa.Column("recurrence_sequence", sa.Integer(), nullable=True),
        sa.Column("configured_local_start_time", sa.Time(), nullable=True),
        sa.Column("resolved_local_start_time", sa.Time(), nullable=True),
        sa.Column("timezone", sa.String(length=64), nullable=False),
        sa.Column("timezone_resolution", json_type, nullable=False),
        sa.Column("planned_start_at", timestamp_type, nullable=False),
        sa.Column("planned_end_at", timestamp_type, nullable=False),
        sa.Column("original_planned_start_at", timestamp_type, nullable=False),
        sa.Column("original_planned_end_at", timestamp_type, nullable=False),
        sa.Column("status", sa.String(length=16), server_default="scheduled", nullable=False),
        sa.Column("created_by_user_id", uuid_type, nullable=False),
        sa.Column("created_at", timestamp_type, server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", timestamp_type, server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "class_id"],
            ["classes.tenant_id", "classes.id"],
            ondelete="RESTRICT",
            name="fk_occurrence_class_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "schedule_version_id"],
            ["schedule_versions.tenant_id", "schedule_versions.id"],
            ondelete="RESTRICT",
            name="fk_occurrence_version_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "schedule_slot_id"],
            ["schedule_slots.tenant_id", "schedule_slots.id"],
            ondelete="RESTRICT",
            name="fk_occurrence_slot_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "source_occurrence_id"],
            ["scheduled_occurrences.tenant_id", "scheduled_occurrences.id"],
            ondelete="RESTRICT",
            name="fk_occurrence_source_tenant",
        ),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["user_accounts.id"], ondelete="RESTRICT"),
        sa.CheckConstraint(
            "source_type IN ('recurring', 'one_off', 'replacement')",
            name="ck_occurrence_source_type",
        ),
        sa.CheckConstraint(
            "status IN ('scheduled', 'rescheduled', 'cancelled')",
            name="ck_occurrence_status",
        ),
        sa.CheckConstraint("planned_end_at > planned_start_at", name="ck_occurrence_times"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_occurrence_tenant_id"),
    )
    op.create_index(
        "uq_recurring_occurrence_identity",
        "scheduled_occurrences",
        [
            "tenant_id",
            "schedule_version_id",
            "schedule_slot_id",
            "local_occurrence_date",
            "recurrence_sequence",
        ],
        unique=True,
        postgresql_where=sa.text(
            "schedule_version_id IS NOT NULL AND schedule_slot_id IS NOT NULL "
            "AND local_occurrence_date IS NOT NULL"
        ),
    )
    op.create_index(
        "ix_occurrences_tenant_start_status",
        "scheduled_occurrences",
        ["tenant_id", "planned_start_at", "status"],
    )
    op.create_index(
        "ix_occurrences_tenant_class_start",
        "scheduled_occurrences",
        ["tenant_id", "class_id", "planned_start_at"],
    )

    op.create_table(
        "schedule_exceptions",
        sa.Column("id", uuid_type, primary_key=True, nullable=False),
        sa.Column("tenant_id", uuid_type, nullable=False),
        sa.Column("occurrence_id", uuid_type, nullable=False),
        sa.Column("replacement_occurrence_id", uuid_type, nullable=True),
        sa.Column("exception_type", sa.String(length=24), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=True),
        sa.Column("metadata", json_type, nullable=False),
        sa.Column("original_planned_start_at", timestamp_type, nullable=False),
        sa.Column("original_planned_end_at", timestamp_type, nullable=False),
        sa.Column("actor_user_id", uuid_type, nullable=False),
        sa.Column("created_at", timestamp_type, server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "occurrence_id"],
            ["scheduled_occurrences.tenant_id", "scheduled_occurrences.id"],
            ondelete="RESTRICT",
            name="fk_exception_occurrence_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "replacement_occurrence_id"],
            ["scheduled_occurrences.tenant_id", "scheduled_occurrences.id"],
            ondelete="RESTRICT",
            name="fk_exception_replacement_tenant",
        ),
        sa.ForeignKeyConstraint(["actor_user_id"], ["user_accounts.id"], ondelete="RESTRICT"),
        sa.CheckConstraint(
            "exception_type IN ("
            "'skip', 'reschedule', 'cancel', 'shorten', 'extend', 'replace', "
            "'custom', 'conflict_override')",
            name="ck_schedule_exception_type",
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_schedule_exception_tenant_id"),
    )
    op.create_index(
        "ix_schedule_exceptions_tenant_occurrence",
        "schedule_exceptions",
        ["tenant_id", "occurrence_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_schedule_exceptions_tenant_occurrence", table_name="schedule_exceptions")
    op.drop_table("schedule_exceptions")
    op.drop_index("ix_occurrences_tenant_class_start", table_name="scheduled_occurrences")
    op.drop_index("ix_occurrences_tenant_start_status", table_name="scheduled_occurrences")
    op.drop_index("uq_recurring_occurrence_identity", table_name="scheduled_occurrences")
    op.drop_table("scheduled_occurrences")
    op.drop_index("ix_schedule_slots_tenant_version_weekday", table_name="schedule_slots")
    op.drop_table("schedule_slots")
    op.drop_index("ix_schedule_versions_tenant_schedule_dates", table_name="schedule_versions")
    op.drop_table("schedule_versions")
    op.drop_index("ix_schedules_tenant_class_status", table_name="recurring_schedules")
    op.drop_table("recurring_schedules")

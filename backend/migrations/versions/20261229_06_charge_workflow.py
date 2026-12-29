"""Add charge suggestions, immutable snapshots, approvals, and audit events.

Revision ID: 20261229_06
Revises: 20261229_05
Create Date: 2026-12-29
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261229_06"
down_revision: str | None = "20261229_05"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    uuid = postgresql.UUID(as_uuid=True)
    json_type = postgresql.JSONB
    op.create_table(
        "charge_calculation_snapshots",
        sa.Column("id", uuid, primary_key=True),
        sa.Column("tenant_id", uuid, nullable=False),
        sa.Column("amount_rial", sa.Integer, nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("snapshot_json", json_type, nullable=False),
        sa.Column("created_by_user_id", uuid, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["user_accounts.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_charge_snapshot_tenant_id"),
        sa.CheckConstraint("amount_rial >= 0", name="ck_charge_snapshot_amount"),
    )
    op.create_index("ix_charge_snapshots_tenant_created", "charge_calculation_snapshots", ["tenant_id", "created_at"])
    op.create_table(
        "charge_suggestions",
        sa.Column("id", uuid, primary_key=True),
        sa.Column("tenant_id", uuid, nullable=False),
        sa.Column("pricing_version_id", uuid, nullable=False),
        sa.Column("snapshot_id", uuid, nullable=False),
        sa.Column("student_id", uuid),
        sa.Column("class_id", uuid),
        sa.Column("enrollment_id", uuid),
        sa.Column("occurrence_id", uuid),
        sa.Column("amount_rial", sa.Integer, nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="suggested"),
        sa.Column("requires_approval", sa.Boolean, nullable=False),
        sa.Column("idempotency_key", sa.String(200), nullable=False),
        sa.Column("created_by_user_id", uuid, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id", "pricing_version_id"], ["pricing_versions.tenant_id", "pricing_versions.id"], ondelete="RESTRICT", name="fk_charge_suggestion_pricing_tenant"),
        sa.ForeignKeyConstraint(["tenant_id", "snapshot_id"], ["charge_calculation_snapshots.tenant_id", "charge_calculation_snapshots.id"], ondelete="RESTRICT", name="fk_charge_suggestion_snapshot_tenant"),
        sa.ForeignKeyConstraint(["tenant_id", "student_id"], ["students.tenant_id", "students.id"], ondelete="RESTRICT", name="fk_charge_suggestion_student_tenant"),
        sa.ForeignKeyConstraint(["tenant_id", "class_id"], ["classes.tenant_id", "classes.id"], ondelete="RESTRICT", name="fk_charge_suggestion_class_tenant"),
        sa.ForeignKeyConstraint(["tenant_id", "enrollment_id"], ["class_enrollments.tenant_id", "class_enrollments.id"], ondelete="RESTRICT", name="fk_charge_suggestion_enrollment_tenant"),
        sa.ForeignKeyConstraint(["tenant_id", "occurrence_id"], ["scheduled_occurrences.tenant_id", "scheduled_occurrences.id"], ondelete="RESTRICT", name="fk_charge_suggestion_occurrence_tenant"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["user_accounts.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_charge_suggestion_tenant_id"),
        sa.UniqueConstraint("tenant_id", "idempotency_key", name="uq_charge_suggestion_idempotency"),
        sa.CheckConstraint("status IN ('suggested', 'approved', 'deferred')", name="ck_charge_suggestion_status"),
        sa.CheckConstraint("amount_rial >= 0", name="ck_charge_suggestion_amount"),
    )
    op.create_index("ix_charge_suggestions_tenant_status", "charge_suggestions", ["tenant_id", "status"])
    op.create_table(
        "charges",
        sa.Column("id", uuid, primary_key=True),
        sa.Column("tenant_id", uuid, nullable=False),
        sa.Column("suggestion_id", uuid, nullable=False),
        sa.Column("snapshot_id", uuid, nullable=False),
        sa.Column("amount_rial", sa.Integer, nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="approved"),
        sa.Column("idempotency_key", sa.String(200), nullable=False),
        sa.Column("approved_by_user_id", uuid, nullable=False),
        sa.Column("approval_reason", sa.String(500)),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id", "suggestion_id"], ["charge_suggestions.tenant_id", "charge_suggestions.id"], ondelete="RESTRICT", name="fk_charge_suggestion_tenant"),
        sa.ForeignKeyConstraint(["tenant_id", "snapshot_id"], ["charge_calculation_snapshots.tenant_id", "charge_calculation_snapshots.id"], ondelete="RESTRICT", name="fk_charge_snapshot_tenant"),
        sa.ForeignKeyConstraint(["approved_by_user_id"], ["user_accounts.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_charge_tenant_id"),
        sa.UniqueConstraint("tenant_id", "suggestion_id", name="uq_charge_suggestion"),
        sa.UniqueConstraint("tenant_id", "idempotency_key", name="uq_charge_idempotency"),
        sa.CheckConstraint("status IN ('approved', 'voided', 'reversed')", name="ck_charge_status"),
        sa.CheckConstraint("amount_rial >= 0", name="ck_charge_amount"),
    )
    op.create_index("ix_charges_tenant_status", "charges", ["tenant_id", "status"])
    op.create_table(
        "audit_events",
        sa.Column("id", uuid, primary_key=True),
        sa.Column("tenant_id", uuid, nullable=False),
        sa.Column("actor_user_id", uuid),
        sa.Column("action", sa.String(80), nullable=False),
        sa.Column("entity_type", sa.String(80), nullable=False),
        sa.Column("entity_id", uuid, nullable=False),
        sa.Column("reason", sa.String(500)),
        sa.Column("before_json", json_type),
        sa.Column("after_json", json_type),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["actor_user_id"], ["user_accounts.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_audit_event_tenant_id"),
    )
    op.create_index("ix_audit_events_tenant_created", "audit_events", ["tenant_id", "created_at"])
    op.execute(
        """
        CREATE FUNCTION classco_reject_charge_history_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'charge history is immutable'; END; $$;
        """
    )
    for table in ("charge_calculation_snapshots", "charges", "audit_events"):
        op.execute(f"CREATE TRIGGER trg_{table}_immutable BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION classco_reject_charge_history_mutation()")


def downgrade() -> None:
    for table in ("audit_events", "charges", "charge_calculation_snapshots"):
        op.execute(f"DROP TRIGGER trg_{table}_immutable ON {table}")
    op.execute("DROP FUNCTION classco_reject_charge_history_mutation()")
    op.drop_index("ix_audit_events_tenant_created", table_name="audit_events")
    op.drop_table("audit_events")
    op.drop_index("ix_charges_tenant_status", table_name="charges")
    op.drop_table("charges")
    op.drop_index("ix_charge_suggestions_tenant_status", table_name="charge_suggestions")
    op.drop_table("charge_suggestions")
    op.drop_index("ix_charge_snapshots_tenant_created", table_name="charge_calculation_snapshots")
    op.drop_table("charge_calculation_snapshots")

"""Add versioned pricing configuration.

Revision ID: 20261229_05
Revises: 20261229_04
Create Date: 2026-12-29
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261229_05"
down_revision: str | None = "20261229_04"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    uuid = postgresql.UUID(as_uuid=True)
    op.create_table(
        "pricing_plans",
        sa.Column("id", uuid, primary_key=True),
        sa.Column("tenant_id", uuid, nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("created_by_user_id", uuid, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["user_accounts.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_pricing_plan_tenant_id"),
        sa.CheckConstraint("status IN ('active', 'archived')", name="ck_pricing_plan_status"),
    )
    op.create_index("ix_pricing_plans_tenant_status", "pricing_plans", ["tenant_id", "status"])
    op.create_table(
        "pricing_versions",
        sa.Column("id", uuid, primary_key=True),
        sa.Column("tenant_id", uuid, nullable=False),
        sa.Column("plan_id", uuid, nullable=False),
        sa.Column("version_number", sa.Integer, nullable=False),
        sa.Column("effective_from", sa.Date, nullable=False),
        sa.Column("effective_until", sa.Date),
        sa.Column("currency", sa.String(3), nullable=False, server_default="IRR"),
        sa.Column("calculator_version", sa.String(32), nullable=False, server_default="pricing-v1"),
        sa.Column("created_by_user_id", uuid, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id", "plan_id"], ["pricing_plans.tenant_id", "pricing_plans.id"], ondelete="RESTRICT", name="fk_pricing_version_plan_tenant"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["user_accounts.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_pricing_version_tenant_id"),
        sa.UniqueConstraint("tenant_id", "plan_id", "version_number", name="uq_pricing_version_number"),
        sa.CheckConstraint("effective_until IS NULL OR effective_until > effective_from", name="ck_pricing_version_dates"),
    )
    op.create_index("ix_pricing_versions_tenant_plan_dates", "pricing_versions", ["tenant_id", "plan_id", "effective_from"])
    op.create_table(
        "pricing_components",
        sa.Column("id", uuid, primary_key=True),
        sa.Column("tenant_id", uuid, nullable=False),
        sa.Column("pricing_version_id", uuid, nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("model", sa.String(32), nullable=False),
        sa.Column("amount_rial", sa.Integer, nullable=False, server_default="0"),
        sa.Column("rate_per_minute_rial", sa.Integer),
        sa.Column("included_minutes", sa.Integer),
        sa.Column("included_sessions", sa.Integer),
        sa.Column("adds_charge", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("consumes_entitlement", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("informational_only", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("metadata_json", postgresql.JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id", "pricing_version_id"], ["pricing_versions.tenant_id", "pricing_versions.id"], ondelete="RESTRICT", name="fk_pricing_component_version_tenant"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_pricing_component_tenant_id"),
        sa.CheckConstraint("model IN ('hourly', 'per_session', 'monthly', 'package_sessions', 'package_minutes', 'stored_value', 'manual', 'hybrid')", name="ck_pricing_component_model"),
        sa.CheckConstraint("amount_rial >= 0", name="ck_pricing_component_amount"),
    )
    op.create_index("ix_pricing_components_tenant_version", "pricing_components", ["tenant_id", "pricing_version_id"])
    op.create_table(
        "pricing_discounts",
        sa.Column("id", uuid, primary_key=True),
        sa.Column("tenant_id", uuid, nullable=False),
        sa.Column("pricing_version_id", uuid, nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("discount_type", sa.String(16), nullable=False),
        sa.Column("value", sa.Integer, nullable=False),
        sa.Column("stacking", sa.String(16), nullable=False, server_default="sequential"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id", "pricing_version_id"], ["pricing_versions.tenant_id", "pricing_versions.id"], ondelete="RESTRICT", name="fk_pricing_discount_version_tenant"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_pricing_discount_tenant_id"),
        sa.CheckConstraint("discount_type IN ('fixed', 'percentage')", name="ck_pricing_discount_type"),
        sa.CheckConstraint("value >= 0", name="ck_pricing_discount_value"),
        sa.CheckConstraint("stacking IN ('stack', 'best_of', 'exclusive', 'sequential')", name="ck_pricing_discount_stacking"),
    )
    op.create_index("ix_pricing_discounts_tenant_version", "pricing_discounts", ["tenant_id", "pricing_version_id"])
    op.execute(
        """
        CREATE FUNCTION classco_reject_pricing_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'pricing history is immutable'; END; $$;
        """
    )
    for table in ("pricing_versions", "pricing_components", "pricing_discounts"):
        op.execute(f"CREATE TRIGGER trg_{table}_immutable BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION classco_reject_pricing_mutation()")


def downgrade() -> None:
    for table in ("pricing_discounts", "pricing_components", "pricing_versions"):
        op.execute(f"DROP TRIGGER trg_{table}_immutable ON {table}")
    op.execute("DROP FUNCTION classco_reject_pricing_mutation()")
    op.drop_index("ix_pricing_discounts_tenant_version", table_name="pricing_discounts")
    op.drop_table("pricing_discounts")
    op.drop_index("ix_pricing_components_tenant_version", table_name="pricing_components")
    op.drop_table("pricing_components")
    op.drop_index("ix_pricing_versions_tenant_plan_dates", table_name="pricing_versions")
    op.drop_table("pricing_versions")
    op.drop_index("ix_pricing_plans_tenant_status", table_name="pricing_plans")
    op.drop_table("pricing_plans")

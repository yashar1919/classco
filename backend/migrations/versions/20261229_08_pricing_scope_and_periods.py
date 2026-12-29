"""Complete pricing line-item and discount applicability contracts.

Revision ID: 20261229_08
Revises: 20261229_07
Create Date: 2026-12-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261229_08"
down_revision: str | None = "20261229_07"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
    op.execute(
        "ALTER TABLE pricing_versions ADD CONSTRAINT "
        "ex_pricing_version_effective_period EXCLUDE USING gist ("
        "tenant_id WITH =, plan_id WITH =, "
        "(daterange(effective_from, COALESCE(effective_until, 'infinity'::date), '[)')) WITH &&)"
    )

    op.add_column(
        "pricing_discounts",
        sa.Column("scope", sa.String(16), nullable=False, server_default="plan"),
    )
    op.add_column(
        "pricing_discounts", sa.Column("target_plan_id", postgresql.UUID(as_uuid=True))
    )
    op.add_column("pricing_discounts", sa.Column("target_period_start", sa.Date()))
    op.add_column("pricing_discounts", sa.Column("target_period_end", sa.Date()))
    op.add_column(
        "pricing_discounts", sa.Column("target_occurrence_id", postgresql.UUID(as_uuid=True))
    )
    op.add_column(
        "pricing_discounts", sa.Column("target_component_id", postgresql.UUID(as_uuid=True))
    )
    op.add_column("pricing_discounts", sa.Column("valid_from", sa.Date()))
    op.add_column("pricing_discounts", sa.Column("valid_until", sa.Date()))
    op.execute("ALTER TABLE pricing_discounts DISABLE TRIGGER trg_pricing_discounts_immutable")
    op.execute(
        "UPDATE pricing_discounts d SET target_plan_id = v.plan_id "
        "FROM pricing_versions v "
        "WHERE d.tenant_id = v.tenant_id AND d.pricing_version_id = v.id"
    )
    op.execute("ALTER TABLE pricing_discounts ENABLE TRIGGER trg_pricing_discounts_immutable")
    op.create_foreign_key(
        "fk_pricing_discount_target_plan_tenant",
        "pricing_discounts",
        "pricing_plans",
        ["tenant_id", "target_plan_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_pricing_discount_target_occurrence_tenant",
        "pricing_discounts",
        "scheduled_occurrences",
        ["tenant_id", "target_occurrence_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_pricing_discount_target_component_tenant",
        "pricing_discounts",
        "pricing_components",
        ["tenant_id", "target_component_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        "ck_pricing_discount_scope_target",
        "pricing_discounts",
        "(scope = 'plan' AND target_plan_id IS NOT NULL AND "
        "target_period_start IS NULL AND target_period_end IS NULL AND "
        "target_occurrence_id IS NULL AND target_component_id IS NULL) OR "
        "(scope = 'period' AND target_plan_id IS NULL AND target_period_start IS NOT NULL "
        "AND target_period_end IS NOT NULL AND target_period_end > target_period_start AND "
        "target_occurrence_id IS NULL AND target_component_id IS NULL) OR "
        "(scope = 'session' AND target_plan_id IS NULL AND target_period_start IS NULL "
        "AND target_period_end IS NULL AND target_occurrence_id IS NOT NULL "
        "AND target_component_id IS NULL) OR "
        "(scope = 'component' AND target_plan_id IS NULL AND target_period_start IS NULL "
        "AND target_period_end IS NULL AND target_occurrence_id IS NULL "
        "AND target_component_id IS NOT NULL)",
    )
    op.create_check_constraint(
        "ck_pricing_discount_validity",
        "pricing_discounts",
        "valid_until IS NULL OR valid_from IS NULL OR valid_until > valid_from",
    )


def downgrade() -> None:
    op.drop_constraint("ck_pricing_discount_validity", "pricing_discounts", type_="check")
    op.drop_constraint("ck_pricing_discount_scope_target", "pricing_discounts", type_="check")
    op.drop_constraint(
        "fk_pricing_discount_target_component_tenant", "pricing_discounts", type_="foreignkey"
    )
    op.drop_constraint(
        "fk_pricing_discount_target_occurrence_tenant", "pricing_discounts", type_="foreignkey"
    )
    op.drop_constraint(
        "fk_pricing_discount_target_plan_tenant", "pricing_discounts", type_="foreignkey"
    )
    for column in (
        "valid_until",
        "valid_from",
        "target_component_id",
        "target_occurrence_id",
        "target_period_end",
        "target_period_start",
        "target_plan_id",
        "scope",
    ):
        op.drop_column("pricing_discounts", column)
    op.execute(
        "ALTER TABLE pricing_versions DROP CONSTRAINT ex_pricing_version_effective_period"
    )

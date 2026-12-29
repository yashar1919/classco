"""Complete Milestone 5 canonical pricing and workflow constraints.

Revision ID: 20261229_07
Revises: 20261229_06
Create Date: 2026-12-29
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "20261229_07"
down_revision: str | None = "20261229_06"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("ck_pricing_component_model", "pricing_components", type_="check")
    op.create_check_constraint(
        "ck_pricing_component_model",
        "pricing_components",
        "model IN ('hourly', 'per_session', 'monthly_fixed', 'package_sessions', "
        "'package_duration', 'stored_value', 'custom', 'manual', 'hybrid')",
    )

    op.add_column(
        "charge_suggestions",
        sa.Column("request_hash", sa.String(64), nullable=False, server_default=""),
    )
    op.add_column("charge_suggestions", sa.Column("invalidated_at", sa.DateTime(timezone=True)))
    op.add_column("charge_suggestions", sa.Column("invalidation_reason", sa.String(500)))
    op.drop_constraint("ck_charge_suggestion_status", "charge_suggestions", type_="check")
    op.create_check_constraint(
        "ck_charge_suggestion_status",
        "charge_suggestions",
        "status IN ('suggested', 'approved', 'deferred', 'invalidated')",
    )
    op.create_unique_constraint(
        "uq_charge_suggestion_idempotency_hash",
        "charge_suggestions",
        ["tenant_id", "idempotency_key", "request_hash"],
    )

    op.add_column(
        "charges",
        sa.Column("request_hash", sa.String(64), nullable=False, server_default=""),
    )

    op.add_column("audit_events", sa.Column("request_id", sa.String(100)))


def downgrade() -> None:
    op.drop_column("audit_events", "request_id")
    op.drop_column("charges", "request_hash")

    op.drop_constraint(
        "uq_charge_suggestion_idempotency_hash", "charge_suggestions", type_="unique"
    )
    op.drop_constraint("ck_charge_suggestion_status", "charge_suggestions", type_="check")
    op.create_check_constraint(
        "ck_charge_suggestion_status",
        "charge_suggestions",
        "status IN ('suggested', 'approved', 'deferred')",
    )
    op.drop_column("charge_suggestions", "invalidation_reason")
    op.drop_column("charge_suggestions", "invalidated_at")
    op.drop_column("charge_suggestions", "request_hash")

    op.drop_constraint("ck_pricing_component_model", "pricing_components", type_="check")
    op.create_check_constraint(
        "ck_pricing_component_model",
        "pricing_components",
        "model IN ('hourly', 'per_session', 'monthly', 'package_sessions', "
        "'package_minutes', 'stored_value', 'manual', 'hybrid')",
    )

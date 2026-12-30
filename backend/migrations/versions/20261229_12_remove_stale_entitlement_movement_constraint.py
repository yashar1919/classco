"""Remove the stale pre-operation entitlement movement uniqueness constraint."""

from collections.abc import Sequence

from alembic import op

revision: str = "20261229_12"
down_revision: str | None = "20261229_11"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STALE_CONSTRAINT = "entitlement_movements_tenant_id_account_id_occurrence_id_mo_key"


def upgrade() -> None:
    op.execute(
        f"""
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1
                FROM pg_constraint
                WHERE conrelid = 'entitlement_movements'::regclass
                  AND conname = '{_STALE_CONSTRAINT}'
            ) THEN
                RAISE EXCEPTION 'Expected stale constraint % was not found', '{_STALE_CONSTRAINT}';
            END IF;
            ALTER TABLE entitlement_movements DROP CONSTRAINT {_STALE_CONSTRAINT};
        END $$;
        """
    )


def downgrade() -> None:
    raise RuntimeError(
        "Migration 20261229_12 is forward-only; restoring the obsolete movement constraint "
        "would violate operation-level idempotency design."
    )
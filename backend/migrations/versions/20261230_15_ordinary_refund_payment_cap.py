"""Enforce the cumulative cap for ordinary payment refunds."""

from collections.abc import Sequence

from alembic import op

revision: str = "20261230_15"
down_revision: str | None = "20261230_14"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE FUNCTION classco_enforce_ordinary_refund_payment_cap()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        DECLARE
            payment_amount bigint;
            refunded_amount bigint;
        BEGIN
            IF NEW.status <> 'posted' OR NEW.package_purchase_id IS NOT NULL THEN
                RETURN NEW;
            END IF;

            SELECT amount_rial
              INTO payment_amount
              FROM payments
             WHERE tenant_id = NEW.tenant_id
               AND id = NEW.payment_id
             FOR UPDATE;

            IF payment_amount IS NULL THEN
                RAISE EXCEPTION 'Refund payment does not exist'
                    USING ERRCODE = '23503';
            END IF;

            SELECT COALESCE(SUM(amount_rial), 0)
              INTO refunded_amount
              FROM refunds
             WHERE tenant_id = NEW.tenant_id
               AND payment_id = NEW.payment_id
               AND status = 'posted'
               AND package_purchase_id IS NULL
               AND id <> NEW.id;

            IF refunded_amount + NEW.amount_rial > payment_amount THEN
                RAISE EXCEPTION 'Ordinary refunds exceed payment amount'
                    USING ERRCODE = '23514';
            END IF;

            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_ordinary_refund_payment_cap
        BEFORE INSERT OR UPDATE OF status, amount_rial, payment_id, tenant_id, package_purchase_id
        ON refunds
        FOR EACH ROW EXECUTE FUNCTION classco_enforce_ordinary_refund_payment_cap()
        """
    )


def downgrade() -> None:
    raise RuntimeError(
        "Migration 20261230_15 is forward-only; downgrade is intentionally unsupported."
    )

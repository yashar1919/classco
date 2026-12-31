"""Harden payment commitments and funded package ownership.

Revision ID: 20261231_16
Revises: 20261230_15
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20261231_16"
down_revision: str | None = "20261230_15"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_ORDINARY_REFUND_FUNCTION = """
CREATE FUNCTION classco_enforce_ordinary_refund_payment_cap()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    payment_amount bigint;
    package_spent bigint;
    ordinary_refunded bigint;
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
      INTO package_spent
      FROM package_purchases
     WHERE tenant_id = NEW.tenant_id
       AND payment_id = NEW.payment_id;

    SELECT COALESCE(SUM(amount_rial), 0)
      INTO ordinary_refunded
      FROM refunds
     WHERE tenant_id = NEW.tenant_id
       AND payment_id = NEW.payment_id
       AND status = 'posted'
       AND package_purchase_id IS NULL
       AND id <> NEW.id;

    IF package_spent + ordinary_refunded + NEW.amount_rial > payment_amount THEN
        RAISE EXCEPTION 'Payment commitments exceed payment amount'
            USING ERRCODE = '23514';
    END IF;

    RETURN NEW;
END;
$$
"""


_PACKAGE_FUNCTION = """
CREATE FUNCTION classco_enforce_paid_package_purchase()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    payment_amount bigint;
    payment_student uuid;
    package_spent bigint;
    ordinary_refunded bigint;
BEGIN
    IF NEW.payment_id IS NULL THEN
        RETURN NEW;
    END IF;

    SELECT amount_rial, student_id
      INTO payment_amount, payment_student
      FROM payments
     WHERE tenant_id = NEW.tenant_id
       AND id = NEW.payment_id
     FOR UPDATE;

    IF payment_amount IS NULL THEN
        RAISE EXCEPTION 'Package payment does not exist'
            USING ERRCODE = '23503';
    END IF;
    IF payment_student IS NULL THEN
        RAISE EXCEPTION 'A funded package requires a student-owned payment'
            USING ERRCODE = '23514';
    END IF;
    IF payment_student IS DISTINCT FROM NEW.student_id THEN
        RAISE EXCEPTION 'Package payment owner does not match package student'
            USING ERRCODE = '23514';
    END IF;

    SELECT COALESCE(SUM(amount_rial), 0)
      INTO package_spent
      FROM package_purchases
     WHERE tenant_id = NEW.tenant_id
       AND payment_id = NEW.payment_id
       AND id <> NEW.id;

    SELECT COALESCE(SUM(amount_rial), 0)
      INTO ordinary_refunded
      FROM refunds
     WHERE tenant_id = NEW.tenant_id
       AND payment_id = NEW.payment_id
       AND status = 'posted'
       AND package_purchase_id IS NULL;

    IF package_spent + ordinary_refunded + NEW.amount_rial > payment_amount THEN
        RAISE EXCEPTION 'Payment commitments exceed payment amount'
            USING ERRCODE = '23514';
    END IF;

    RETURN NEW;
END;
$$
"""


def _restore_migration_15_trigger() -> None:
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
            SELECT amount_rial INTO payment_amount
              FROM payments
             WHERE tenant_id = NEW.tenant_id AND id = NEW.payment_id
             FOR UPDATE;
            IF payment_amount IS NULL THEN
                RAISE EXCEPTION 'Refund payment does not exist' USING ERRCODE = '23503';
            END IF;
            SELECT COALESCE(SUM(amount_rial), 0) INTO refunded_amount
              FROM refunds
             WHERE tenant_id = NEW.tenant_id
               AND payment_id = NEW.payment_id
               AND status = 'posted'
               AND package_purchase_id IS NULL
               AND id <> NEW.id;
            IF refunded_amount + NEW.amount_rial > payment_amount THEN
                RAISE EXCEPTION 'Ordinary refunds exceed payment amount' USING ERRCODE = '23514';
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


def upgrade() -> None:
    op.execute("DROP TRIGGER trg_ordinary_refund_payment_cap ON refunds")
    op.execute("DROP FUNCTION classco_enforce_ordinary_refund_payment_cap()")
    op.execute(_ORDINARY_REFUND_FUNCTION)
    op.execute(
        """
        CREATE TRIGGER trg_ordinary_refund_payment_cap
        BEFORE INSERT OR UPDATE OF status, amount_rial, payment_id, tenant_id, package_purchase_id
        ON refunds
        FOR EACH ROW EXECUTE FUNCTION classco_enforce_ordinary_refund_payment_cap()
        """
    )
    op.execute(_PACKAGE_FUNCTION)
    op.execute(
        """
        CREATE TRIGGER trg_paid_package_purchase_commitment
        BEFORE INSERT OR UPDATE OF tenant_id, payment_id, student_id, amount_rial
        ON package_purchases
        FOR EACH ROW EXECUTE FUNCTION classco_enforce_paid_package_purchase()
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER trg_paid_package_purchase_commitment ON package_purchases")
    op.execute("DROP FUNCTION classco_enforce_paid_package_purchase()")
    op.execute("DROP TRIGGER trg_ordinary_refund_payment_cap ON refunds")
    op.execute("DROP FUNCTION classco_enforce_ordinary_refund_payment_cap()")
    _restore_migration_15_trigger()

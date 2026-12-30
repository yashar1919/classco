"""Harden M6 operation identity, customer credit, and refund bounds.

Revision ID: 20261229_11
Revises: 20261229_10
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20261229_11"
down_revision: str | None = "20261229_10"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE customer_credit_accounts (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL,
            student_id uuid NOT NULL,
            created_at timestamptz NOT NULL,
            UNIQUE (tenant_id, id),
            UNIQUE (tenant_id, student_id),
            CONSTRAINT fk_customer_credit_account_student_tenant
                FOREIGN KEY (tenant_id, student_id) REFERENCES students (tenant_id, id) ON DELETE RESTRICT
        )
        """
    )
    op.execute("CREATE INDEX ix_customer_credit_accounts_tenant_student ON customer_credit_accounts (tenant_id, student_id)")
    op.execute("ALTER TABLE financial_journal_lines ADD COLUMN credit_account_id uuid")
    op.execute("ALTER TABLE financial_journal_lines ADD CONSTRAINT fk_financial_journal_line_credit_account_tenant FOREIGN KEY (tenant_id, credit_account_id) REFERENCES customer_credit_accounts (tenant_id, id) ON DELETE RESTRICT")
    op.execute("ALTER TABLE refunds ADD COLUMN credit_account_id uuid")
    op.execute("ALTER TABLE refunds ADD CONSTRAINT fk_refund_credit_account_tenant FOREIGN KEY (tenant_id, credit_account_id) REFERENCES customer_credit_accounts (tenant_id, id) ON DELETE RESTRICT")
    op.execute("ALTER TABLE payment_allocations ALTER COLUMN payment_id DROP NOT NULL, ADD COLUMN credit_account_id uuid")
    op.execute("ALTER TABLE payment_allocations ADD CONSTRAINT fk_payment_allocation_credit_account_tenant FOREIGN KEY (tenant_id, credit_account_id) REFERENCES customer_credit_accounts (tenant_id, id) ON DELETE RESTRICT")
    op.execute("ALTER TABLE payment_allocations ADD CONSTRAINT ck_payment_allocation_source CHECK (payment_id IS NOT NULL OR credit_account_id IS NOT NULL)")

    op.execute(
        """
        CREATE TABLE entitlement_operations (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL,
            account_id uuid NOT NULL,
            movement_type varchar(16) NOT NULL,
            quantity bigint NOT NULL CHECK (quantity > 0),
            occurrence_id uuid,
            idempotency_key varchar(200) NOT NULL,
            request_hash varchar(64) NOT NULL,
            created_by_user_id uuid NOT NULL REFERENCES user_accounts(id) ON DELETE RESTRICT,
            created_at timestamptz NOT NULL,
            UNIQUE (tenant_id, id),
            UNIQUE (tenant_id, idempotency_key),
            CONSTRAINT fk_entitlement_operation_account_tenant
                FOREIGN KEY (tenant_id, account_id) REFERENCES entitlement_accounts (tenant_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_entitlement_operation_occurrence_tenant
                FOREIGN KEY (tenant_id, occurrence_id) REFERENCES scheduled_occurrences (tenant_id, id) ON DELETE RESTRICT
        )
        """
    )
    op.execute("CREATE INDEX ix_entitlement_operations_tenant_account ON entitlement_operations (tenant_id, account_id, created_at)")
    op.execute(
        """
        INSERT INTO entitlement_operations
            (id, tenant_id, account_id, movement_type, quantity, occurrence_id,
             idempotency_key, request_hash, created_by_user_id, created_at)
        SELECT operation_id, tenant_id, account_id, movement_type, quantity,
               occurrence_id, idempotency_key, request_hash, created_by_user_id, created_at
        FROM entitlement_movements
        """
    )
    op.execute("DROP INDEX IF EXISTS uq_entitlement_movement_request_idempotency")
    op.execute("ALTER TABLE entitlement_movements DROP COLUMN request_idempotency_key")
    op.execute("ALTER TABLE entitlement_movements ADD CONSTRAINT fk_entitlement_movement_operation_tenant FOREIGN KEY (tenant_id, operation_id) REFERENCES entitlement_operations (tenant_id, id) ON DELETE RESTRICT")
    op.execute("ALTER TABLE entitlement_movements DROP CONSTRAINT IF EXISTS entitlement_movements_tenant_id_account_id_occurrence_id_movement_type_key")

    op.execute("ALTER TABLE external_refund_settlements ADD COLUMN idempotency_key varchar(200), ADD COLUMN request_hash varchar(64)")
    op.execute("UPDATE external_refund_settlements SET idempotency_key = external_reference || ':' || id::text, request_hash = md5(external_reference || ':' || coalesce(note, ''))")
    op.execute("ALTER TABLE external_refund_settlements ALTER COLUMN idempotency_key SET NOT NULL, ALTER COLUMN request_hash SET NOT NULL")
    op.execute("ALTER TABLE external_refund_settlements ADD CONSTRAINT uq_external_refund_settlement_idempotency UNIQUE (tenant_id, idempotency_key)")

    for statement in (
        """
        CREATE FUNCTION classco_check_package_refund_integrity() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE purchase_quantity bigint; purchase_amount bigint; purchase_student uuid;
                refunded_quantity bigint; refunded_amount bigint; grant_purchase uuid;
                credit_student uuid;
        BEGIN
            IF NEW.status <> 'posted' THEN RETURN NEW; END IF;
            IF NEW.package_purchase_id IS NULL THEN
                IF NEW.grant_id IS NOT NULL OR NEW.refunded_quantity IS NOT NULL OR NEW.credit_account_id IS NOT NULL THEN
                    RAISE EXCEPTION 'ordinary refunds cannot contain package fields';
                END IF;
                RETURN NEW;
            END IF;
            IF NEW.grant_id IS NULL OR NEW.refunded_quantity IS NULL OR NEW.credit_account_id IS NULL THEN
                RAISE EXCEPTION 'package refunds require purchase, grant, quantity, and credit account';
            END IF;
            SELECT quantity, amount_rial, student_id INTO purchase_quantity, purchase_amount, purchase_student
              FROM package_purchases WHERE tenant_id = NEW.tenant_id AND id = NEW.package_purchase_id FOR UPDATE;
            IF purchase_quantity IS NULL THEN RAISE EXCEPTION 'package purchase not found'; END IF;
            SELECT purchase_id INTO grant_purchase FROM entitlement_grants
              WHERE tenant_id = NEW.tenant_id AND id = NEW.grant_id;
            IF grant_purchase IS DISTINCT FROM NEW.package_purchase_id THEN
                RAISE EXCEPTION 'refund grant does not belong to package purchase';
            END IF;
            SELECT student_id INTO credit_student FROM customer_credit_accounts
              WHERE tenant_id = NEW.tenant_id AND id = NEW.credit_account_id;
            IF credit_student IS DISTINCT FROM purchase_student THEN
                RAISE EXCEPTION 'refund credit account does not belong to package student';
            END IF;
                        SELECT coalesce(sum(refund_row.refunded_quantity), 0), coalesce(sum(refund_row.amount_rial), 0)
              INTO refunded_quantity, refunded_amount
                            FROM refunds AS refund_row WHERE refund_row.tenant_id = NEW.tenant_id
                                AND refund_row.package_purchase_id = NEW.package_purchase_id AND refund_row.status = 'posted'
                                AND refund_row.id <> NEW.id;
            IF refunded_quantity + NEW.refunded_quantity > purchase_quantity THEN
                RAISE EXCEPTION 'package refund quantity exceeds purchase quantity';
            END IF;
            IF refunded_amount + NEW.amount_rial > purchase_amount THEN
                RAISE EXCEPTION 'package refund amount exceeds purchase amount';
            END IF;
            RETURN NEW;
        END; $$
        """,
        """
        CREATE TRIGGER trg_package_refund_integrity BEFORE INSERT OR UPDATE ON refunds
            FOR EACH ROW EXECUTE FUNCTION classco_check_package_refund_integrity();
        """
    ):
        op.execute(statement)


def downgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM payment_allocations WHERE payment_id IS NULL) THEN
                RAISE EXCEPTION 'Cannot downgrade 20261229_11: credit-only payment allocations exist';
            END IF;
        END $$
        """
    )
    op.execute("DROP TRIGGER trg_package_refund_integrity ON refunds")
    op.execute("DROP FUNCTION classco_check_package_refund_integrity()")
    op.execute("ALTER TABLE external_refund_settlements DROP CONSTRAINT uq_external_refund_settlement_idempotency, DROP COLUMN request_hash, DROP COLUMN idempotency_key")
    op.execute("ALTER TABLE entitlement_movements DROP CONSTRAINT fk_entitlement_movement_operation_tenant")
    op.execute("ALTER TABLE entitlement_movements ADD COLUMN request_idempotency_key varchar(200)")
    op.execute("CREATE UNIQUE INDEX uq_entitlement_movement_request_idempotency ON entitlement_movements (tenant_id, request_idempotency_key) WHERE request_idempotency_key IS NOT NULL")
    op.drop_index("ix_entitlement_operations_tenant_account", table_name="entitlement_operations")
    op.drop_table("entitlement_operations")
    op.execute("ALTER TABLE entitlement_movements ADD CONSTRAINT entitlement_movements_tenant_id_account_id_occurrence_id_movement_type_key UNIQUE (tenant_id, account_id, occurrence_id, movement_type)")
    op.execute("ALTER TABLE payment_allocations DROP CONSTRAINT ck_payment_allocation_source, DROP CONSTRAINT fk_payment_allocation_credit_account_tenant, DROP COLUMN credit_account_id, ALTER COLUMN payment_id SET NOT NULL")
    op.execute("ALTER TABLE refunds DROP CONSTRAINT fk_refund_credit_account_tenant, DROP COLUMN credit_account_id")
    op.execute("ALTER TABLE financial_journal_lines DROP CONSTRAINT fk_financial_journal_line_credit_account_tenant, DROP COLUMN credit_account_id")
    op.drop_index("ix_customer_credit_accounts_tenant_student", table_name="customer_credit_accounts")
    op.drop_table("customer_credit_accounts")

"""Add the Milestone 6 financial ledger and entitlement events.

Revision ID: 20261229_09
Revises: 20261229_08
Create Date: 2026-12-30
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20261229_09"
down_revision: str | None = "20261229_08"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    for statement in (
        """
        CREATE TABLE payments (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            student_id uuid,
            amount_rial bigint NOT NULL CHECK (amount_rial > 0),
            currency varchar(3) NOT NULL DEFAULT 'IRR',
            method varchar(32) NOT NULL,
            payer varchar(240),
            external_reference varchar(200),
            note varchar(500),
            status varchar(16) NOT NULL DEFAULT 'posted' CHECK (status IN ('posted', 'reversed')),
            idempotency_key varchar(200) NOT NULL,
            request_hash varchar(64) NOT NULL,
            received_at timestamptz NOT NULL,
            posted_at timestamptz NOT NULL,
            created_by_user_id uuid NOT NULL REFERENCES user_accounts(id) ON DELETE RESTRICT,
            UNIQUE (tenant_id, id),
            UNIQUE (tenant_id, idempotency_key)
        )
        """,
        """
        CREATE INDEX ix_payments_tenant_received ON payments (tenant_id, received_at)
        """,
        """
        CREATE TABLE refunds (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL,
            payment_id uuid NOT NULL,
            amount_rial bigint NOT NULL CHECK (amount_rial > 0),
            reason varchar(500) NOT NULL,
            status varchar(16) NOT NULL DEFAULT 'posted' CHECK (status IN ('posted', 'reversed')),
            idempotency_key varchar(200) NOT NULL,
            request_hash varchar(64) NOT NULL,
            created_by_user_id uuid NOT NULL REFERENCES user_accounts(id) ON DELETE RESTRICT,
            created_at timestamptz NOT NULL,
            UNIQUE (tenant_id, id),
            UNIQUE (tenant_id, idempotency_key),
            CONSTRAINT fk_refund_payment_tenant FOREIGN KEY (tenant_id, payment_id)
                REFERENCES payments (tenant_id, id) ON DELETE RESTRICT
        )
        """,
        """
        CREATE INDEX ix_refunds_tenant_payment ON refunds (tenant_id, payment_id)
        """,
        """
        CREATE TABLE financial_journals (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            entry_type varchar(32) NOT NULL CHECK (entry_type <> ''),
            status varchar(16) NOT NULL DEFAULT 'posted' CHECK (status IN ('draft', 'posted', 'reversed')),
            currency varchar(3) NOT NULL DEFAULT 'IRR',
            charge_id uuid,
            payment_id uuid,
            refund_id uuid,
            idempotency_key varchar(200) NOT NULL,
            description varchar(500) NOT NULL,
            metadata_json jsonb NOT NULL DEFAULT '{}'::jsonb,
            posted_at timestamptz NOT NULL,
            created_by_user_id uuid NOT NULL REFERENCES user_accounts(id) ON DELETE RESTRICT,
            UNIQUE (tenant_id, id),
            UNIQUE (tenant_id, idempotency_key),
            UNIQUE (tenant_id, charge_id),
            UNIQUE (tenant_id, payment_id, entry_type),
            CONSTRAINT fk_financial_journal_charge_tenant FOREIGN KEY (tenant_id, charge_id)
                REFERENCES charges (tenant_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_financial_journal_payment_tenant FOREIGN KEY (tenant_id, payment_id)
                REFERENCES payments (tenant_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_financial_journal_refund_tenant FOREIGN KEY (tenant_id, refund_id)
                REFERENCES refunds (tenant_id, id) ON DELETE RESTRICT
        )
        """,
        """
        CREATE INDEX ix_financial_journals_tenant_posted ON financial_journals (tenant_id, posted_at)
        """,
        """
        CREATE TABLE financial_journal_lines (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL,
            journal_id uuid NOT NULL,
            account varchar(32) NOT NULL CHECK (account IN ('receivable', 'revenue', 'received_funds', 'customer_credit', 'discount', 'refund', 'adjustment')),
            direction varchar(8) NOT NULL CHECK (direction IN ('debit', 'credit')),
            amount_rial bigint NOT NULL CHECK (amount_rial > 0),
            description varchar(500) NOT NULL,
            UNIQUE (tenant_id, id),
            CONSTRAINT fk_financial_journal_line_journal_tenant FOREIGN KEY (tenant_id, journal_id)
                REFERENCES financial_journals (tenant_id, id) ON DELETE RESTRICT
        )
        """,
        """
        CREATE INDEX ix_financial_journal_lines_tenant_journal ON financial_journal_lines (tenant_id, journal_id)
        """,
        """
        CREATE TABLE payment_allocations (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL,
            payment_id uuid NOT NULL,
            charge_id uuid NOT NULL,
            amount_rial bigint NOT NULL CHECK (amount_rial > 0),
            idempotency_key varchar(200) NOT NULL,
            request_hash varchar(64) NOT NULL,
            created_by_user_id uuid NOT NULL REFERENCES user_accounts(id) ON DELETE RESTRICT,
            created_at timestamptz NOT NULL,
            UNIQUE (tenant_id, id),
            UNIQUE (tenant_id, idempotency_key),
            CONSTRAINT fk_payment_allocation_payment_tenant FOREIGN KEY (tenant_id, payment_id)
                REFERENCES payments (tenant_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_payment_allocation_charge_tenant FOREIGN KEY (tenant_id, charge_id)
                REFERENCES charges (tenant_id, id) ON DELETE RESTRICT
        )
        """,
        """
        CREATE INDEX ix_payment_allocations_tenant_payment ON payment_allocations (tenant_id, payment_id)
        """,
        """
        CREATE INDEX ix_payment_allocations_tenant_charge ON payment_allocations (tenant_id, charge_id)
        """,
        """
        CREATE TABLE package_purchases (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL,
            pricing_version_id uuid NOT NULL,
            component_id uuid NOT NULL,
            payment_id uuid,
            student_id uuid NOT NULL,
            enrollment_id uuid NOT NULL,
            quantity integer NOT NULL CHECK (quantity > 0),
            amount_rial bigint NOT NULL CHECK (amount_rial >= 0),
            unit varchar(16) NOT NULL,
            expires_at date,
            snapshot_json jsonb NOT NULL,
            idempotency_key varchar(200) NOT NULL,
            request_hash varchar(64) NOT NULL,
            created_by_user_id uuid NOT NULL REFERENCES user_accounts(id) ON DELETE RESTRICT,
            created_at timestamptz NOT NULL,
            UNIQUE (tenant_id, id),
            UNIQUE (tenant_id, idempotency_key),
            CONSTRAINT fk_package_purchase_version_tenant FOREIGN KEY (tenant_id, pricing_version_id)
                REFERENCES pricing_versions (tenant_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_package_purchase_component_tenant FOREIGN KEY (tenant_id, component_id)
                REFERENCES pricing_components (tenant_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_package_purchase_payment_tenant FOREIGN KEY (tenant_id, payment_id)
                REFERENCES payments (tenant_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_package_purchase_enrollment_tenant FOREIGN KEY (tenant_id, enrollment_id)
                REFERENCES class_enrollments (tenant_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_package_purchase_student_tenant FOREIGN KEY (tenant_id, student_id)
                REFERENCES students (tenant_id, id) ON DELETE RESTRICT
        )
        """,
        """
        CREATE INDEX ix_package_purchases_tenant_student ON package_purchases (tenant_id, student_id)
        """,
        """
        CREATE TABLE entitlement_accounts (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL,
            enrollment_id uuid NOT NULL,
            entitlement_type varchar(16) NOT NULL CHECK (entitlement_type IN ('sessions', 'minutes', 'stored_value')),
            unit varchar(16) NOT NULL CHECK (unit <> ''),
            created_at timestamptz NOT NULL,
            UNIQUE (tenant_id, id),
            UNIQUE (tenant_id, enrollment_id, entitlement_type, unit),
            CONSTRAINT fk_entitlement_account_enrollment_tenant FOREIGN KEY (tenant_id, enrollment_id)
                REFERENCES class_enrollments (tenant_id, id) ON DELETE RESTRICT
        )
        """,
        """
        CREATE INDEX ix_entitlement_accounts_tenant_enrollment ON entitlement_accounts (tenant_id, enrollment_id)
        """,
        """
        CREATE TABLE entitlement_grants (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL,
            account_id uuid NOT NULL,
            purchase_id uuid NOT NULL,
            quantity bigint NOT NULL CHECK (quantity > 0),
            expires_at date,
            policy_snapshot jsonb NOT NULL,
            created_at timestamptz NOT NULL,
            UNIQUE (tenant_id, id),
            CONSTRAINT fk_entitlement_grant_account_tenant FOREIGN KEY (tenant_id, account_id)
                REFERENCES entitlement_accounts (tenant_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_entitlement_grant_purchase_tenant FOREIGN KEY (tenant_id, purchase_id)
                REFERENCES package_purchases (tenant_id, id) ON DELETE RESTRICT
        )
        """,
        """
        CREATE INDEX ix_entitlement_grants_tenant_expiry ON entitlement_grants (tenant_id, expires_at)
        """,
        """
        CREATE TABLE entitlement_movements (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL,
            account_id uuid NOT NULL,
            grant_id uuid,
            occurrence_id uuid,
            movement_type varchar(16) NOT NULL CHECK (movement_type IN ('grant', 'consume', 'restore', 'expire', 'adjust', 'reverse')),
            quantity bigint NOT NULL CHECK (quantity > 0),
            reason varchar(500) NOT NULL,
            idempotency_key varchar(200) NOT NULL,
            request_hash varchar(64) NOT NULL,
            effective_at timestamptz NOT NULL,
            created_by_user_id uuid NOT NULL REFERENCES user_accounts(id) ON DELETE RESTRICT,
            created_at timestamptz NOT NULL,
            UNIQUE (tenant_id, id),
            UNIQUE (tenant_id, idempotency_key),
            UNIQUE (tenant_id, account_id, occurrence_id, movement_type),
            CONSTRAINT fk_entitlement_movement_account_tenant FOREIGN KEY (tenant_id, account_id)
                REFERENCES entitlement_accounts (tenant_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_entitlement_movement_grant_tenant FOREIGN KEY (tenant_id, grant_id)
                REFERENCES entitlement_grants (tenant_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_entitlement_movement_occurrence_tenant FOREIGN KEY (tenant_id, occurrence_id)
                REFERENCES scheduled_occurrences (tenant_id, id) ON DELETE RESTRICT
        )
        """,
        """
        CREATE INDEX ix_entitlement_movements_tenant_account ON entitlement_movements (tenant_id, account_id, effective_at)
        """
    ):
        op.execute(statement)
    for statement in (
        """
        CREATE FUNCTION classco_check_financial_journal_balance() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE debit_total bigint; credit_total bigint; line_count integer;
        BEGIN
            SELECT count(*), COALESCE(sum(amount_rial) FILTER (WHERE direction = 'debit'), 0),
                   COALESCE(sum(amount_rial) FILTER (WHERE direction = 'credit'), 0)
              INTO line_count, debit_total, credit_total
              FROM financial_journal_lines WHERE tenant_id = NEW.tenant_id AND journal_id = NEW.id;
            IF line_count < 2 OR debit_total <> credit_total THEN
                RAISE EXCEPTION 'financial journal is not balanced';
            END IF;
            RETURN NEW;
        END; $$
        """,
        """
        CREATE CONSTRAINT TRIGGER trg_financial_journal_balance
        AFTER INSERT OR UPDATE OF status ON financial_journals
        DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
        WHEN (NEW.status = 'posted') EXECUTE FUNCTION classco_check_financial_journal_balance()
        """,
        """
        CREATE FUNCTION classco_reject_posted_financial_mutation() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF OLD.status = 'posted' THEN RAISE EXCEPTION 'posted financial history is immutable'; END IF;
            RETURN NEW;
        END; $$
        """,
        """
        CREATE TRIGGER trg_financial_journals_immutable BEFORE UPDATE OR DELETE ON financial_journals
            FOR EACH ROW EXECUTE FUNCTION classco_reject_posted_financial_mutation()
        """,
        """
        CREATE FUNCTION classco_reject_posted_financial_line_mutation() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF (SELECT status FROM financial_journals WHERE tenant_id = OLD.tenant_id AND id = OLD.journal_id) = 'posted' THEN
                RAISE EXCEPTION 'posted financial history is immutable';
            END IF;
            RETURN OLD;
        END; $$
        """,
        """
        CREATE TRIGGER trg_financial_journal_lines_immutable BEFORE UPDATE OR DELETE ON financial_journal_lines
            FOR EACH ROW EXECUTE FUNCTION classco_reject_posted_financial_line_mutation()

        """
    ):
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP TRIGGER trg_financial_journal_lines_immutable ON financial_journal_lines")
    op.execute("DROP TRIGGER trg_financial_journals_immutable ON financial_journals")
    op.execute("DROP CONSTRAINT TRIGGER trg_financial_journal_balance ON financial_journals")
    op.execute("DROP FUNCTION classco_reject_posted_financial_line_mutation()")
    op.execute("DROP FUNCTION classco_reject_posted_financial_mutation()")
    op.execute("DROP FUNCTION classco_check_financial_journal_balance()")
    for table in (
        "entitlement_movements",
        "entitlement_grants",
        "entitlement_accounts",
        "package_purchases",
        "payment_allocations",
        "financial_journal_lines",
        "financial_journals",
        "refunds",
        "payments",
    ):
        op.drop_table(table)

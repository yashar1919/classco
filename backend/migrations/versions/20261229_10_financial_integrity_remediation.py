"""Enforce M6 financial and entitlement integrity corrections.

Revision ID: 20261229_10
Revises: 20261229_09
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20261229_10"
down_revision: str | None = "20261229_09"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE refunds ADD COLUMN package_purchase_id uuid, ADD COLUMN grant_id uuid, ADD COLUMN refunded_quantity bigint")
    op.execute("ALTER TABLE refunds ADD CONSTRAINT fk_refund_package_purchase_tenant FOREIGN KEY (tenant_id, package_purchase_id) REFERENCES package_purchases (tenant_id, id) ON DELETE RESTRICT")
    op.execute("ALTER TABLE refunds ADD CONSTRAINT fk_refund_grant_tenant FOREIGN KEY (tenant_id, grant_id) REFERENCES entitlement_grants (tenant_id, id) ON DELETE RESTRICT")
    op.execute("ALTER TABLE refunds ADD CONSTRAINT ck_refund_refunded_quantity CHECK (refunded_quantity IS NULL OR refunded_quantity > 0)")
    op.execute("ALTER TABLE entitlement_movements ADD COLUMN operation_id uuid, ADD COLUMN reversal_of_movement_id uuid, ADD COLUMN request_idempotency_key varchar(200)")
    op.execute("UPDATE entitlement_movements SET operation_id = md5(id::text)::uuid WHERE operation_id IS NULL")
    op.execute("ALTER TABLE entitlement_movements ALTER COLUMN operation_id SET NOT NULL")
    op.execute("ALTER TABLE entitlement_movements ADD CONSTRAINT fk_entitlement_movement_reversal_tenant FOREIGN KEY (tenant_id, reversal_of_movement_id) REFERENCES entitlement_movements (tenant_id, id) ON DELETE RESTRICT")
    op.execute("CREATE UNIQUE INDEX uq_entitlement_movement_request_idempotency ON entitlement_movements (tenant_id, request_idempotency_key) WHERE request_idempotency_key IS NOT NULL")
    op.execute("ALTER TABLE financial_journals DROP CONSTRAINT IF EXISTS financial_journals_tenant_id_payment_id_entry_type_key")
    op.execute("CREATE UNIQUE INDEX uq_financial_journal_payment_type_non_refund ON financial_journals (tenant_id, payment_id, entry_type) WHERE entry_type <> 'refund'")
    op.execute("""
        CREATE TABLE external_refund_settlements (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL,
            refund_id uuid NOT NULL,
            external_reference varchar(200) NOT NULL,
            note varchar(500),
            reported_by_user_id uuid NOT NULL REFERENCES user_accounts(id) ON DELETE RESTRICT,
            reported_at timestamptz NOT NULL,
            UNIQUE (tenant_id, refund_id),
            CONSTRAINT fk_external_refund_settlement_refund_tenant FOREIGN KEY (tenant_id, refund_id)
                REFERENCES refunds (tenant_id, id) ON DELETE RESTRICT
        )
    """)
    op.execute("CREATE INDEX ix_external_refund_settlements_tenant_reported ON external_refund_settlements (tenant_id, reported_at)")
    for statement in (
        """
        CREATE FUNCTION classco_reject_immutable_finance_history() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'financial and entitlement history is immutable';
        END; $$
        """,
        """
        CREATE TRIGGER trg_payments_immutable BEFORE UPDATE OR DELETE ON payments FOR EACH ROW EXECUTE FUNCTION classco_reject_immutable_finance_history();
        """,
        """
        CREATE TRIGGER trg_payment_allocations_immutable BEFORE UPDATE OR DELETE ON payment_allocations FOR EACH ROW EXECUTE FUNCTION classco_reject_immutable_finance_history();
        """,
        """
        CREATE TRIGGER trg_refunds_immutable BEFORE UPDATE OR DELETE ON refunds FOR EACH ROW EXECUTE FUNCTION classco_reject_immutable_finance_history();
        """,
        """
        CREATE TRIGGER trg_package_purchases_immutable BEFORE UPDATE OR DELETE ON package_purchases FOR EACH ROW EXECUTE FUNCTION classco_reject_immutable_finance_history();
        """,
        """
        CREATE TRIGGER trg_entitlement_accounts_immutable BEFORE UPDATE OR DELETE ON entitlement_accounts FOR EACH ROW EXECUTE FUNCTION classco_reject_immutable_finance_history();
        """,
        """
        CREATE TRIGGER trg_entitlement_grants_immutable BEFORE UPDATE OR DELETE ON entitlement_grants FOR EACH ROW EXECUTE FUNCTION classco_reject_immutable_finance_history();
        """,
        """
        CREATE TRIGGER trg_entitlement_movements_immutable BEFORE UPDATE OR DELETE ON entitlement_movements FOR EACH ROW EXECUTE FUNCTION classco_reject_immutable_finance_history();
        """,
        """
        CREATE TRIGGER trg_external_refund_settlements_immutable BEFORE UPDATE OR DELETE ON external_refund_settlements FOR EACH ROW EXECUTE FUNCTION classco_reject_immutable_finance_history();
        """
    ):
        op.execute(statement)

def downgrade() -> None:
    op.execute("DROP TRIGGER trg_external_refund_settlements_immutable ON external_refund_settlements")
    op.execute("DROP TRIGGER trg_entitlement_movements_immutable ON entitlement_movements")
    op.execute("DROP TRIGGER trg_entitlement_grants_immutable ON entitlement_grants")
    op.execute("DROP TRIGGER trg_entitlement_accounts_immutable ON entitlement_accounts")
    op.execute("DROP TRIGGER trg_package_purchases_immutable ON package_purchases")
    op.execute("DROP TRIGGER trg_refunds_immutable ON refunds")
    op.execute("DROP TRIGGER trg_payment_allocations_immutable ON payment_allocations")
    op.execute("DROP TRIGGER trg_payments_immutable ON payments")
    op.execute("DROP FUNCTION classco_reject_immutable_finance_history()")
    op.drop_index("ix_external_refund_settlements_tenant_reported", table_name="external_refund_settlements")
    op.drop_table("external_refund_settlements")
    op.drop_index("uq_financial_journal_payment_type_non_refund", table_name="financial_journals")
    op.execute("ALTER TABLE financial_journals ADD CONSTRAINT financial_journals_tenant_id_payment_id_entry_type_key UNIQUE (tenant_id, payment_id, entry_type)")
    op.drop_index("uq_entitlement_movement_request_idempotency", table_name="entitlement_movements")
    op.execute("ALTER TABLE entitlement_movements DROP CONSTRAINT fk_entitlement_movement_reversal_tenant")
    op.execute("ALTER TABLE entitlement_movements DROP COLUMN request_idempotency_key, DROP COLUMN reversal_of_movement_id, DROP COLUMN operation_id")
    op.execute("ALTER TABLE refunds DROP CONSTRAINT ck_refund_refunded_quantity, DROP CONSTRAINT fk_refund_grant_tenant, DROP CONSTRAINT fk_refund_package_purchase_tenant")
    op.execute("ALTER TABLE refunds DROP COLUMN refunded_quantity, DROP COLUMN grant_id, DROP COLUMN package_purchase_id")

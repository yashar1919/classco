"""Persist allocation-level ordinary refund reversals.

Historical source allocation identity is only recoverable when a refund's
payment and source charge identify one allocation. Ambiguous historical rows
are intentionally left unmapped; the service reserves their amounts from
future source reversals instead of fabricating an allocation.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20261230_14"
down_revision: str | None = "20261230_13"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("DROP INDEX uq_financial_journal_payment_type_non_refund")
    op.execute(
        "CREATE UNIQUE INDEX uq_financial_journal_payment_type_non_refund "
        "ON financial_journals (tenant_id, payment_id, entry_type) "
        "WHERE entry_type NOT IN ('refund', 'allocation')"
    )
    op.execute(
        """
        CREATE TABLE refund_source_allocations (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL,
            refund_id uuid NOT NULL,
            payment_allocation_id uuid NOT NULL,
            source_journal_line_id uuid NOT NULL,
            amount_rial bigint NOT NULL CHECK (amount_rial > 0),
            created_at timestamptz NOT NULL,
            UNIQUE (tenant_id, id),
            CONSTRAINT refund_source_allocations_tenant_refund_allocation_key
                UNIQUE (tenant_id, refund_id, payment_allocation_id),
            CONSTRAINT fk_refund_source_allocation_refund_tenant
                FOREIGN KEY (tenant_id, refund_id)
                REFERENCES refunds (tenant_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_refund_source_allocation_payment_allocation_tenant
                FOREIGN KEY (tenant_id, payment_allocation_id)
                REFERENCES payment_allocations (tenant_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_refund_source_allocation_journal_line_tenant
                FOREIGN KEY (tenant_id, source_journal_line_id)
                REFERENCES financial_journal_lines (tenant_id, id) ON DELETE RESTRICT
        )
        """
    )
    op.execute(
        """
        CREATE FUNCTION classco_enforce_refund_source_allocation_cap()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        DECLARE
            source_capacity bigint;
            already_refunded bigint;
        BEGIN
            SELECT amount_rial
              INTO source_capacity
              FROM payment_allocations
             WHERE tenant_id = NEW.tenant_id
               AND id = NEW.payment_allocation_id
             FOR UPDATE;

            IF source_capacity IS NULL THEN
                RAISE EXCEPTION 'Refund source payment allocation does not exist'
                    USING ERRCODE = '23503';
            END IF;

            SELECT COALESCE(SUM(amount_rial), 0)
              INTO already_refunded
              FROM refund_source_allocations
             WHERE tenant_id = NEW.tenant_id
               AND payment_allocation_id = NEW.payment_allocation_id;

            IF already_refunded + NEW.amount_rial > source_capacity THEN
                RAISE EXCEPTION 'Refund source allocation exceeds refundable capacity'
                    USING ERRCODE = '23514';
            END IF;

            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_refund_source_allocations_cap
        BEFORE INSERT ON refund_source_allocations
        FOR EACH ROW EXECUTE FUNCTION classco_enforce_refund_source_allocation_cap()
        """
    )
    op.execute(
        "CREATE INDEX ix_refund_source_allocations_tenant_refund "
        "ON refund_source_allocations (tenant_id, refund_id)"
    )
    op.execute(
        """
                WITH candidate AS (
                        SELECT r.id AS refund_id,
                                     r.tenant_id,
                                     r.payment_id,
                                     r.amount_rial,
                                     r.created_at AS refund_created_at,
                                     pa.id AS payment_allocation_id,
                                     pa.amount_rial AS allocation_amount,
                                     line.id AS source_journal_line_id,
                                     COUNT(*) OVER (PARTITION BY r.id) AS allocation_count
                            FROM refunds AS r
                            JOIN payment_allocations AS pa
                                ON pa.tenant_id = r.tenant_id
                             AND pa.payment_id = r.payment_id
                             AND pa.charge_id = r.source_charge_id
                            JOIN LATERAL (
                                    SELECT line.id
                                        FROM financial_journal_lines AS line
                                     WHERE line.tenant_id = r.tenant_id
                                         AND line.journal_id = r.source_journal_id
                                         AND line.direction = 'credit'
                                     ORDER BY line.id
                                     LIMIT 1
                            ) AS line ON TRUE
                         WHERE r.source_charge_id IS NOT NULL
                             AND r.source_journal_id IS NOT NULL
                ), ordered AS (
                        SELECT candidate.*,
                                     COALESCE(
                                             SUM(amount_rial) OVER (
                                                     PARTITION BY payment_allocation_id
                                                     ORDER BY refund_created_at, refund_id
                                                       ROWS BETWEEN UNBOUNDED PRECEDING
                                                       AND 1 PRECEDING
                                             ),
                                             0
                                     ) AS prior_refunded
                            FROM candidate
                )
                INSERT INTO refund_source_allocations
            (id, tenant_id, refund_id, payment_allocation_id,
             source_journal_line_id, amount_rial, created_at)
                SELECT md5(ordered.refund_id::text || ordered.payment_allocation_id::text)::uuid,
                             ordered.tenant_id,
                             ordered.refund_id,
                             ordered.payment_allocation_id,
                             ordered.source_journal_line_id,
                               LEAST(
                                   ordered.amount_rial,
                                   ordered.allocation_amount - ordered.prior_refunded
                               ),
                             ordered.refund_created_at
                    FROM ordered
                 WHERE ordered.allocation_count = 1
                     AND ordered.amount_rial > ordered.prior_refunded
        ON CONFLICT (tenant_id, refund_id, payment_allocation_id) DO NOTHING
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_refund_source_allocations_immutable
        BEFORE UPDATE OR DELETE ON refund_source_allocations
        FOR EACH ROW EXECUTE FUNCTION classco_reject_immutable_finance_history()
        """
    )


def downgrade() -> None:
    raise RuntimeError(
        "Migration 20261230_14 is forward-only; downgrade is intentionally unsupported."
    )
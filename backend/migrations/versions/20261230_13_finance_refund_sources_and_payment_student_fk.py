"""Add refund source references and tenant-safe payment student ownership.

Revision ID: 20261230_13
Revises: 20261229_12
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20261230_13"
down_revision: str | None = "20261229_12"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE refunds ADD COLUMN source_charge_id uuid")
    op.execute("ALTER TABLE refunds ADD COLUMN source_journal_id uuid")
    op.execute(
        "ALTER TABLE refunds ADD CONSTRAINT fk_refund_source_charge_tenant "
        "FOREIGN KEY (tenant_id, source_charge_id) REFERENCES charges (tenant_id, id) "
        "ON DELETE RESTRICT"
    )
    op.execute(
        "ALTER TABLE refunds ADD CONSTRAINT fk_refund_source_journal_tenant "
        "FOREIGN KEY (tenant_id, source_journal_id) REFERENCES financial_journals (tenant_id, id) "
        "ON DELETE RESTRICT"
    )
    op.execute(
        "ALTER TABLE payments ADD CONSTRAINT fk_payment_student_tenant "
        "FOREIGN KEY (tenant_id, student_id) REFERENCES students (tenant_id, id) "
        "ON DELETE RESTRICT"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE payments DROP CONSTRAINT fk_payment_student_tenant")
    op.execute("ALTER TABLE refunds DROP CONSTRAINT fk_refund_source_journal_tenant")
    op.execute("ALTER TABLE refunds DROP CONSTRAINT fk_refund_source_charge_tenant")
    op.execute("ALTER TABLE refunds DROP COLUMN source_journal_id, DROP COLUMN source_charge_id")

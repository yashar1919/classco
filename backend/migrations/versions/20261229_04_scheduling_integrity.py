"""Protect scheduling history and occurrence identity invariants.

Revision ID: 20261229_04
Revises: 20261229_03
Create Date: 2026-12-29
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20261229_04"
down_revision: str | None = "20261229_03"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_OCCURRENCE_SOURCE_FIELDS = (
    "(source_type = 'recurring' AND schedule_version_id IS NOT NULL "
    "AND schedule_slot_id IS NOT NULL AND local_occurrence_date IS NOT NULL "
    "AND recurrence_sequence IS NOT NULL AND recurrence_sequence > 0 "
    "AND source_occurrence_id IS NULL) OR "
    "(source_type = 'one_off' AND schedule_version_id IS NULL "
    "AND schedule_slot_id IS NULL AND local_occurrence_date IS NOT NULL "
    "AND recurrence_sequence IS NULL AND source_occurrence_id IS NULL) OR "
    "(source_type = 'replacement' AND schedule_version_id IS NULL "
    "AND schedule_slot_id IS NULL AND local_occurrence_date IS NOT NULL "
    "AND recurrence_sequence IS NULL AND source_occurrence_id IS NOT NULL)"
)


def upgrade() -> None:
    op.create_check_constraint(
        "ck_occurrence_source_fields", "scheduled_occurrences", _OCCURRENCE_SOURCE_FIELDS
    )
    op.execute(
        """
        CREATE FUNCTION classco_reject_schedule_version_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            RAISE EXCEPTION 'schedule_versions are immutable';
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_schedule_versions_immutable
        BEFORE UPDATE OR DELETE ON schedule_versions
        FOR EACH ROW
        EXECUTE FUNCTION classco_reject_schedule_version_mutation();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER trg_schedule_versions_immutable ON schedule_versions")
    op.execute("DROP FUNCTION classco_reject_schedule_version_mutation()")
    op.drop_constraint(
        "ck_occurrence_source_fields", "scheduled_occurrences", type_="check"
    )
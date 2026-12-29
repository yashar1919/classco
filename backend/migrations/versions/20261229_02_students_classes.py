"""Add tenant-scoped students, classes, and enrollments.

Revision ID: 20261229_02
Revises: 20261229_01
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261229_02"
down_revision: str | None = "20261229_01"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    uuid_type = postgresql.UUID(as_uuid=True)
    timestamp_type = sa.DateTime(timezone=True)

    op.create_table(
        "students",
        sa.Column("id", uuid_type, primary_key=True, nullable=False),
        sa.Column("tenant_id", uuid_type, nullable=False),
        sa.Column("full_name", sa.String(length=160), nullable=False),
        sa.Column("phone", sa.String(length=32), nullable=True),
        sa.Column("alternate_contact", sa.String(length=160), nullable=True),
        sa.Column("guardian_contact", sa.String(length=160), nullable=True),
        sa.Column("date_of_birth", sa.Date(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("tags", postgresql.ARRAY(sa.String(length=64)), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="active", nullable=False),
        sa.Column("archived_at", timestamp_type, nullable=True),
        sa.Column("created_at", timestamp_type, server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", timestamp_type, server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.CheckConstraint("status IN ('active', 'paused', 'archived')", name="ck_student_status"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_student_tenant_id"),
    )
    op.create_index("ix_students_tenant_status", "students", ["tenant_id", "status"])
    op.create_index("ix_students_tenant_name", "students", ["tenant_id", "full_name"])

    op.create_table(
        "classes",
        sa.Column("id", uuid_type, primary_key=True, nullable=False),
        sa.Column("tenant_id", uuid_type, nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("subject", sa.String(length=160), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("location", sa.String(length=240), nullable=True),
        sa.Column("mode", sa.String(length=32), nullable=True),
        sa.Column("status", sa.String(length=16), server_default="active", nullable=False),
        sa.Column("class_type", sa.String(length=16), server_default="private", nullable=False),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("created_at", timestamp_type, server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", timestamp_type, server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.CheckConstraint(
            "status IN ('active', 'paused', 'completed', 'archived')", name="ck_class_status"
        ),
        sa.CheckConstraint("class_type = 'private'", name="ck_class_type_private"),
        sa.CheckConstraint(
            "end_date IS NULL OR start_date IS NULL OR end_date >= start_date",
            name="ck_class_dates",
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_class_tenant_id"),
    )
    op.create_index("ix_classes_tenant_status", "classes", ["tenant_id", "status"])

    op.create_table(
        "class_enrollments",
        sa.Column("id", uuid_type, primary_key=True, nullable=False),
        sa.Column("tenant_id", uuid_type, nullable=False),
        sa.Column("class_id", uuid_type, nullable=False),
        sa.Column("student_id", uuid_type, nullable=False),
        sa.Column("status", sa.String(length=16), server_default="active", nullable=False),
        sa.Column("started_on", sa.Date(), nullable=True),
        sa.Column("ended_on", sa.Date(), nullable=True),
        sa.Column("created_at", timestamp_type, server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", timestamp_type, server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "status IN ('active', 'ended', 'archived')", name="ck_enrollment_status"
        ),
        sa.CheckConstraint(
            "ended_on IS NULL OR started_on IS NULL OR ended_on >= started_on",
            name="ck_enrollment_dates",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "class_id"],
            ["classes.tenant_id", "classes.id"],
            ondelete="RESTRICT",
            name="fk_enrollment_class_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "student_id"],
            ["students.tenant_id", "students.id"],
            ondelete="RESTRICT",
            name="fk_enrollment_student_tenant",
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_enrollment_tenant_id"),
    )
    op.create_index(
        "ix_enrollments_tenant_class_status",
        "class_enrollments",
        ["tenant_id", "class_id", "status"],
    )
    op.create_index(
        "ix_enrollments_tenant_student_status",
        "class_enrollments",
        ["tenant_id", "student_id", "status"],
    )
    op.create_index(
        "uq_active_enrollment_per_class",
        "class_enrollments",
        ["tenant_id", "class_id"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
    )


def downgrade() -> None:
    op.drop_index("uq_active_enrollment_per_class", table_name="class_enrollments")
    op.drop_index("ix_enrollments_tenant_student_status", table_name="class_enrollments")
    op.drop_index("ix_enrollments_tenant_class_status", table_name="class_enrollments")
    op.drop_table("class_enrollments")
    op.drop_index("ix_classes_tenant_status", table_name="classes")
    op.drop_table("classes")
    op.drop_index("ix_students_tenant_name", table_name="students")
    op.drop_index("ix_students_tenant_status", table_name="students")
    op.drop_table("students")

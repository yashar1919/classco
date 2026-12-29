"""Add identity, authentication, and tenant settings tables.

Revision ID: 20261229_01
Revises:
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261229_01"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    uuid_type = postgresql.UUID(as_uuid=True)
    timestamp_type = sa.DateTime(timezone=True)

    op.create_table(
        "tenants",
        sa.Column("id", uuid_type, primary_key=True, nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("created_at", timestamp_type, server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", timestamp_type, server_default=sa.text("now()"), nullable=False),
    )
    op.create_table(
        "user_accounts",
        sa.Column("id", uuid_type, primary_key=True, nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("password_hash", sa.String(length=512), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="active", nullable=False),
        sa.Column("email_verified_at", timestamp_type, nullable=True),
        sa.Column("created_at", timestamp_type, server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", timestamp_type, server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("status IN ('active', 'disabled')", name="ck_user_status"),
        sa.UniqueConstraint("email", name="uq_user_email"),
    )
    op.create_table(
        "teacher_profiles",
        sa.Column("id", uuid_type, primary_key=True, nullable=False),
        sa.Column("tenant_id", uuid_type, nullable=False),
        sa.Column("user_id", uuid_type, nullable=False),
        sa.Column("display_name", sa.String(length=160), nullable=False),
        sa.Column("timezone", sa.String(length=64), server_default="UTC", nullable=False),
        sa.Column("locale", sa.String(length=16), server_default="fa-IR", nullable=False),
        sa.Column("created_at", timestamp_type, server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", timestamp_type, server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["user_id"], ["user_accounts.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("tenant_id", name="uq_teacher_profile_tenant"),
        sa.UniqueConstraint("user_id", name="uq_teacher_profile_user"),
    )
    op.create_table(
        "memberships",
        sa.Column("id", uuid_type, primary_key=True, nullable=False),
        sa.Column("user_id", uuid_type, nullable=False),
        sa.Column("tenant_id", uuid_type, nullable=False),
        sa.Column("role", sa.String(length=16), server_default="owner", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("created_at", timestamp_type, server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("role IN ('owner', 'admin', 'member')", name="ck_membership_role"),
        sa.ForeignKeyConstraint(["user_id"], ["user_accounts.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("user_id", "tenant_id", name="uq_membership_user_tenant"),
    )
    op.create_index("ix_memberships_tenant_active", "memberships", ["tenant_id", "is_active"])
    op.create_table(
        "auth_sessions",
        sa.Column("id", uuid_type, primary_key=True, nullable=False),
        sa.Column("user_id", uuid_type, nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("csrf_token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", timestamp_type, nullable=False),
        sa.Column("revoked_at", timestamp_type, nullable=True),
        sa.Column("created_at", timestamp_type, server_default=sa.text("now()"), nullable=False),
        sa.Column("last_seen_at", timestamp_type, server_default=sa.text("now()"), nullable=False),
        sa.Column("user_agent", sa.String(length=512), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["user_accounts.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("token_hash", name="uq_auth_session_token_hash"),
    )
    op.create_index("ix_auth_sessions_user_expires", "auth_sessions", ["user_id", "expires_at"])
    op.create_table(
        "tenant_settings",
        sa.Column("tenant_id", uuid_type, primary_key=True, nullable=False),
        sa.Column("display_name", sa.String(length=160), nullable=False),
        sa.Column("timezone", sa.String(length=64), server_default="UTC", nullable=False),
        sa.Column("locale", sa.String(length=16), server_default="fa-IR", nullable=False),
        sa.Column("created_at", timestamp_type, server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", timestamp_type, server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
    )


def downgrade() -> None:
    op.drop_table("tenant_settings")
    op.drop_index("ix_auth_sessions_user_expires", table_name="auth_sessions")
    op.drop_table("auth_sessions")
    op.drop_index("ix_memberships_tenant_active", table_name="memberships")
    op.drop_table("memberships")
    op.drop_table("teacher_profiles")
    op.drop_table("user_accounts")
    op.drop_table("tenants")

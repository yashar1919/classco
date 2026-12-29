from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    ARRAY,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from classco.infrastructure.persistence.base import Base
from classco.modules.identity.models import Tenant, utc_now


class Student(Base):
    __tablename__ = "students"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'paused', 'archived')", name="ck_student_status"),
        UniqueConstraint("tenant_id", "id", name="uq_student_tenant_id"),
        Index("ix_students_tenant_status", "tenant_id", "status"),
        Index("ix_students_tenant_name", "tenant_id", "full_name"),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(32))
    alternate_contact: Mapped[str | None] = mapped_column(String(160))
    guardian_contact: Mapped[str | None] = mapped_column(String(160))
    date_of_birth: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(Text)
    tags: Mapped[list[str]] = mapped_column(ARRAY(String(64)), default=list, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    tenant: Mapped[Tenant] = relationship()
    enrollments: Mapped[list["ClassEnrollment"]] = relationship(
        back_populates="student", overlaps="teaching_class,enrollments"
    )


class TeachingClass(Base):
    __tablename__ = "classes"
    __table_args__ = (
        CheckConstraint(
            "status IN ('active', 'paused', 'completed', 'archived')", name="ck_class_status"
        ),
        CheckConstraint("class_type = 'private'", name="ck_class_type_private"),
        CheckConstraint(
            "end_date IS NULL OR start_date IS NULL OR end_date >= start_date",
            name="ck_class_dates",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_class_tenant_id"),
        Index("ix_classes_tenant_status", "tenant_id", "status"),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    subject: Mapped[str | None] = mapped_column(String(160))
    description: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(String(240))
    mode: Mapped[str | None] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)
    class_type: Mapped[str] = mapped_column(String(16), default="private", nullable=False)
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )
    tenant: Mapped[Tenant] = relationship()
    enrollments: Mapped[list["ClassEnrollment"]] = relationship(
        back_populates="teaching_class", overlaps="student,enrollments"
    )


class ClassEnrollment(Base):
    __tablename__ = "class_enrollments"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'ended', 'archived')", name="ck_enrollment_status"),
        CheckConstraint(
            "ended_on IS NULL OR started_on IS NULL OR ended_on >= started_on",
            name="ck_enrollment_dates",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_enrollment_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "class_id"],
            ["classes.tenant_id", "classes.id"],
            ondelete="RESTRICT",
            name="fk_enrollment_class_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "student_id"],
            ["students.tenant_id", "students.id"],
            ondelete="RESTRICT",
            name="fk_enrollment_student_tenant",
        ),
        Index("ix_enrollments_tenant_class_status", "tenant_id", "class_id", "status"),
        Index("ix_enrollments_tenant_student_status", "tenant_id", "student_id", "status"),
        Index(
            "uq_active_enrollment_per_class",
            "tenant_id",
            "class_id",
            unique=True,
            postgresql_where="status = 'active'",
        ),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    class_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    student_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)
    started_on: Mapped[date | None] = mapped_column(Date)
    ended_on: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    teaching_class: Mapped[TeachingClass] = relationship(
        back_populates="enrollments", overlaps="student,enrollments"
    )
    student: Mapped[Student] = relationship(
        back_populates="enrollments", overlaps="teaching_class,enrollments"
    )

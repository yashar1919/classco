from datetime import UTC, date, datetime
from uuid import UUID

from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from classco.core.errors import AppError
from classco.modules.education.models import ClassEnrollment, Student, TeachingClass
from classco.modules.education.schemas import (
    ClassCreate,
    ClassUpdate,
    EnrollmentCreate,
    StudentCreate,
    StudentUpdate,
)
from classco.modules.identity.models import AuthSession, Membership, Tenant, UserAccount
from classco.modules.identity.service import get_session_for_request, verify_csrf

Identity = tuple[UserAccount, Tenant, Membership]


def _clean_optional(value: str | None) -> str | None:
    return value.strip() if value is not None else None


def _validate_date_range(start_date: date | None, end_date: date | None) -> None:
    if start_date and end_date and end_date < start_date:
        raise AppError("VALIDATION_ERROR", "The date range is invalid.", 422)


async def require_mutation_csrf(request: Request, session: AsyncSession) -> None:
    auth_session: AuthSession | None = await get_session_for_request(request, session)
    verify_csrf(request, request.headers.get("X-CSRF-Token"), auth_session)


async def create_student(session: AsyncSession, tenant_id: UUID, payload: StudentCreate) -> Student:
    student = Student(
        tenant_id=tenant_id,
        full_name=payload.full_name,
        phone=_clean_optional(payload.phone),
        alternate_contact=_clean_optional(payload.alternate_contact),
        guardian_contact=_clean_optional(payload.guardian_contact),
        date_of_birth=payload.date_of_birth,
        notes=_clean_optional(payload.notes),
        tags=payload.tags,
    )
    session.add(student)
    await session.flush()
    return student


async def list_students(
    session: AsyncSession,
    tenant_id: UUID,
    limit: int,
    offset: int,
    status: str | None,
    search: str | None,
) -> tuple[list[Student], int]:
    filters = [Student.tenant_id == tenant_id]
    if status:
        filters.append(Student.status == status)
    else:
        filters.append(Student.status != "archived")
    if search:
        filters.append(Student.full_name.ilike(f"%{search.strip()}%"))
    total = await session.scalar(select(func.count()).select_from(Student).where(*filters))
    rows = await session.scalars(
        select(Student)
        .where(*filters)
        .order_by(Student.created_at.desc(), Student.id)
        .offset(offset)
        .limit(limit)
    )
    return list(rows), int(total or 0)


async def get_student(session: AsyncSession, tenant_id: UUID, student_id: UUID) -> Student:
    student = await session.scalar(
        select(Student).where(Student.id == student_id, Student.tenant_id == tenant_id)
    )
    if student is None:
        raise AppError("RESOURCE_NOT_FOUND", "The requested resource was not found.", 404)
    return student


async def update_student(
    session: AsyncSession, tenant_id: UUID, student_id: UUID, payload: StudentUpdate
) -> Student:
    student = await get_student(session, tenant_id, student_id)
    values = payload.model_dump(exclude_unset=True)
    for field in (
        "full_name",
        "phone",
        "alternate_contact",
        "guardian_contact",
        "notes",
        "tags",
        "status",
    ):
        if field in values:
            value = values[field]
            setattr(student, field, _clean_optional(value) if isinstance(value, str) else value)
    if student.status == "archived" and student.archived_at is None:
        student.archived_at = datetime.now(UTC)
    elif student.status != "archived":
        student.archived_at = None
    await session.flush()
    return student


async def archive_student(session: AsyncSession, tenant_id: UUID, student_id: UUID) -> Student:
    student = await get_student(session, tenant_id, student_id)
    student.status = "archived"
    student.archived_at = datetime.now(UTC)
    await session.flush()
    return student


async def restore_student(session: AsyncSession, tenant_id: UUID, student_id: UUID) -> Student:
    student = await get_student(session, tenant_id, student_id)
    student.status = "active"
    student.archived_at = None
    await session.flush()
    return student


async def create_class(
    session: AsyncSession, tenant_id: UUID, payload: ClassCreate
) -> TeachingClass:
    teaching_class = TeachingClass(
        tenant_id=tenant_id,
        title=payload.title,
        subject=_clean_optional(payload.subject),
        description=_clean_optional(payload.description),
        location=_clean_optional(payload.location),
        mode=_clean_optional(payload.mode),
        start_date=payload.start_date,
        end_date=payload.end_date,
    )
    session.add(teaching_class)
    await session.flush()
    return teaching_class


async def list_classes(
    session: AsyncSession,
    tenant_id: UUID,
    limit: int,
    offset: int,
    status: str | None,
    search: str | None,
) -> tuple[list[TeachingClass], int]:
    filters = [TeachingClass.tenant_id == tenant_id]
    if status:
        filters.append(TeachingClass.status == status)
    else:
        filters.append(TeachingClass.status != "archived")
    if search:
        filters.append(TeachingClass.title.ilike(f"%{search.strip()}%"))
    total = await session.scalar(select(func.count()).select_from(TeachingClass).where(*filters))
    rows = await session.scalars(
        select(TeachingClass)
        .where(*filters)
        .order_by(TeachingClass.created_at.desc(), TeachingClass.id)
        .offset(offset)
        .limit(limit)
    )
    return list(rows), int(total or 0)


async def get_class(session: AsyncSession, tenant_id: UUID, class_id: UUID) -> TeachingClass:
    teaching_class = await session.scalar(
        select(TeachingClass).where(
            TeachingClass.id == class_id, TeachingClass.tenant_id == tenant_id
        )
    )
    if teaching_class is None:
        raise AppError("RESOURCE_NOT_FOUND", "The requested resource was not found.", 404)
    return teaching_class


async def update_class(
    session: AsyncSession, tenant_id: UUID, class_id: UUID, payload: ClassUpdate
) -> TeachingClass:
    teaching_class = await get_class(session, tenant_id, class_id)
    values = payload.model_dump(exclude_unset=True)
    for field in (
        "title",
        "subject",
        "description",
        "location",
        "mode",
        "start_date",
        "end_date",
        "status",
    ):
        if field in values:
            value = values[field]
            setattr(
                teaching_class,
                field,
                _clean_optional(value) if isinstance(value, str) else value,
            )
    _validate_date_range(teaching_class.start_date, teaching_class.end_date)
    await session.flush()
    return teaching_class


async def archive_class(session: AsyncSession, tenant_id: UUID, class_id: UUID) -> TeachingClass:
    teaching_class = await get_class(session, tenant_id, class_id)
    teaching_class.status = "archived"
    await session.flush()
    return teaching_class


async def restore_class(session: AsyncSession, tenant_id: UUID, class_id: UUID) -> TeachingClass:
    teaching_class = await get_class(session, tenant_id, class_id)
    teaching_class.status = "active"
    await session.flush()
    return teaching_class


async def create_enrollment(
    session: AsyncSession,
    tenant_id: UUID,
    class_id: UUID,
    payload: EnrollmentCreate,
) -> ClassEnrollment:
    await get_class(session, tenant_id, class_id)
    student = await get_student(session, tenant_id, payload.student_id)
    if student.status == "archived":
        raise AppError("RESOURCE_FORBIDDEN", "An archived student cannot be enrolled.", 403)
    existing = await session.scalar(
        select(ClassEnrollment).where(
            ClassEnrollment.tenant_id == tenant_id,
            ClassEnrollment.class_id == class_id,
            ClassEnrollment.status == "active",
        )
    )
    if existing is not None:
        raise AppError("CLASS_ALREADY_ENROLLED", "This class already has an active student.", 409)
    enrollment = ClassEnrollment(
        tenant_id=tenant_id,
        class_id=class_id,
        student_id=student.id,
        started_on=payload.started_on or date.today(),
    )
    session.add(enrollment)
    try:
        await session.flush()
    except IntegrityError as error:
        await session.rollback()
        raise AppError(
            "INVALID_RELATIONSHIP", "The enrollment could not be created.", 409
        ) from error
    return enrollment


async def list_enrollments(
    session: AsyncSession,
    tenant_id: UUID,
    class_id: UUID,
    limit: int,
    offset: int,
) -> tuple[list[ClassEnrollment], int]:
    await get_class(session, tenant_id, class_id)
    filters = [ClassEnrollment.tenant_id == tenant_id, ClassEnrollment.class_id == class_id]
    total = await session.scalar(select(func.count()).select_from(ClassEnrollment).where(*filters))
    rows = await session.scalars(
        select(ClassEnrollment)
        .where(*filters)
        .order_by(ClassEnrollment.created_at.desc(), ClassEnrollment.id)
        .offset(offset)
        .limit(limit)
    )
    return list(rows), int(total or 0)


async def end_enrollment(
    session: AsyncSession,
    tenant_id: UUID,
    class_id: UUID,
    enrollment_id: UUID,
) -> ClassEnrollment:
    await get_class(session, tenant_id, class_id)
    enrollment = await session.scalar(
        select(ClassEnrollment).where(
            ClassEnrollment.id == enrollment_id,
            ClassEnrollment.tenant_id == tenant_id,
            ClassEnrollment.class_id == class_id,
        )
    )
    if enrollment is None:
        raise AppError("RESOURCE_NOT_FOUND", "The requested resource was not found.", 404)
    if enrollment.started_on and enrollment.started_on > date.today():
        raise AppError("VALIDATION_ERROR", "The enrollment has not started yet.", 422)
    enrollment.status = "ended"
    enrollment.ended_on = date.today()
    await session.flush()
    return enrollment

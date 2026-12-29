from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from classco.core.dependencies import get_current_identity, get_db_session
from classco.modules.education.schemas import (
    ClassCreate,
    ClassPage,
    ClassResponse,
    ClassUpdate,
    EnrollmentCreate,
    EnrollmentPage,
    EnrollmentResponse,
    StudentCreate,
    StudentPage,
    StudentResponse,
    StudentUpdate,
)
from classco.modules.education.service import (
    archive_class,
    archive_student,
    create_class,
    create_enrollment,
    create_student,
    end_enrollment,
    get_class,
    get_student,
    list_classes,
    list_enrollments,
    list_students,
    require_mutation_csrf,
    restore_class,
    restore_student,
    update_class,
    update_student,
)
from classco.modules.identity.models import Membership, Tenant, UserAccount

router = APIRouter(tags=["education"])
Identity = tuple[UserAccount, Tenant, Membership]


def student_response(student: object) -> StudentResponse:
    return StudentResponse.model_validate(student)


def class_response(teaching_class: object) -> ClassResponse:
    return ClassResponse.model_validate(teaching_class)


def enrollment_response(enrollment: object) -> EnrollmentResponse:
    return EnrollmentResponse.model_validate(enrollment)


@router.post("/students", response_model=StudentResponse, status_code=status.HTTP_201_CREATED)
async def create_student_route(
    payload: StudentCreate,
    request: Request,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> StudentResponse:
    await require_mutation_csrf(request, session)
    student = await create_student(session, identity[1].id, payload)
    await session.commit()
    return student_response(student)


@router.get("/students", response_model=StudentPage)
async def list_students_route(
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    status_filter: str | None = Query(
        default=None, alias="status", pattern="^(active|paused|archived)$"
    ),
    search: str | None = Query(default=None, min_length=1, max_length=160),
) -> StudentPage:
    students, total = await list_students(
        session, identity[1].id, limit, offset, status_filter, search
    )
    return StudentPage(
        items=[student_response(student) for student in students],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/students/{student_id}", response_model=StudentResponse)
async def get_student_route(
    student_id: UUID,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> StudentResponse:
    return student_response(await get_student(session, identity[1].id, student_id))


@router.patch("/students/{student_id}", response_model=StudentResponse)
async def update_student_route(
    student_id: UUID,
    payload: StudentUpdate,
    request: Request,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> StudentResponse:
    await require_mutation_csrf(request, session)
    student = await update_student(session, identity[1].id, student_id, payload)
    await session.commit()
    return student_response(student)


@router.post("/students/{student_id}/archive", response_model=StudentResponse)
async def archive_student_route(
    student_id: UUID,
    request: Request,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> StudentResponse:
    await require_mutation_csrf(request, session)
    student = await archive_student(session, identity[1].id, student_id)
    await session.commit()
    return student_response(student)


@router.post("/students/{student_id}/restore", response_model=StudentResponse)
async def restore_student_route(
    student_id: UUID,
    request: Request,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> StudentResponse:
    await require_mutation_csrf(request, session)
    student = await restore_student(session, identity[1].id, student_id)
    await session.commit()
    return student_response(student)


@router.post("/classes", response_model=ClassResponse, status_code=status.HTTP_201_CREATED)
async def create_class_route(
    payload: ClassCreate,
    request: Request,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> ClassResponse:
    await require_mutation_csrf(request, session)
    teaching_class = await create_class(session, identity[1].id, payload)
    await session.commit()
    return class_response(teaching_class)


@router.get("/classes", response_model=ClassPage)
async def list_classes_route(
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    status_filter: str | None = Query(
        default=None, alias="status", pattern="^(active|paused|completed|archived)$"
    ),
    search: str | None = Query(default=None, min_length=1, max_length=160),
) -> ClassPage:
    classes, total = await list_classes(
        session, identity[1].id, limit, offset, status_filter, search
    )
    return ClassPage(
        items=[class_response(teaching_class) for teaching_class in classes],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/classes/{class_id}", response_model=ClassResponse)
async def get_class_route(
    class_id: UUID,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> ClassResponse:
    return class_response(await get_class(session, identity[1].id, class_id))


@router.patch("/classes/{class_id}", response_model=ClassResponse)
async def update_class_route(
    class_id: UUID,
    payload: ClassUpdate,
    request: Request,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> ClassResponse:
    await require_mutation_csrf(request, session)
    teaching_class = await update_class(session, identity[1].id, class_id, payload)
    await session.commit()
    return class_response(teaching_class)


@router.post("/classes/{class_id}/archive", response_model=ClassResponse)
async def archive_class_route(
    class_id: UUID,
    request: Request,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> ClassResponse:
    await require_mutation_csrf(request, session)
    teaching_class = await archive_class(session, identity[1].id, class_id)
    await session.commit()
    return class_response(teaching_class)


@router.post("/classes/{class_id}/restore", response_model=ClassResponse)
async def restore_class_route(
    class_id: UUID,
    request: Request,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> ClassResponse:
    await require_mutation_csrf(request, session)
    teaching_class = await restore_class(session, identity[1].id, class_id)
    await session.commit()
    return class_response(teaching_class)


@router.post(
    "/classes/{class_id}/enrollments",
    response_model=EnrollmentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_enrollment_route(
    class_id: UUID,
    payload: EnrollmentCreate,
    request: Request,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> EnrollmentResponse:
    await require_mutation_csrf(request, session)
    enrollment = await create_enrollment(session, identity[1].id, class_id, payload)
    await session.commit()
    return enrollment_response(enrollment)


@router.get("/classes/{class_id}/enrollments", response_model=EnrollmentPage)
async def list_enrollments_route(
    class_id: UUID,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> EnrollmentPage:
    enrollments, total = await list_enrollments(session, identity[1].id, class_id, limit, offset)
    return EnrollmentPage(
        items=[enrollment_response(enrollment) for enrollment in enrollments],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.delete(
    "/classes/{class_id}/enrollments/{enrollment_id}",
    response_model=None,
    status_code=status.HTTP_204_NO_CONTENT,
)
async def end_enrollment_route(
    class_id: UUID,
    enrollment_id: UUID,
    request: Request,
    response: Response,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> Response:
    await require_mutation_csrf(request, session)
    await end_enrollment(session, identity[1].id, class_id, enrollment_id)
    await session.commit()
    response.status_code = status.HTTP_204_NO_CONTENT
    return response

from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from classco.core.dependencies import get_current_identity, get_db_session
from classco.modules.identity.models import Membership, Tenant, UserAccount
from classco.modules.scheduling.models import RecurringSchedule
from classco.modules.scheduling.schemas import (
    ConflictResponse,
    DurationChangeRequest,
    ExceptionResponse,
    GenerateOccurrencesRequest,
    GenerateOccurrencesResponse,
    OccurrenceActionRequest,
    OccurrencePage,
    OccurrenceResponse,
    OneOffOccurrenceCreate,
    RescheduleOccurrenceRequest,
    ScheduleCreate,
    SchedulePage,
    ScheduleResponse,
    ScheduleSlotResponse,
    ScheduleVersionCreate,
    ScheduleVersionResponse,
)
from classco.modules.scheduling.service import (
    _get_occurrence,
    _get_schedule,
    cancel_occurrence,
    change_duration,
    create_one_off,
    create_schedule,
    create_schedule_version,
    find_conflicts,
    generate_occurrences,
    list_exceptions,
    list_occurrences,
    list_schedules,
    require_mutation_csrf,
    reschedule_occurrence,
    schedule_versions,
    set_schedule_status,
    skip_occurrence,
    version_slots,
)

router = APIRouter(tags=["scheduling"])
Identity = tuple[UserAccount, Tenant, Membership]


def occurrence_response(occurrence: object) -> OccurrenceResponse:
    return OccurrenceResponse.model_validate(occurrence)


async def schedule_response(
    session: AsyncSession, tenant_id: UUID, schedule: RecurringSchedule
) -> ScheduleResponse:
    versions = await schedule_versions(session, tenant_id, schedule.id)
    version_responses: list[ScheduleVersionResponse] = []
    for version in versions:
        slots = await version_slots(session, tenant_id, version.id)
        version_responses.append(
            ScheduleVersionResponse(
                id=version.id,
                version_number=version.version_number,
                effective_from=version.effective_from,
                effective_until=version.effective_until,
                slots=[ScheduleSlotResponse.model_validate(slot) for slot in slots],
                created_at=version.created_at,
            )
        )
    return ScheduleResponse(
        id=schedule.id,
        tenant_id=schedule.tenant_id,
        class_id=schedule.class_id,
        status=schedule.status,
        versions=version_responses,
        created_at=schedule.created_at,
        updated_at=schedule.updated_at,
    )


@router.post("/schedules", response_model=ScheduleResponse, status_code=status.HTTP_201_CREATED)
async def create_schedule_route(
    payload: ScheduleCreate,
    request: Request,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> ScheduleResponse:
    await require_mutation_csrf(request, session)
    schedule = await create_schedule(session, identity, payload)
    await session.commit()
    return await schedule_response(session, identity[1].id, schedule)


@router.get("/schedules", response_model=SchedulePage)
async def list_schedules_route(
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> SchedulePage:
    schedules, total = await list_schedules(session, identity[1].id, limit, offset)
    return SchedulePage(
        items=[await schedule_response(session, identity[1].id, item) for item in schedules],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/schedules/{schedule_id}", response_model=ScheduleResponse)
async def get_schedule_route(
    schedule_id: UUID,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> ScheduleResponse:
    return await schedule_response(
        session, identity[1].id, await _get_schedule(session, identity[1].id, schedule_id)
    )


@router.post(
    "/schedules/{schedule_id}/versions",
    response_model=ScheduleResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_schedule_version_route(
    schedule_id: UUID,
    payload: ScheduleVersionCreate,
    request: Request,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> ScheduleResponse:
    await require_mutation_csrf(request, session)
    schedule = await create_schedule_version(session, identity, schedule_id, payload)
    await session.commit()
    return await schedule_response(session, identity[1].id, schedule)


@router.post("/schedules/{schedule_id}/activate", response_model=ScheduleResponse)
async def activate_schedule_route(
    schedule_id: UUID,
    request: Request,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> ScheduleResponse:
    await require_mutation_csrf(request, session)
    schedule = await set_schedule_status(session, identity, schedule_id, "active")
    await session.commit()
    return await schedule_response(session, identity[1].id, schedule)


@router.post("/schedules/{schedule_id}/deactivate", response_model=ScheduleResponse)
async def deactivate_schedule_route(
    schedule_id: UUID,
    request: Request,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> ScheduleResponse:
    await require_mutation_csrf(request, session)
    schedule = await set_schedule_status(session, identity, schedule_id, "inactive")
    await session.commit()
    return await schedule_response(session, identity[1].id, schedule)


@router.post(
    "/schedules/{schedule_id}/generate",
    response_model=GenerateOccurrencesResponse,
)
async def generate_occurrences_route(
    schedule_id: UUID,
    payload: GenerateOccurrencesRequest,
    request: Request,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> GenerateOccurrencesResponse:
    await require_mutation_csrf(request, session)
    items, generated, existing = await generate_occurrences(session, identity, schedule_id, payload)
    await session.commit()
    return GenerateOccurrencesResponse(
        items=[occurrence_response(item) for item in items], generated=generated, existing=existing
    )


@router.post(
    "/occurrences/one-off",
    response_model=OccurrenceResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_one_off_route(
    payload: OneOffOccurrenceCreate,
    request: Request,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> OccurrenceResponse:
    await require_mutation_csrf(request, session)
    occurrence = await create_one_off(session, identity, payload)
    await session.commit()
    return occurrence_response(occurrence)


@router.get("/occurrences", response_model=OccurrencePage)
async def list_occurrences_route(
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    from_date: date | None = None,
    to_date: date | None = None,
    status_filter: str | None = Query(
        default=None, alias="status", pattern="^(scheduled|rescheduled|cancelled)$"
    ),
    class_id: UUID | None = None,
) -> OccurrencePage:
    occurrences, total = await list_occurrences(
        session, identity[1].id, limit, offset, from_date, to_date, status_filter, class_id
    )
    return OccurrencePage(
        items=[occurrence_response(item) for item in occurrences],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/occurrences/{occurrence_id}", response_model=OccurrenceResponse)
async def get_occurrence_route(
    occurrence_id: UUID,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> OccurrenceResponse:
    return occurrence_response(await _get_occurrence(session, identity[1].id, occurrence_id))


@router.get("/occurrences/{occurrence_id}/conflicts", response_model=list[ConflictResponse])
async def occurrence_conflicts_route(
    occurrence_id: UUID,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> list[ConflictResponse]:
    return [
        ConflictResponse(**item)
        for item in await find_conflicts(session, identity[1].id, occurrence_id)
    ]


@router.get("/occurrences/{occurrence_id}/exceptions", response_model=list[ExceptionResponse])
async def occurrence_exceptions_route(
    occurrence_id: UUID,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> list[ExceptionResponse]:
    return [
        ExceptionResponse.model_validate(item)
        for item in await list_exceptions(session, identity[1].id, occurrence_id)
    ]


@router.post("/occurrences/{occurrence_id}/skip", response_model=OccurrenceResponse)
async def skip_occurrence_route(
    occurrence_id: UUID,
    payload: OccurrenceActionRequest,
    request: Request,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> OccurrenceResponse:
    await require_mutation_csrf(request, session)
    occurrence = await skip_occurrence(session, identity, occurrence_id, payload)
    await session.commit()
    return occurrence_response(occurrence)


@router.post("/occurrences/{occurrence_id}/cancel", response_model=OccurrenceResponse)
async def cancel_occurrence_route(
    occurrence_id: UUID,
    payload: OccurrenceActionRequest,
    request: Request,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> OccurrenceResponse:
    await require_mutation_csrf(request, session)
    occurrence = await cancel_occurrence(session, identity, occurrence_id, payload)
    await session.commit()
    return occurrence_response(occurrence)


@router.post("/occurrences/{occurrence_id}/reschedule", response_model=OccurrenceResponse)
async def reschedule_occurrence_route(
    occurrence_id: UUID,
    payload: RescheduleOccurrenceRequest,
    request: Request,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> OccurrenceResponse:
    await require_mutation_csrf(request, session)
    occurrence = await reschedule_occurrence(session, identity, occurrence_id, payload)
    await session.commit()
    return occurrence_response(occurrence)


@router.post("/occurrences/{occurrence_id}/duration", response_model=OccurrenceResponse)
async def change_duration_route(
    occurrence_id: UUID,
    payload: DurationChangeRequest,
    request: Request,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> OccurrenceResponse:
    await require_mutation_csrf(request, session)
    occurrence = await change_duration(session, identity, occurrence_id, payload)
    await session.commit()
    return occurrence_response(occurrence)

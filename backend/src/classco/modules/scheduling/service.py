from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from classco.core.errors import AppError
from classco.modules.education.models import ClassEnrollment, TeachingClass
from classco.modules.identity.models import AuthSession, Membership, Tenant, UserAccount
from classco.modules.identity.service import get_session_for_request, verify_csrf
from classco.modules.scheduling.models import (
    RecurringSchedule,
    ScheduledOccurrence,
    ScheduleException,
    ScheduleSlot,
    ScheduleVersion,
)
from classco.modules.scheduling.schemas import (
    DurationChangeRequest,
    GenerateOccurrencesRequest,
    OccurrenceActionRequest,
    OneOffOccurrenceCreate,
    RescheduleOccurrenceRequest,
    ScheduleCreate,
    ScheduleSlotInput,
    ScheduleVersionCreate,
)

Identity = tuple[UserAccount, Tenant, Membership]


def _lock_key(tenant_id: UUID) -> int:
    return (tenant_id.int ^ (tenant_id.int >> 64)) & ((1 << 63) - 1)


async def lock_tenant(session: AsyncSession, tenant_id: UUID) -> None:
    await session.execute(select(func.pg_advisory_xact_lock(_lock_key(tenant_id))))


async def require_mutation_csrf(request: Any, session: AsyncSession) -> None:
    auth_session: AuthSession | None = await get_session_for_request(request, session)
    verify_csrf(request, request.headers.get("X-CSRF-Token"), auth_session)


def _intervals_overlap(
    start: datetime, end: datetime, other_start: datetime, other_end: datetime
) -> bool:
    return start < other_end and other_start < end


def _resolve_local_start(
    local_date: date, local_time: time, timezone: str
) -> tuple[datetime, time, dict[str, Any]]:
    zone = ZoneInfo(timezone)
    naive = datetime.combine(local_date, local_time)
    candidates = [naive.replace(tzinfo=zone, fold=fold).astimezone(UTC) for fold in (0, 1)]
    round_trips = [candidate.astimezone(zone).replace(tzinfo=None) for candidate in candidates]
    valid = [index for index, value in enumerate(round_trips) if value == naive]

    if len(valid) == 2:
        chosen_index = min(valid, key=lambda index: candidates[index])
        chosen = candidates[chosen_index]
        policy = "ambiguous_first_chronological" if candidates[0] != candidates[1] else "normal"
        return (
            chosen,
            chosen.astimezone(zone).time().replace(tzinfo=None),
            {
                "policy": policy,
                "configured_local": naive.isoformat(),
                "resolved_local": chosen.astimezone(zone).replace(tzinfo=None).isoformat(),
                "timezone": timezone,
                "fold": chosen_index,
                "offset_seconds": int(
                    (chosen.astimezone(zone).utcoffset() or timedelta()).total_seconds()
                ),
            },
        )

    if len(valid) == 1:
        chosen = candidates[valid[0]]
        return (
            chosen,
            chosen.astimezone(zone).time().replace(tzinfo=None),
            {
                "policy": "normal",
                "configured_local": naive.isoformat(),
                "resolved_local": chosen.astimezone(zone).replace(tzinfo=None).isoformat(),
                "timezone": timezone,
                "fold": valid[0],
                "offset_seconds": int(
                    (chosen.astimezone(zone).utcoffset() or timedelta()).total_seconds()
                ),
            },
        )

    gap = abs((candidates[1] - candidates[0]).total_seconds())
    shifted_naive = naive + timedelta(seconds=gap)
    shifted_candidates = [
        shifted_naive.replace(tzinfo=zone, fold=fold).astimezone(UTC) for fold in (0, 1)
    ]
    chosen = min(shifted_candidates)
    resolved_local = chosen.astimezone(zone).replace(tzinfo=None)
    return (
        chosen,
        resolved_local.time(),
        {
            "policy": "shift_forward_by_dst_gap",
            "configured_local": naive.isoformat(),
            "resolved_local": resolved_local.isoformat(),
            "timezone": timezone,
            "fold": 0 if chosen == shifted_candidates[0] else 1,
            "gap_seconds": int(gap),
            "offset_seconds": int(
                (resolved_local.replace(tzinfo=zone).utcoffset() or timedelta()).total_seconds()
            ),
        },
    )


def _validate_local_duration(local_start_time: time, duration_minutes: int) -> None:
    start_minutes = local_start_time.hour * 60 + local_start_time.minute
    if duration_minutes <= 0 or start_minutes + duration_minutes >= 1440:
        raise AppError(
            "VALIDATION_ERROR",
            "Sessions must have a positive duration and finish on the same local calendar day.",
            422,
        )


def _make_planned_times(
    local_date: date, local_start_time: time, duration_minutes: int, timezone: str
) -> tuple[datetime, datetime, time, dict[str, Any]]:
    _validate_local_duration(local_start_time, duration_minutes)
    start, resolved_local_time, metadata = _resolve_local_start(
        local_date, local_start_time, timezone
    )
    end = start + timedelta(minutes=duration_minutes)
    return start, end, resolved_local_time, metadata


async def _get_class(session: AsyncSession, tenant_id: UUID, class_id: UUID) -> TeachingClass:
    teaching_class = await session.scalar(
        select(TeachingClass).where(
            TeachingClass.tenant_id == tenant_id, TeachingClass.id == class_id
        )
    )
    if teaching_class is None:
        raise AppError("RESOURCE_NOT_FOUND", "The requested resource was not found.", 404)
    if teaching_class.status == "archived":
        raise AppError("RESOURCE_FORBIDDEN", "The class is archived.", 403)
    return teaching_class


async def _get_schedule(
    session: AsyncSession, tenant_id: UUID, schedule_id: UUID
) -> RecurringSchedule:
    schedule = await session.scalar(
        select(RecurringSchedule).where(
            RecurringSchedule.tenant_id == tenant_id, RecurringSchedule.id == schedule_id
        )
    )
    if schedule is None:
        raise AppError("RESOURCE_NOT_FOUND", "The requested resource was not found.", 404)
    return schedule


async def _get_occurrence(
    session: AsyncSession, tenant_id: UUID, occurrence_id: UUID
) -> ScheduledOccurrence:
    occurrence = await session.scalar(
        select(ScheduledOccurrence).where(
            ScheduledOccurrence.tenant_id == tenant_id,
            ScheduledOccurrence.id == occurrence_id,
        )
    )
    if occurrence is None:
        raise AppError("RESOURCE_NOT_FOUND", "The requested resource was not found.", 404)
    return occurrence


async def _assert_version_dates(
    session: AsyncSession,
    tenant_id: UUID,
    schedule_id: UUID,
    effective_from: date,
    effective_until: date | None,
) -> None:
    versions = list(
        await session.scalars(
            select(ScheduleVersion).where(
                ScheduleVersion.tenant_id == tenant_id, ScheduleVersion.schedule_id == schedule_id
            )
        )
    )
    for version in versions:
        if version.effective_from == effective_from:
            raise AppError(
                "SCHEDULE_VERSION_OVERLAP",
                "The schedule version dates overlap an existing version.",
                409,
            )
        if version.effective_from < effective_from:
            if version.effective_until is not None and effective_from < version.effective_until:
                raise AppError(
                    "SCHEDULE_VERSION_OVERLAP",
                    "The schedule version dates overlap an existing version.",
                    409,
                )
        elif effective_until is None or version.effective_from < effective_until:
            raise AppError(
                "SCHEDULE_VERSION_OVERLAP",
                "The schedule version dates overlap an existing version.",
                409,
            )

async def _create_slots(
    session: AsyncSession,
    tenant_id: UUID,
    version_id: UUID,
    slots: list[ScheduleSlotInput],
) -> list[ScheduleSlot]:
    models = [
        ScheduleSlot(
            tenant_id=tenant_id,
            schedule_version_id=version_id,
            weekday=slot.weekday,
            local_start_time=slot.local_start_time,
            duration_minutes=slot.duration_minutes or 0,
            timezone=slot.timezone,
        )
        for slot in slots
    ]
    session.add_all(models)
    await session.flush()
    return models


async def create_schedule(
    session: AsyncSession, identity: Identity, payload: ScheduleCreate
) -> RecurringSchedule:
    tenant_id = identity[1].id
    await lock_tenant(session, tenant_id)
    await _get_class(session, tenant_id, payload.class_id)
    schedule = RecurringSchedule(
        tenant_id=tenant_id,
        class_id=payload.class_id,
        created_by_user_id=identity[0].id,
    )
    session.add(schedule)
    await session.flush()
    version = ScheduleVersion(
        tenant_id=tenant_id,
        schedule_id=schedule.id,
        version_number=1,
        effective_from=payload.effective_from,
        effective_until=payload.effective_until,
        created_by_user_id=identity[0].id,
    )
    session.add(version)
    await session.flush()
    await _create_slots(session, tenant_id, version.id, payload.slots)
    return schedule


async def create_schedule_version(
    session: AsyncSession,
    identity: Identity,
    schedule_id: UUID,
    payload: ScheduleVersionCreate,
) -> RecurringSchedule:
    tenant_id = identity[1].id
    await lock_tenant(session, tenant_id)
    schedule = await _get_schedule(session, tenant_id, schedule_id)
    await _get_class(session, tenant_id, schedule.class_id)
    await _assert_version_dates(
        session, tenant_id, schedule_id, payload.effective_from, payload.effective_until
    )
    current = await session.scalar(
        select(func.max(ScheduleVersion.version_number)).where(
            ScheduleVersion.tenant_id == tenant_id, ScheduleVersion.schedule_id == schedule_id
        )
    )
    version = ScheduleVersion(
        tenant_id=tenant_id,
        schedule_id=schedule_id,
        version_number=int(current or 0) + 1,
        effective_from=payload.effective_from,
        effective_until=payload.effective_until,
        created_by_user_id=identity[0].id,
    )
    session.add(version)
    await session.flush()
    await _create_slots(session, tenant_id, version.id, payload.slots)
    return schedule


async def set_schedule_status(
    session: AsyncSession,
    identity: Identity,
    schedule_id: UUID,
    status: str,
) -> RecurringSchedule:
    tenant_id = identity[1].id
    await lock_tenant(session, tenant_id)
    schedule = await _get_schedule(session, tenant_id, schedule_id)
    schedule.status = status
    return schedule


async def list_schedules(
    session: AsyncSession, tenant_id: UUID, limit: int, offset: int
) -> tuple[list[RecurringSchedule], int]:
    total = await session.scalar(
        select(func.count())
        .select_from(RecurringSchedule)
        .where(RecurringSchedule.tenant_id == tenant_id)
    )
    rows = await session.scalars(
        select(RecurringSchedule)
        .where(RecurringSchedule.tenant_id == tenant_id)
        .order_by(RecurringSchedule.created_at.desc(), RecurringSchedule.id)
        .offset(offset)
        .limit(limit)
    )
    return list(rows), int(total or 0)


async def schedule_versions(
    session: AsyncSession, tenant_id: UUID, schedule_id: UUID
) -> list[ScheduleVersion]:
    await _get_schedule(session, tenant_id, schedule_id)
    rows = await session.scalars(
        select(ScheduleVersion)
        .where(ScheduleVersion.tenant_id == tenant_id, ScheduleVersion.schedule_id == schedule_id)
        .order_by(ScheduleVersion.version_number)
    )
    return list(rows)


async def version_slots(
    session: AsyncSession, tenant_id: UUID, version_id: UUID
) -> list[ScheduleSlot]:
    rows = await session.scalars(
        select(ScheduleSlot).where(
            ScheduleSlot.tenant_id == tenant_id, ScheduleSlot.schedule_version_id == version_id
        )
    )
    return list(rows)


async def _find_conflicts(
    session: AsyncSession,
    tenant_id: UUID,
    class_id: UUID,
    start: datetime,
    end: datetime,
    occurrence_date: date | None,
    exclude_occurrence_id: UUID | None = None,
) -> list[dict[str, Any]]:
    filters = [
        ScheduledOccurrence.tenant_id == tenant_id,
        ScheduledOccurrence.status == "scheduled",
        ScheduledOccurrence.planned_start_at < end,
        ScheduledOccurrence.planned_end_at > start,
    ]
    if exclude_occurrence_id is not None:
        filters.append(ScheduledOccurrence.id != exclude_occurrence_id)
    rows = list(await session.scalars(select(ScheduledOccurrence).where(*filters)))
    target_student = None
    if occurrence_date is not None:
        target_student = await session.scalar(
            select(ClassEnrollment.student_id).where(
            ClassEnrollment.tenant_id == tenant_id,
            ClassEnrollment.class_id == class_id,
            ClassEnrollment.status == "active",
                or_(
                    ClassEnrollment.started_on.is_(None),
                    ClassEnrollment.started_on <= occurrence_date,
                ),
                or_(
                    ClassEnrollment.ended_on.is_(None),
                    ClassEnrollment.ended_on >= occurrence_date,
                ),
            )
        )
    conflicts: list[dict[str, Any]] = []
    for row in rows:
        conflicts.append(
            {
                "occurrence_id": row.id,
                "resource_type": "teacher",
                "class_id": row.class_id,
                "planned_start_at": row.planned_start_at,
                "planned_end_at": row.planned_end_at,
                "status": row.status,
            }
        )
        if row.class_id == class_id:
            conflicts.append(
                {
                    "occurrence_id": row.id,
                    "resource_type": "class",
                    "class_id": row.class_id,
                    "planned_start_at": row.planned_start_at,
                    "planned_end_at": row.planned_end_at,
                    "status": row.status,
                }
            )
        if target_student is not None and row.local_occurrence_date is not None:
            other_student = await session.scalar(
                select(ClassEnrollment.student_id).where(
                    ClassEnrollment.tenant_id == tenant_id,
                    ClassEnrollment.class_id == row.class_id,
                    ClassEnrollment.status == "active",
                    or_(
                        ClassEnrollment.started_on.is_(None),
                        ClassEnrollment.started_on <= row.local_occurrence_date,
                    ),
                    or_(
                        ClassEnrollment.ended_on.is_(None),
                        ClassEnrollment.ended_on >= row.local_occurrence_date,
                    ),
                )
            )
            if other_student == target_student:
                conflicts.append(
                    {
                        "occurrence_id": row.id,
                        "resource_type": "student",
                        "class_id": row.class_id,
                        "planned_start_at": row.planned_start_at,
                        "planned_end_at": row.planned_end_at,
                        "status": row.status,
                    }
                )
    return conflicts


async def find_conflicts(
    session: AsyncSession, tenant_id: UUID, occurrence_id: UUID
) -> list[dict[str, Any]]:
    occurrence = await _get_occurrence(session, tenant_id, occurrence_id)
    return await _find_conflicts(
        session,
        tenant_id,
        occurrence.class_id,
        occurrence.planned_start_at,
        occurrence.planned_end_at,
        occurrence.local_occurrence_date,
        occurrence.id,
    )


async def _ensure_conflict_confirmation(
    session: AsyncSession,
    tenant_id: UUID,
    class_id: UUID,
    start: datetime,
    end: datetime,
    occurrence_date: date | None,
    confirm_conflict: bool,
    exclude_occurrence_id: UUID | None = None,
) -> list[dict[str, Any]]:
    conflicts = await _find_conflicts(
        session, tenant_id, class_id, start, end, occurrence_date, exclude_occurrence_id
    )
    if conflicts and not confirm_conflict:
        raise AppError(
            "SCHEDULE_CONFLICT",
            "The requested time overlaps an active scheduled occurrence.",
            409,
            fields=[
                {
                    "field": "planned_start_at",
                    "message": (
                        f"{item['resource_type']} conflict with occurrence {item['occurrence_id']}"
                    ),
                }
                for item in conflicts
            ],
        )
    return conflicts


def _occurrence_response_values(occurrence: ScheduledOccurrence) -> dict[str, Any]:
    return {
        "id": occurrence.id,
        "tenant_id": occurrence.tenant_id,
        "class_id": occurrence.class_id,
        "schedule_version_id": occurrence.schedule_version_id,
        "schedule_slot_id": occurrence.schedule_slot_id,
        "source_occurrence_id": occurrence.source_occurrence_id,
        "source_type": occurrence.source_type,
        "local_occurrence_date": occurrence.local_occurrence_date,
        "recurrence_sequence": occurrence.recurrence_sequence,
        "configured_local_start_time": occurrence.configured_local_start_time,
        "resolved_local_start_time": occurrence.resolved_local_start_time,
        "timezone": occurrence.timezone,
        "timezone_resolution": occurrence.timezone_resolution,
        "planned_start_at": occurrence.planned_start_at,
        "planned_end_at": occurrence.planned_end_at,
        "original_planned_start_at": occurrence.original_planned_start_at,
        "original_planned_end_at": occurrence.original_planned_end_at,
        "status": occurrence.status,
        "created_at": occurrence.created_at,
        "updated_at": occurrence.updated_at,
    }


async def _record_exception(
    session: AsyncSession,
    tenant_id: UUID,
    actor_user_id: UUID,
    occurrence: ScheduledOccurrence,
    exception_type: str,
    reason: str | None,
    replacement_occurrence_id: UUID | None = None,
    metadata: dict[str, Any] | None = None,
) -> ScheduleException:
    exception = ScheduleException(
        tenant_id=tenant_id,
        occurrence_id=occurrence.id,
        replacement_occurrence_id=replacement_occurrence_id,
        exception_type=exception_type,
        reason=reason,
        exception_metadata=metadata or {},
        original_planned_start_at=occurrence.planned_start_at,
        original_planned_end_at=occurrence.planned_end_at,
        actor_user_id=actor_user_id,
    )
    session.add(exception)
    await session.flush()
    return exception


async def _create_replacement(
    session: AsyncSession,
    identity: Identity,
    original: ScheduledOccurrence,
    local_date: date,
    local_start_time: time,
    duration_minutes: int,
    timezone: str,
    source_type: str = "replacement",
) -> tuple[ScheduledOccurrence, dict[str, Any]]:
    start, end, resolved_time, resolution = _make_planned_times(
        local_date, local_start_time, duration_minutes, timezone
    )
    replacement = ScheduledOccurrence(
        tenant_id=identity[1].id,
        class_id=original.class_id,
        source_occurrence_id=original.id,
        source_type=source_type,
        local_occurrence_date=local_date,
        configured_local_start_time=local_start_time,
        resolved_local_start_time=resolved_time,
        timezone=timezone,
        timezone_resolution=resolution,
        planned_start_at=start,
        planned_end_at=end,
        original_planned_start_at=start,
        original_planned_end_at=end,
        created_by_user_id=identity[0].id,
    )
    session.add(replacement)
    await session.flush()
    return replacement, resolution


async def generate_occurrences(
    session: AsyncSession,
    identity: Identity,
    schedule_id: UUID,
    payload: GenerateOccurrencesRequest,
) -> tuple[list[ScheduledOccurrence], int, int]:
    tenant_id = identity[1].id
    await lock_tenant(session, tenant_id)
    schedule = await _get_schedule(session, tenant_id, schedule_id)
    if schedule.status != "active":
        raise AppError("SCHEDULE_INACTIVE", "The schedule is inactive.", 409)
    versions = await schedule_versions(session, tenant_id, schedule_id)
    items: list[ScheduledOccurrence] = []
    generated = 0
    existing_count = 0
    current = payload.from_date
    while current <= payload.to_date:
        applicable_versions = [
            version
            for version in versions
            if current >= version.effective_from
            and (version.effective_until is None or current < version.effective_until)
        ]
        if applicable_versions:
            version = max(applicable_versions, key=lambda item: item.effective_from)
            slots = await version_slots(session, tenant_id, version.id)
            for slot in slots:
                if slot.weekday != current.isoweekday():
                    continue
                start, end, resolved_time, resolution = _make_planned_times(
                    current, slot.local_start_time, slot.duration_minutes, slot.timezone
                )
                existing = await session.scalar(
                    select(ScheduledOccurrence).where(
                        ScheduledOccurrence.tenant_id == tenant_id,
                        ScheduledOccurrence.schedule_version_id == version.id,
                        ScheduledOccurrence.schedule_slot_id == slot.id,
                        ScheduledOccurrence.local_occurrence_date == current,
                        ScheduledOccurrence.recurrence_sequence == 1,
                    )
                )
                if existing is not None:
                    items.append(existing)
                    existing_count += 1
                    continue
                conflicts = await _ensure_conflict_confirmation(
                    session,
                    tenant_id,
                    schedule.class_id,
                    start,
                    end,
                    current,
                    payload.confirm_conflict,
                )
                occurrence = ScheduledOccurrence(
                    tenant_id=tenant_id,
                    class_id=schedule.class_id,
                    schedule_version_id=version.id,
                    schedule_slot_id=slot.id,
                    source_type="recurring",
                    local_occurrence_date=current,
                    recurrence_sequence=1,
                    configured_local_start_time=slot.local_start_time,
                    resolved_local_start_time=resolved_time,
                    timezone=slot.timezone,
                    timezone_resolution=resolution,
                    planned_start_at=start,
                    planned_end_at=end,
                    original_planned_start_at=start,
                    original_planned_end_at=end,
                    created_by_user_id=identity[0].id,
                )
                session.add(occurrence)
                await session.flush()
                if conflicts:
                    await _record_exception(
                        session,
                        tenant_id,
                        identity[0].id,
                        occurrence,
                        "conflict_override",
                        "Teacher confirmed the scheduling overlap.",
                        metadata={"conflicts": [str(item["occurrence_id"]) for item in conflicts]},
                    )
                items.append(occurrence)
                generated += 1
        current += timedelta(days=1)
    return items, generated, existing_count


async def create_one_off(
    session: AsyncSession, identity: Identity, payload: OneOffOccurrenceCreate
) -> ScheduledOccurrence:
    tenant_id = identity[1].id
    await lock_tenant(session, tenant_id)
    await _get_class(session, tenant_id, payload.class_id)
    start, end, resolved_time, resolution = _make_planned_times(
        payload.local_date,
        payload.local_start_time,
        payload.duration_minutes or 0,
        payload.timezone,
    )
    conflicts = await _ensure_conflict_confirmation(
        session,
        tenant_id,
        payload.class_id,
        start,
        end,
        payload.local_date,
        payload.confirm_conflict,
    )
    occurrence = ScheduledOccurrence(
        tenant_id=tenant_id,
        class_id=payload.class_id,
        source_type="one_off",
        local_occurrence_date=payload.local_date,
        configured_local_start_time=payload.local_start_time,
        resolved_local_start_time=resolved_time,
        timezone=payload.timezone,
        timezone_resolution=resolution,
        planned_start_at=start,
        planned_end_at=end,
        original_planned_start_at=start,
        original_planned_end_at=end,
        created_by_user_id=identity[0].id,
    )
    session.add(occurrence)
    await session.flush()
    if conflicts:
        await _record_exception(
            session,
            tenant_id,
            identity[0].id,
            occurrence,
            "conflict_override",
            payload.reason,
            metadata={"conflicts": [str(item["occurrence_id"]) for item in conflicts]},
        )
    return occurrence


async def list_occurrences(
    session: AsyncSession,
    tenant_id: UUID,
    limit: int,
    offset: int,
    from_date: date | None,
    to_date: date | None,
    status: str | None,
    class_id: UUID | None,
) -> tuple[list[ScheduledOccurrence], int]:
    filters: list[Any] = [ScheduledOccurrence.tenant_id == tenant_id]
    if from_date is not None:
        filters.append(
            ScheduledOccurrence.planned_start_at >= datetime.combine(from_date, time.min, UTC)
        )
    if to_date is not None:
        filters.append(
            ScheduledOccurrence.planned_start_at
            < datetime.combine(to_date + timedelta(days=1), time.min, UTC)
        )
    if status:
        filters.append(ScheduledOccurrence.status == status)
    if class_id:
        filters.append(ScheduledOccurrence.class_id == class_id)
    total = await session.scalar(
        select(func.count()).select_from(ScheduledOccurrence).where(*filters)
    )
    rows = await session.scalars(
        select(ScheduledOccurrence)
        .where(*filters)
        .order_by(ScheduledOccurrence.planned_start_at, ScheduledOccurrence.id)
        .offset(offset)
        .limit(limit)
    )
    return list(rows), int(total or 0)


async def skip_occurrence(
    session: AsyncSession, identity: Identity, occurrence_id: UUID, payload: OccurrenceActionRequest
) -> ScheduledOccurrence:
    tenant_id = identity[1].id
    await lock_tenant(session, tenant_id)
    occurrence = await _get_occurrence(session, tenant_id, occurrence_id)
    if occurrence.status != "scheduled":
        raise AppError("INVALID_LIFECYCLE", "Only scheduled occurrences can be skipped.", 409)
    occurrence.status = "cancelled"
    await _record_exception(session, tenant_id, identity[0].id, occurrence, "skip", payload.reason)
    return occurrence


async def cancel_occurrence(
    session: AsyncSession, identity: Identity, occurrence_id: UUID, payload: OccurrenceActionRequest
) -> ScheduledOccurrence:
    tenant_id = identity[1].id
    await lock_tenant(session, tenant_id)
    occurrence = await _get_occurrence(session, tenant_id, occurrence_id)
    if occurrence.status != "scheduled":
        raise AppError("INVALID_LIFECYCLE", "Only scheduled occurrences can be cancelled.", 409)
    occurrence.status = "cancelled"
    await _record_exception(
        session, tenant_id, identity[0].id, occurrence, "cancel", payload.reason
    )
    return occurrence


async def reschedule_occurrence(
    session: AsyncSession,
    identity: Identity,
    occurrence_id: UUID,
    payload: RescheduleOccurrenceRequest,
) -> ScheduledOccurrence:
    tenant_id = identity[1].id
    await lock_tenant(session, tenant_id)
    original = await _get_occurrence(session, tenant_id, occurrence_id)
    if original.status != "scheduled":
        raise AppError("INVALID_LIFECYCLE", "Only scheduled occurrences can be rescheduled.", 409)
    start, end, _, _ = _make_planned_times(
        payload.local_date,
        payload.local_start_time,
        payload.duration_minutes or 0,
        payload.timezone,
    )
    conflicts = await _ensure_conflict_confirmation(
        session,
        tenant_id,
        original.class_id,
        start,
        end,
        payload.local_date,
        payload.confirm_conflict,
        original.id,
    )
    replacement, resolution = await _create_replacement(
        session,
        identity,
        original,
        payload.local_date,
        payload.local_start_time,
        payload.duration_minutes or 0,
        payload.timezone,
    )
    original.status = "rescheduled"
    await _record_exception(
        session,
        tenant_id,
        identity[0].id,
        original,
        "reschedule",
        payload.reason,
        replacement.id,
        metadata={"resolution": resolution},
    )
    if conflicts:
        await _record_exception(
            session,
            tenant_id,
            identity[0].id,
            replacement,
            "conflict_override",
            payload.reason,
            metadata={"conflicts": [str(item["occurrence_id"]) for item in conflicts]},
        )
    return replacement


async def change_duration(
    session: AsyncSession,
    identity: Identity,
    occurrence_id: UUID,
    payload: DurationChangeRequest,
) -> ScheduledOccurrence:
    tenant_id = identity[1].id
    await lock_tenant(session, tenant_id)
    original = await _get_occurrence(session, tenant_id, occurrence_id)
    if original.status != "scheduled":
        raise AppError("INVALID_LIFECYCLE", "Only scheduled occurrences can change duration.", 409)
    local_date = original.local_occurrence_date
    local_time = original.configured_local_start_time or original.resolved_local_start_time
    if local_date is None or local_time is None:
        raise AppError(
            "VALIDATION_ERROR", "The occurrence has no local recurrence information.", 422
        )
    _validate_local_duration(local_time, payload.duration_minutes)
    start, end, _, _ = _make_planned_times(
        local_date, local_time, payload.duration_minutes, original.timezone
    )
    conflicts = await _ensure_conflict_confirmation(
        session,
        tenant_id,
        original.class_id,
        start,
        end,
        local_date,
        payload.confirm_conflict,
        original.id,
    )
    replacement, resolution = await _create_replacement(
        session,
        identity,
        original,
        local_date,
        local_time,
        payload.duration_minutes,
        original.timezone,
    )
    original.status = "rescheduled"
    exception_type = "shorten" if end < original.planned_end_at else "extend"
    await _record_exception(
        session,
        tenant_id,
        identity[0].id,
        original,
        exception_type,
        payload.reason,
        replacement.id,
        metadata={"resolution": resolution},
    )
    if conflicts:
        await _record_exception(
            session,
            tenant_id,
            identity[0].id,
            replacement,
            "conflict_override",
            payload.reason,
            metadata={"conflicts": [str(item["occurrence_id"]) for item in conflicts]},
        )
    return replacement


async def list_exceptions(
    session: AsyncSession, tenant_id: UUID, occurrence_id: UUID
) -> list[ScheduleException]:
    await _get_occurrence(session, tenant_id, occurrence_id)
    rows = await session.scalars(
        select(ScheduleException)
        .where(
            ScheduleException.tenant_id == tenant_id,
            ScheduleException.occurrence_id == occurrence_id,
        )
        .order_by(ScheduleException.created_at, ScheduleException.id)
    )
    return list(rows)

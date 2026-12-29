from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, time
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from classco.modules.identity.models import Membership, Tenant, UserAccount
from classco.modules.scheduling.models import ScheduledOccurrence
from classco.modules.scheduling.schemas import (
    GenerateOccurrencesRequest,
    OneOffOccurrenceCreate,
    RescheduleOccurrenceRequest,
)
from classco.modules.scheduling.service import (
    Identity,
    _find_conflicts,
    create_one_off,
    generate_occurrences,
    reschedule_occurrence,
)


def register(client: TestClient, suffix: str) -> dict:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"scheduling-{suffix}@example.com",
            "password": "correct horse battery staple",
            "display_name": f"Teacher {suffix}",
            "tenant_name": f"Tenant {suffix}",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def csrf_headers(client: TestClient) -> dict[str, str]:
    token = client.cookies.get("classco_csrf")
    assert token is not None
    return {"X-CSRF-Token": token}


def create_student(client: TestClient, name: str) -> dict:
    response = client.post(
        "/api/v1/students",
        headers=csrf_headers(client),
        json={"full_name": name},
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_class(client: TestClient, title: str) -> dict:
    response = client.post(
        "/api/v1/classes",
        headers=csrf_headers(client),
        json={"title": title, "start_date": "2026-01-01"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def enroll(client: TestClient, class_id: str, student_id: str) -> dict:
    response = client.post(
        f"/api/v1/classes/{class_id}/enrollments",
        headers=csrf_headers(client),
        json={"student_id": student_id},
    )
    assert response.status_code == 201, response.text
    return response.json()


def schedule_payload(
    class_id: str,
    effective_from: str,
    weekday: int,
    local_start_time: str,
    duration_minutes: int = 60,
    timezone: str = "UTC",
) -> dict:
    return {
        "class_id": class_id,
        "effective_from": effective_from,
        "slots": [
            {
                "weekday": weekday,
                "local_start_time": local_start_time,
                "duration_minutes": duration_minutes,
                "timezone": timezone,
            }
        ],
    }


def create_schedule(client: TestClient, payload: dict) -> dict:
    response = client.post("/api/v1/schedules", headers=csrf_headers(client), json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def generate(client: TestClient, schedule_id: str, from_date: str, to_date: str) -> dict:
    response = client.post(
        f"/api/v1/schedules/{schedule_id}/generate",
        headers=csrf_headers(client),
        json={"from_date": from_date, "to_date": to_date},
    )
    assert response.status_code == 200, response.text
    return response.json()


async def load_identity(
    session_factory: async_sessionmaker[AsyncSession], email: str
) -> Identity:
    async with session_factory() as session:
        user = await session.scalar(select(UserAccount).where(UserAccount.email == email))
        assert user is not None
        membership = await session.scalar(
            select(Membership).where(Membership.user_id == user.id, Membership.is_active.is_(True))
        )
        assert membership is not None
        tenant = await session.get(Tenant, membership.tenant_id)
        assert tenant is not None
        return user, tenant, membership


async def run_concurrently(
    session_factory: async_sessionmaker[AsyncSession], operations: list
) -> list[tuple[str, object]]:
    start = asyncio.Event()

    async def invoke(operation):
        await start.wait()
        async with session_factory() as session:
            try:
                result = await operation(session)
                await session.commit()
                return "ok", result
            except Exception as error:  # noqa: BLE001
                await session.rollback()
                return "error", error

    tasks = [asyncio.create_task(invoke(operation)) for operation in operations]
    start.set()
    return await asyncio.gather(*tasks)


def assert_database_rejects(client: TestClient, statement: str, parameters: dict) -> None:
    session_factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def execute_invalid() -> None:
        async with session_factory() as session:
            try:
                await session.execute(text(statement), parameters)
                await session.commit()
            except (DBAPIError, IntegrityError):
                await session.rollback()
                return
        raise AssertionError("database accepted an invalid scheduling mutation")

    assert client.portal is not None
    client.portal.call(execute_invalid)


def test_weekly_generation_is_idempotent_and_preserves_version(client: TestClient) -> None:
    register(client, str(uuid4()))
    student = create_student(client, "Weekly Student")
    teaching_class = create_class(client, "Weekly Class")
    enroll(client, teaching_class["id"], student["id"])
    schedule = create_schedule(
        client, schedule_payload(teaching_class["id"], "2027-01-01", 1, "16:30:00")
    )

    first = generate(client, schedule["id"], "2027-01-04", "2027-01-10")
    assert first["generated"] == 1
    assert first["existing"] == 0
    occurrence = first["items"][0]
    assert occurrence["schedule_version_id"] == schedule["versions"][0]["id"]
    assert occurrence["source_type"] == "recurring"

    second = generate(client, schedule["id"], "2027-01-04", "2027-01-10")
    assert second["generated"] == 0
    assert second["existing"] == 1
    assert second["items"][0]["id"] == occurrence["id"]


def test_dst_spring_gap_shifts_forward_once(client: TestClient) -> None:
    register(client, str(uuid4()))
    student = create_student(client, "DST Spring Student")
    teaching_class = create_class(client, "DST Spring Class")
    enroll(client, teaching_class["id"], student["id"])
    schedule = create_schedule(
        client,
        schedule_payload(teaching_class["id"], "2027-01-01", 7, "02:30:00", 30, "America/New_York"),
    )

    generated = generate(client, schedule["id"], "2027-03-14", "2027-03-14")
    occurrence = generated["items"][0]
    assert generated["generated"] == 1
    assert occurrence["planned_start_at"] == "2027-03-14T07:30:00Z"
    assert occurrence["configured_local_start_time"] == "02:30:00"
    assert occurrence["resolved_local_start_time"] == "03:30:00"
    assert occurrence["timezone_resolution"]["policy"] == "shift_forward_by_dst_gap"
    assert occurrence["timezone_resolution"]["gap_seconds"] == 3600

    repeated = generate(client, schedule["id"], "2027-03-14", "2027-03-14")
    assert repeated["generated"] == 0
    assert repeated["existing"] == 1


def test_dst_fall_back_chooses_first_chronological_occurrence(client: TestClient) -> None:
    register(client, str(uuid4()))
    student = create_student(client, "DST Fall Student")
    teaching_class = create_class(client, "DST Fall Class")
    enroll(client, teaching_class["id"], student["id"])
    schedule = create_schedule(
        client,
        schedule_payload(teaching_class["id"], "2026-01-01", 7, "01:30:00", 30, "America/New_York"),
    )

    generated = generate(client, schedule["id"], "2026-11-01", "2026-11-01")
    occurrence = generated["items"][0]
    assert generated["generated"] == 1
    assert occurrence["planned_start_at"] == "2026-11-01T05:30:00Z"
    assert occurrence["timezone_resolution"]["policy"] == "ambiguous_first_chronological"


def test_same_day_validation_and_utc_date_boundary(client: TestClient) -> None:
    register(client, str(uuid4()))
    student = create_student(client, "Validation Student")
    teaching_class = create_class(client, "Validation Class")
    enroll(client, teaching_class["id"], student["id"])

    for slot in (
        {"weekday": 1, "local_start_time": "10:00:00", "duration_minutes": 0},
        {"weekday": 1, "local_start_time": "10:00:00", "local_end_time": "10:00:00"},
        {"weekday": 1, "local_start_time": "10:00:00", "local_end_time": "09:00:00"},
        {"weekday": 1, "local_start_time": "23:30:00", "duration_minutes": 30},
    ):
        payload = {
            "class_id": teaching_class["id"],
            "effective_from": "2027-01-01",
            "slots": [slot],
        }
        payload["slots"][0]["timezone"] = "UTC"
        response = client.post("/api/v1/schedules", headers=csrf_headers(client), json=payload)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "VALIDATION_ERROR"

    accepted = create_schedule(
        client,
        schedule_payload(
            teaching_class["id"], "2027-01-01", 1, "00:30:00", 30, "Pacific/Kiritimati"
        ),
    )
    generated = generate(client, accepted["id"], "2027-01-04", "2027-01-04")
    assert generated["generated"] == 1
    assert date.fromisoformat(generated["items"][0]["planned_start_at"][:10]) == date(2027, 1, 3)


def test_skip_reschedule_cancel_and_version_history(client: TestClient) -> None:
    register(client, str(uuid4()))
    student = create_student(client, "Lifecycle Student")
    teaching_class = create_class(client, "Lifecycle Class")
    enroll(client, teaching_class["id"], student["id"])
    schedule = create_schedule(
        client, schedule_payload(teaching_class["id"], "2027-01-01", 1, "10:00:00")
    )
    first = generate(client, schedule["id"], "2027-01-04", "2027-01-18")
    assert len(first["items"]) == 3

    skipped = client.post(
        f"/api/v1/occurrences/{first['items'][0]['id']}/skip",
        headers=csrf_headers(client),
        json={"reason": "Teacher holiday"},
    )
    assert skipped.status_code == 200
    assert skipped.json()["status"] == "cancelled"

    moved = client.post(
        f"/api/v1/occurrences/{first['items'][1]['id']}/reschedule",
        headers=csrf_headers(client),
        json={
            "local_date": "2027-01-13",
            "local_start_time": "11:00:00",
            "duration_minutes": 45,
            "timezone": "UTC",
        },
    )
    assert moved.status_code == 200, moved.text
    assert moved.json()["source_type"] == "replacement"
    assert moved.json()["source_occurrence_id"] == first["items"][1]["id"]

    cancelled = client.post(
        f"/api/v1/occurrences/{first['items'][2]['id']}/cancel",
        headers=csrf_headers(client),
        json={"reason": "Teacher unavailable"},
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"

    version = client.post(
        f"/api/v1/schedules/{schedule['id']}/versions",
        headers=csrf_headers(client),
        json={
            "effective_from": "2027-02-01",
            "slots": [
                {
                    "weekday": 2,
                    "local_start_time": "12:00:00",
                    "duration_minutes": 30,
                    "timezone": "UTC",
                }
            ],
        },
    )
    assert version.status_code == 201, version.text
    assert len(version.json()["versions"]) == 2


def test_conflicts_are_advisory_and_cross_tenant_isolated(client: TestClient) -> None:
    register(client, str(uuid4()))
    student_a = create_student(client, "Conflict A")
    student_b = create_student(client, "Conflict B")
    class_a = create_class(client, "Conflict Class A")
    class_b = create_class(client, "Conflict Class B")
    enroll(client, class_a["id"], student_a["id"])
    enroll(client, class_b["id"], student_b["id"])

    first = client.post(
        "/api/v1/occurrences/one-off",
        headers=csrf_headers(client),
        json={
            "class_id": class_a["id"],
            "local_date": "2027-02-01",
            "local_start_time": "10:00:00",
            "duration_minutes": 60,
            "timezone": "UTC",
        },
    )
    assert first.status_code == 201, first.text

    overlap = client.post(
        "/api/v1/occurrences/one-off",
        headers=csrf_headers(client),
        json={
            "class_id": class_b["id"],
            "local_date": "2027-02-01",
            "local_start_time": "10:30:00",
            "duration_minutes": 30,
            "timezone": "UTC",
        },
    )
    assert overlap.status_code == 409
    assert overlap.json()["error"]["code"] == "SCHEDULE_CONFLICT"

    confirmed = client.post(
        "/api/v1/occurrences/one-off",
        headers=csrf_headers(client),
        json={
            "class_id": class_b["id"],
            "local_date": "2027-02-01",
            "local_start_time": "10:30:00",
            "duration_minutes": 30,
            "timezone": "UTC",
            "confirm_conflict": True,
        },
    )
    assert confirmed.status_code == 201, confirmed.text

    adjacent = client.post(
        "/api/v1/occurrences/one-off",
        headers=csrf_headers(client),
        json={
            "class_id": class_b["id"],
            "local_date": "2027-02-01",
            "local_start_time": "11:00:00",
            "duration_minutes": 30,
            "timezone": "UTC",
        },
    )
    assert adjacent.status_code == 201, adjacent.text

    client.cookies.clear()
    register(client, str(uuid4()))
    assert client.get(f"/api/v1/occurrences/{first.json()['id']}").status_code == 404
    assert client.get("/api/v1/schedules").json()["total"] == 0


def test_scheduling_requires_authentication(client: TestClient) -> None:
    assert client.get("/api/v1/schedules").status_code == 401
    assert client.get("/api/v1/occurrences").status_code == 401


def test_schedule_versions_are_database_immutable_and_insertable(client: TestClient) -> None:
    registration = register(client, str(uuid4()))
    teaching_class = create_class(client, "Immutable Version Class")
    schedule = create_schedule(
        client, schedule_payload(teaching_class["id"], "2027-01-01", 1, "10:00:00")
    )
    version_id = schedule["versions"][0]["id"]

    assert_database_rejects(
        client,
        "UPDATE schedule_versions SET version_number = version_number + 1 WHERE id = :id",
        {"id": version_id},
    )
    assert_database_rejects(
        client,
        "DELETE FROM schedule_versions WHERE id = :id",
        {"id": version_id},
    )

    created = client.post(
        f"/api/v1/schedules/{schedule['id']}/versions",
        headers=csrf_headers(client),
        json={
            "effective_from": "2028-01-01",
            "slots": [
                {
                    "weekday": 1,
                    "local_start_time": "11:00:00",
                    "duration_minutes": 30,
                    "timezone": "UTC",
                }
            ],
        },
    )
    assert created.status_code == 201, created.text
    assert created.json()["versions"][-1]["version_number"] == 2
    assert registration["tenant"]["id"] == created.json()["tenant_id"]


def test_occurrence_source_invariants_are_database_enforced(client: TestClient) -> None:
    register(client, str(uuid4()))
    teaching_class = create_class(client, "Invariant Class")
    schedule = create_schedule(
        client, schedule_payload(teaching_class["id"], "2027-01-01", 1, "10:00:00")
    )
    generated = generate(client, schedule["id"], "2027-01-04", "2027-01-04")
    occurrence_id = generated["items"][0]["id"]

    assert_database_rejects(
        client,
        "UPDATE scheduled_occurrences SET source_type = 'one_off' WHERE id = :id",
        {"id": occurrence_id},
    )
    assert_database_rejects(
        client,
        "UPDATE scheduled_occurrences SET source_type = 'replacement' WHERE id = :id",
        {"id": occurrence_id},
    )
    assert_database_rejects(
        client,
        "UPDATE scheduled_occurrences SET schedule_version_id = NULL WHERE id = :id",
        {"id": occurrence_id},
    )


def test_student_conflicts_respect_enrollment_boundaries(client: TestClient) -> None:
    registration = register(client, str(uuid4()))
    student = create_student(client, "Boundary Student")
    first_class = create_class(client, "Boundary Existing Class")
    bounded_class = create_class(client, "Boundary Bounded Class")
    open_class = create_class(client, "Boundary Open Class")
    enroll(client, first_class["id"], student["id"])
    bounded_enrollment = client.post(
        f"/api/v1/classes/{bounded_class['id']}/enrollments",
        headers=csrf_headers(client),
        json={"student_id": student["id"], "started_on": "2027-02-01"},
    )
    assert bounded_enrollment.status_code == 201, bounded_enrollment.text
    enroll(client, open_class["id"], student["id"])

    for local_date in ("2027-01-15", "2027-02-01", "2027-02-28", "2027-03-01"):
        response = client.post(
            "/api/v1/occurrences/one-off",
            headers=csrf_headers(client),
            json={
                "class_id": first_class["id"],
                "local_date": local_date,
                "local_start_time": "10:00:00",
                "duration_minutes": 60,
                "timezone": "UTC",
                "confirm_conflict": True,
            },
        )
        assert response.status_code == 201, response.text

    session_factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory
    bounded_id = bounded_enrollment.json()["id"]

    async def end_bounded_enrollment() -> None:
        async with session_factory() as session:
            await session.execute(
                text("UPDATE class_enrollments SET ended_on = :ended_on WHERE id = :id"),
                {"ended_on": date(2027, 2, 28), "id": bounded_id},
            )
            await session.commit()

    assert client.portal is not None
    client.portal.call(end_bounded_enrollment)

    async def resources_for(class_id: str, local_date: date) -> list[str]:
        async with session_factory() as session:
            conflicts = await _find_conflicts(
                session,
                UUID(registration["tenant"]["id"]),
                UUID(class_id),
                datetime.combine(local_date, time(10, 0), UTC),
                datetime.combine(local_date, time(11, 0), UTC),
                local_date,
            )
            return [item["resource_type"] for item in conflicts]

    before_start = client.portal.call(resources_for, bounded_class["id"], date(2027, 1, 15))
    at_start = client.portal.call(resources_for, bounded_class["id"], date(2027, 2, 1))
    at_end = client.portal.call(resources_for, bounded_class["id"], date(2027, 2, 28))
    after_end = client.portal.call(resources_for, bounded_class["id"], date(2027, 3, 1))
    open_ended = client.portal.call(resources_for, open_class["id"], date(2027, 1, 15))

    assert "student" not in before_start
    assert "student" in at_start
    assert "student" in at_end
    assert "student" not in after_end
    assert "student" in open_ended


def test_concurrent_generation_is_idempotent(client: TestClient) -> None:
    registration = register(client, str(uuid4()))
    teaching_class = create_class(client, "Concurrent Generation Class")
    schedule = create_schedule(
        client, schedule_payload(teaching_class["id"], "2027-01-01", 1, "10:00:00")
    )
    session_factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory
    identity = client.portal.call(
        load_identity, session_factory, registration["user"]["email"]
    )
    payload = GenerateOccurrencesRequest(from_date=date(2027, 1, 4), to_date=date(2027, 1, 4))

    async def operation(session: AsyncSession):
        return await generate_occurrences(session, identity, UUID(schedule["id"]), payload)

    results = client.portal.call(run_concurrently, session_factory, [operation, operation])
    assert [status for status, _ in results] == ["ok", "ok"]
    assert sorted(result[1][1] for result in results) == [0, 1]

    async def count_occurrences() -> int:
        async with session_factory() as session:
            return int(
                await session.scalar(
                    select(func.count())
                    .select_from(ScheduledOccurrence)
                    .where(
                        ScheduledOccurrence.tenant_id == UUID(registration["tenant"]["id"]),
                        ScheduledOccurrence.class_id == UUID(teaching_class["id"]),
                    )
                )
            )

    assert client.portal.call(count_occurrences) == 1


def test_concurrent_overlaps_and_reschedule_are_serialized(client: TestClient) -> None:
    registration = register(client, str(uuid4()))
    first_class = create_class(client, "Concurrent First Class")
    second_class = create_class(client, "Concurrent Second Class")
    schedule = create_schedule(
        client, schedule_payload(first_class["id"], "2027-01-01", 1, "10:00:00")
    )
    generated = generate(client, schedule["id"], "2027-01-04", "2027-01-04")
    original_id = generated["items"][0]["id"]
    session_factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory
    identity = client.portal.call(
        load_identity, session_factory, registration["user"]["email"]
    )

    async def one_off_operation(session: AsyncSession):
        return await create_one_off(
            session,
            identity,
            OneOffOccurrenceCreate(
                class_id=UUID(second_class["id"]),
                local_date=date(2027, 1, 4),
                local_start_time=time(11, 30),
                duration_minutes=30,
                timezone="UTC",
            ),
        )

    async def reschedule_operation(session: AsyncSession):
        return await reschedule_occurrence(
            session,
            identity,
            UUID(original_id),
            RescheduleOccurrenceRequest(
                local_date=date(2027, 1, 4),
                local_start_time=time(11),
                duration_minutes=60,
                timezone="UTC",
            ),
        )

    results = client.portal.call(
        run_concurrently, session_factory, [one_off_operation, reschedule_operation]
    )
    assert sum(status == "ok" for status, _ in results) == 1
    assert sum(status == "error" for status, _ in results) == 1
    errors = [result for status, result in results if status == "error"]
    assert any(getattr(error, "code", None) == "SCHEDULE_CONFLICT" for error in errors)

    async def active_occurrences() -> list[ScheduledOccurrence]:
        async with session_factory() as session:
            return list(
                await session.scalars(
                    select(ScheduledOccurrence).where(
                        ScheduledOccurrence.tenant_id == UUID(registration["tenant"]["id"]),
                        ScheduledOccurrence.status == "scheduled",
                    )
                )
            )

    active = client.portal.call(active_occurrences)
    assert len(active) == 2
    assert not (
        active[0].planned_start_at < active[1].planned_end_at
        and active[1].planned_start_at < active[0].planned_end_at
    )


def test_concurrent_non_overlapping_sessions_both_commit(client: TestClient) -> None:
    registration = register(client, str(uuid4()))
    first_class = create_class(client, "Concurrent Separate Class A")
    second_class = create_class(client, "Concurrent Separate Class B")
    session_factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory
    identity = client.portal.call(
        load_identity, session_factory, registration["user"]["email"]
    )

    def operation_at(start_time: time, class_id: str):
        async def operation(session: AsyncSession):
            return await create_one_off(
                session,
                identity,
                OneOffOccurrenceCreate(
                    class_id=UUID(class_id),
                    local_date=date(2027, 1, 5),
                    local_start_time=start_time,
                    duration_minutes=30,
                    timezone="UTC",
                ),
            )

        return operation

    results = client.portal.call(
        run_concurrently,
        session_factory,
        [
            operation_at(time(10), first_class["id"]),
            operation_at(time(12), second_class["id"]),
        ],
    )
    assert [status for status, _ in results] == ["ok", "ok"]

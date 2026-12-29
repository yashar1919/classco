from __future__ import annotations

import asyncio
from datetime import date
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from classco.core.errors import AppError
from classco.modules.billing.models import (
    AuditEvent,
    Charge,
    ChargeCalculationSnapshot,
)
from classco.modules.billing.schemas import ChargeSuggestionCreate
from classco.modules.billing.service import approve_suggestion, create_suggestion
from classco.modules.identity.models import Membership, Tenant, UserAccount
from classco.modules.pricing.models import PricingComponent, PricingVersion
from classco.modules.pricing.schemas import PricingVersionCreate
from classco.modules.pricing.service import create_version, effective_version, get_version_snapshot


def csrf_headers(client: TestClient, idempotency_key: str | None = None) -> dict[str, str]:
    headers = {"X-CSRF-Token": client.cookies["classco_csrf"]}
    if idempotency_key is not None:
        headers["Idempotency-Key"] = idempotency_key
    return headers


def register(client: TestClient) -> dict:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"billing-{uuid4()}@example.com",
            "password": "correct horse battery staple",
            "display_name": "Billing Teacher",
            "tenant_name": "Billing Tenant",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def configure(client: TestClient) -> str:
    plan = client.post(
        "/api/v1/pricing-plans",
        headers=csrf_headers(client),
        json={"name": "Hourly"},
    )
    assert plan.status_code == 201, plan.text
    version = client.post(
        f"/api/v1/pricing-plans/{plan.json()['id']}/versions",
        headers=csrf_headers(client),
        json={"effective_from": "2026-01-01"},
    )
    assert version.status_code == 201, version.text
    version_id = version.json()["id"]
    component = client.post(
        f"/api/v1/pricing-versions/{version_id}/components",
        headers=csrf_headers(client),
        json={"name": "Hourly", "model": "hourly", "rate_per_minute_rial": 1500},
    )
    assert component.status_code == 201, component.text
    return version_id


def create_occurrence(
    client: TestClient,
    duration_minutes: int = 60,
    local_date: str = "2027-01-04",
    local_start_time: str = "10:00:00",
    timezone: str = "UTC",
) -> str:
    teaching_class = client.post(
        "/api/v1/classes",
        headers=csrf_headers(client),
        json={"title": "Billing Class", "start_date": "2026-01-01"},
    )
    assert teaching_class.status_code == 201, teaching_class.text
    occurrence = client.post(
        "/api/v1/occurrences/one-off",
        headers=csrf_headers(client),
        json={
            "class_id": teaching_class.json()["id"],
            "local_date": local_date,
            "local_start_time": local_start_time,
            "duration_minutes": duration_minutes,
            "timezone": timezone,
        },
    )
    assert occurrence.status_code == 201, occurrence.text
    return occurrence.json()["id"]


async def load_identity(
    factory: async_sessionmaker[AsyncSession], email: str
) -> tuple[UserAccount, Tenant, Membership]:
    async with factory() as session:
        user = await session.scalar(select(UserAccount).where(UserAccount.email == email))
        assert user is not None
        membership = await session.scalar(select(Membership).where(Membership.user_id == user.id))
        assert membership is not None
        tenant = await session.get(Tenant, membership.tenant_id)
        assert tenant is not None
        return user, tenant, membership


@pytest.mark.integration
def test_suggestion_approval_idempotency_and_snapshot_immutability(client: TestClient) -> None:
    registration = register(client)
    version_id = configure(client)
    suggestion_response = client.post(
        "/api/v1/charge-suggestions",
        headers=csrf_headers(client, "suggestion-key"),
        json={"version_id": version_id, "planned_minutes": 60},
    )
    assert suggestion_response.status_code == 201, suggestion_response.text
    suggestion = suggestion_response.json()
    assert suggestion["status"] == "suggested"
    assert suggestion["amount_rial"] == 90000

    approval = client.post(
        f"/api/v1/charge-suggestions/{suggestion['id']}/approve",
        headers=csrf_headers(client, "approval-key"),
        json={"reason": "Reviewed"},
    )
    assert approval.status_code == 200, approval.text
    charge = approval.json()
    repeated = client.post(
        f"/api/v1/charge-suggestions/{suggestion['id']}/approve",
        headers=csrf_headers(client, "approval-key"),
        json={"reason": "Reviewed"},
    )
    assert repeated.status_code == 200
    assert repeated.json()["id"] == charge["id"]
    conflict = client.post(
        f"/api/v1/charge-suggestions/{suggestion['id']}/approve",
        headers=csrf_headers(client, "approval-key"),
        json={"reason": "Different reason"},
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"

    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory
    identity = client.portal.call(load_identity, factory, registration["user"]["email"])

    async def immutable_checks() -> None:
        async with factory() as session:
            snapshot = await session.get(ChargeCalculationSnapshot, UUID(suggestion["snapshot_id"]))
            assert snapshot is not None
            snapshot_id = snapshot.id
            with pytest.raises(DBAPIError):
                await session.execute(
                    text("UPDATE charge_calculation_snapshots SET amount_rial = 1 WHERE id = :id"),
                        {"id": snapshot_id},
                )
                await session.commit()
            await session.rollback()
            with pytest.raises(DBAPIError):
                await session.execute(
                    text("DELETE FROM charge_calculation_snapshots WHERE id = :id"),
                    {"id": snapshot_id},
                )
                await session.commit()
            await session.rollback()
            with pytest.raises(DBAPIError):
                await session.execute(
                    text("UPDATE charges SET amount_rial = 1 WHERE id = :id"),
                    {"id": UUID(charge["id"])},
                )
                await session.commit()
            await session.rollback()
            with pytest.raises(DBAPIError):
                await session.execute(
                    text("DELETE FROM charges WHERE id = :id"), {"id": UUID(charge["id"])}
                )
                await session.commit()
            await session.rollback()
            events = list(
                await session.scalars(
                    select(AuditEvent).where(AuditEvent.tenant_id == identity[1].id)
                )
            )
            assert {event.action for event in events} >= {
                "pricing.suggestion_created",
                "charge.approved",
            }
            event_id = next(iter(events)).id
            with pytest.raises(DBAPIError):
                await session.execute(
                    text("UPDATE audit_events SET reason = 'changed' WHERE id = :id"),
                    {"id": event_id},
                )
                await session.commit()
            await session.rollback()
            with pytest.raises(DBAPIError):
                await session.execute(
                    text("DELETE FROM audit_events WHERE id = :id"),
                    {"id": event_id},
                )
                await session.commit()
            await session.rollback()

    client.portal.call(immutable_checks)


@pytest.mark.integration
def test_concurrent_approval_is_idempotent(client: TestClient) -> None:
    registration = register(client)
    version_id = configure(client)
    suggestion_response = client.post(
        "/api/v1/charge-suggestions",
        headers=csrf_headers(client, "concurrent-suggestion"),
        json={"version_id": version_id, "planned_minutes": 60},
    )
    assert suggestion_response.status_code == 201
    suggestion_id = UUID(suggestion_response.json()["id"])
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory
    identity = client.portal.call(load_identity, factory, registration["user"]["email"])

    async def concurrent_approvals() -> list[UUID]:
        async def one_approval() -> UUID:
            async with factory() as session:
                charge = await approve_suggestion(
                    session, identity, suggestion_id, "concurrent-approval", "reviewed"
                )
                await session.commit()
                return charge.id

        return list(await asyncio.gather(one_approval(), one_approval()))

    charge_ids = client.portal.call(concurrent_approvals)
    assert charge_ids[0] == charge_ids[1]

    async def count_charges() -> int:
        async with factory() as session:
            charges = await session.scalars(
                select(Charge).where(
                    Charge.tenant_id == identity[1].id,
                    Charge.suggestion_id == suggestion_id,
                )
            )
            return len(list(charges))

    assert client.portal.call(count_charges) == 1


@pytest.mark.integration
def test_effective_version_selection_is_date_scoped(client: TestClient) -> None:
    registration = register(client)
    plan = client.post(
        "/api/v1/pricing-plans", headers=csrf_headers(client), json={"name": "Versions"}
    ).json()
    first = client.post(
        f"/api/v1/pricing-plans/{plan['id']}/versions",
        headers=csrf_headers(client),
        json={"effective_from": "2026-01-01", "effective_until": "2026-02-01"},
    ).json()
    second = client.post(
        f"/api/v1/pricing-plans/{plan['id']}/versions",
        headers=csrf_headers(client),
        json={"effective_from": "2026-02-01"},
    ).json()
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory
    identity = client.portal.call(load_identity, factory, registration["user"]["email"])

    async def select_version() -> UUID:
        async with factory() as session:
            selected = await effective_version(
                session, identity[1].id, UUID(plan["id"]), date(2026, 2, 1)
            )
            return selected.id

    selected_id = client.portal.call(select_version)
    assert selected_id == UUID(second["id"])
    assert selected_id != UUID(first["id"])


@pytest.mark.integration
def test_pricing_version_overlap_is_rejected_by_direct_sql_and_concurrency(
    client: TestClient,
) -> None:
    registration = register(client)
    plan = client.post(
        "/api/v1/pricing-plans", headers=csrf_headers(client), json={"name": "Concurrent"}
    ).json()
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory
    identity = client.portal.call(load_identity, factory, registration["user"]["email"])
    plan_id = UUID(plan["id"])

    async def concurrent_create() -> list[object]:
        async def create_once() -> object:
            async with factory() as session:
                try:
                    version = await create_version(
                        session,
                        identity,
                        plan_id,
                        PricingVersionCreate(
                            effective_from=date(2027, 1, 1), effective_until=date(2027, 3, 1)
                        ),
                    )
                    await session.commit()
                    return version.id
                except Exception as exc:
                    await session.rollback()
                    return exc

        return list(await asyncio.gather(create_once(), create_once()))

    results = client.portal.call(concurrent_create)
    assert sum(isinstance(result, UUID) for result in results) == 1

    async def direct_overlap() -> None:
        async with factory() as session:
            user = identity[0]
            with pytest.raises(DBAPIError):
                await session.execute(
                    text(
                        "INSERT INTO pricing_versions "
                        "(id, tenant_id, plan_id, version_number, effective_from, "
                        "effective_until, currency, calculator_version, created_by_user_id, "
                        "created_at) "
                        "VALUES (:id, :tenant_id, :plan_id, 99, '2027-02-01', '2027-04-01', "
                        "'IRR', 'pricing-v1', :user_id, now())"
                    ),
                    {
                        "id": uuid4(),
                        "tenant_id": identity[1].id,
                        "plan_id": plan_id,
                        "user_id": user.id,
                    },
                )
                await session.commit()

    client.portal.call(direct_overlap)


@pytest.mark.integration
def test_occurrence_facts_invalidate_stale_suggestions(client: TestClient) -> None:
    register(client)
    version_id = configure(client)
    occurrence_id = create_occurrence(client, 60)
    suggestion = client.post(
        "/api/v1/charge-suggestions",
        headers=csrf_headers(client, "occurrence-suggestion"),
        json={"version_id": version_id, "occurrence_id": occurrence_id},
    )
    assert suggestion.status_code == 201, suggestion.text
    assert suggestion.json()["amount_rial"] == 90000
    assert suggestion.json()["requires_approval"] is True

    changed = client.post(
        f"/api/v1/occurrences/{occurrence_id}/duration",
        headers=csrf_headers(client),
        json={"duration_minutes": 90, "reason": "Updated delivery window"},
    )
    assert changed.status_code == 200, changed.text

    approval = client.post(
        f"/api/v1/charge-suggestions/{suggestion.json()['id']}/approve",
        headers=csrf_headers(client, "stale-approval"),
        json={"reason": "Review"},
    )
    assert approval.status_code == 409
    assert approval.json()["error"]["code"] == "CHARGE_SUGGESTION_STALE"

    recalculated = client.post(
        "/api/v1/charge-suggestions",
        headers=csrf_headers(client, "recalculated-suggestion"),
        json={"version_id": version_id, "occurrence_id": occurrence_id},
    )
    assert recalculated.status_code == 201, recalculated.text
    assert recalculated.json()["amount_rial"] == 135000


@pytest.mark.integration
def test_reschedule_invalidates_before_approval_and_preserves_approved_history(
    client: TestClient,
) -> None:
    register(client)
    version_id = configure(client)
    occurrence_id = create_occurrence(client, 60)
    suggestion = client.post(
        "/api/v1/charge-suggestions",
        headers=csrf_headers(client, "reschedule-suggestion"),
        json={"version_id": version_id, "occurrence_id": occurrence_id},
    )
    assert suggestion.status_code == 201
    moved = client.post(
        f"/api/v1/occurrences/{occurrence_id}/reschedule",
        headers=csrf_headers(client),
        json={
            "local_date": "2027-01-04",
            "local_start_time": "11:00:00",
            "duration_minutes": 90,
            "timezone": "UTC",
            "reason": "Moved session",
        },
    )
    assert moved.status_code == 200, moved.text
    stale = client.post(
        f"/api/v1/charge-suggestions/{suggestion.json()['id']}/approve",
        headers=csrf_headers(client, "reschedule-approval"),
        json={"reason": "Review"},
    )
    assert stale.status_code == 409

    approved_suggestion = client.post(
        "/api/v1/charge-suggestions",
        headers=csrf_headers(client, "approved-suggestion"),
        json={"version_id": version_id, "occurrence_id": occurrence_id},
    )
    assert approved_suggestion.status_code == 201
    approved = client.post(
        f"/api/v1/charge-suggestions/{approved_suggestion.json()['id']}/approve",
        headers=csrf_headers(client, "approved-key"),
        json={"reason": "Confirmed"},
    )
    assert approved.status_code == 200
    moved_again = client.post(
        f"/api/v1/occurrences/{moved.json()['id']}/reschedule",
        headers=csrf_headers(client),
        json={
            "local_date": "2027-01-04",
            "local_start_time": "12:00:00",
            "duration_minutes": 120,
            "timezone": "UTC",
            "reason": "Later change",
        },
    )
    assert moved_again.status_code == 200, moved_again.text
    assert approved.json()["amount_rial"] == 135000


@pytest.mark.integration
def test_chained_reschedule_uses_final_occurrence_and_local_discount_date(
    client: TestClient,
) -> None:
    register(client)
    version_id = configure(client)
    occurrence_id = create_occurrence(client, 60, "2027-01-01", "22:30:00", "America/Los_Angeles")
    moved = client.post(
        f"/api/v1/occurrences/{occurrence_id}/reschedule",
        headers=csrf_headers(client),
        json={
            "local_date": "2027-01-02",
            "local_start_time": "21:00:00",
            "duration_minutes": 90,
            "timezone": "America/Los_Angeles",
            "reason": "First move",
        },
    )
    assert moved.status_code == 200, moved.text
    final = client.post(
        f"/api/v1/occurrences/{moved.json()['id']}/reschedule",
        headers=csrf_headers(client),
        json={
            "local_date": "2027-01-03",
            "local_start_time": "00:30:00",
            "duration_minutes": 120,
            "timezone": "Asia/Tokyo",
            "reason": "Final move",
        },
    )
    assert final.status_code == 200, final.text
    suggestion = client.post(
        "/api/v1/charge-suggestions",
        headers=csrf_headers(client, "chained-suggestion"),
        json={"version_id": version_id, "occurrence_id": occurrence_id},
    )
    assert suggestion.status_code == 201, suggestion.text
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def snapshot_json() -> dict:
        async with factory() as session:
            snapshot = await session.get(
                ChargeCalculationSnapshot, UUID(suggestion.json()["snapshot_id"])
            )
            assert snapshot is not None
            return snapshot.snapshot_json

    snapshot = client.portal.call(snapshot_json)
    assert snapshot["occurrence_facts"]["effective_occurrence_id"] == final.json()["id"]
    assert snapshot["occurrence_facts"]["planned_minutes"] == 120
    assert snapshot["session_facts"]["calculation_date"] == "2027-01-03"


@pytest.mark.integration
def test_invalid_replacement_chains_are_rejected(client: TestClient) -> None:
    register(client)
    version_id = configure(client)
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    missing = create_occurrence(client)

    async def mark_missing() -> None:
        async with factory() as session:
            await session.execute(
                text("UPDATE scheduled_occurrences SET status = 'rescheduled' WHERE id = :id"),
                {"id": UUID(missing)},
            )
            await session.commit()

    client.portal.call(mark_missing)
    missing_result = client.post(
        "/api/v1/charge-suggestions",
        headers=csrf_headers(client, "missing-replacement"),
        json={"version_id": version_id, "occurrence_id": missing},
    )
    assert missing_result.status_code == 409
    assert missing_result.json()["error"]["code"] == "INVALID_OCCURRENCE_CHAIN"

    ambiguous = create_occurrence(client)
    moved = client.post(
        f"/api/v1/occurrences/{ambiguous}/reschedule",
        headers=csrf_headers(client),
        json={
            "local_date": "2027-01-05",
            "local_start_time": "10:00:00",
            "duration_minutes": 60,
            "timezone": "UTC",
            "reason": "Create first replacement",
        },
    )
    assert moved.status_code == 200
    duplicate_id = uuid4()

    async def create_ambiguous_child() -> None:
        async with factory() as session:
            await session.execute(
                text(
                    "INSERT INTO scheduled_occurrences "
                    "(id, tenant_id, class_id, schedule_version_id, schedule_slot_id, "
                    "source_occurrence_id, source_type, local_occurrence_date, "
                    "recurrence_sequence, configured_local_start_time, resolved_local_start_time, "
                    "timezone, timezone_resolution, planned_start_at, planned_end_at, "
                    "original_planned_start_at, original_planned_end_at, status, "
                    "created_by_user_id, created_at, updated_at) "
                    "SELECT :new_id, tenant_id, class_id, NULL, NULL, :source_id, 'replacement', "
                    "local_occurrence_date, NULL, configured_local_start_time, "
                    "resolved_local_start_time, timezone, timezone_resolution, planned_start_at, "
                    "planned_end_at, original_planned_start_at, original_planned_end_at, "
                    "'scheduled', created_by_user_id, now(), now() "
                    "FROM scheduled_occurrences WHERE id = :template_id"
                ),
                {
                    "new_id": duplicate_id,
                    "source_id": UUID(ambiguous),
                    "template_id": UUID(moved.json()["id"]),
                },
            )
            await session.commit()

    client.portal.call(create_ambiguous_child)
    ambiguous_result = client.post(
        "/api/v1/charge-suggestions",
        headers=csrf_headers(client, "ambiguous-replacement"),
        json={"version_id": version_id, "occurrence_id": ambiguous},
    )
    assert ambiguous_result.status_code == 409
    assert ambiguous_result.json()["error"]["code"] == "INVALID_OCCURRENCE_CHAIN"

    cycle = create_occurrence(client)
    cycle_moved = client.post(
        f"/api/v1/occurrences/{cycle}/reschedule",
        headers=csrf_headers(client),
        json={
            "local_date": "2027-01-06",
            "local_start_time": "10:00:00",
            "duration_minutes": 60,
            "timezone": "UTC",
            "reason": "Create cycle candidate",
        },
    )
    assert cycle_moved.status_code == 200
    cycle_child = UUID(cycle_moved.json()["id"])

    async def create_cycle() -> None:
        async with factory() as session:
            await session.execute(
                text(
                    "UPDATE scheduled_occurrences SET status = 'rescheduled', "
                    "source_type = 'replacement', source_occurrence_id = :child "
                    "WHERE id = :original"
                ),
                {"child": cycle_child, "original": UUID(cycle)},
            )
            await session.execute(
                text("UPDATE scheduled_occurrences SET status = 'rescheduled' WHERE id = :child"),
                {"child": cycle_child},
            )
            await session.commit()

    client.portal.call(create_cycle)
    cycle_result = client.post(
        "/api/v1/charge-suggestions",
        headers=csrf_headers(client, "cyclic-replacement"),
        json={"version_id": version_id, "occurrence_id": cycle},
    )
    assert cycle_result.status_code == 409
    assert cycle_result.json()["error"]["code"] == "INVALID_OCCURRENCE_CHAIN"


@pytest.mark.integration
def test_session_discount_uses_local_occurrence_date_at_boundaries(client: TestClient) -> None:
    register(client)
    plan = client.post(
        "/api/v1/pricing-plans", headers=csrf_headers(client), json={"name": "Local dates"}
    ).json()
    version = client.post(
        f"/api/v1/pricing-plans/{plan['id']}/versions",
        headers=csrf_headers(client),
        json={"effective_from": "2026-01-01"},
    ).json()
    component = client.post(
        f"/api/v1/pricing-versions/{version['id']}/components",
        headers=csrf_headers(client),
        json={"name": "Hourly", "model": "hourly", "rate_per_minute_rial": 1500},
    )
    assert component.status_code == 201
    occurrences = [
        create_occurrence(client, 60, "2026-12-31", "22:30:00", "America/Los_Angeles"),
        create_occurrence(client, 60, "2027-01-01", "22:30:00", "America/Los_Angeles"),
        create_occurrence(client, 60, "2027-01-03", "00:30:00", "Asia/Tokyo"),
        create_occurrence(client, 60, "2027-01-03", "22:30:00", "Asia/Tokyo"),
    ]
    for occurrence_id in occurrences:
        discount = client.post(
            f"/api/v1/pricing-versions/{version['id']}/discounts",
            headers=csrf_headers(client),
            json={
                "name": "Local date discount",
                "discount_type": "fixed",
                "value": 10000,
                "scope": "session",
                "target_occurrence_id": occurrence_id,
                "valid_from": "2027-01-01",
                "valid_until": "2027-01-03",
            },
        )
        assert discount.status_code == 201, discount.text
    totals = []
    dates = []
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def snapshot_date(snapshot_id: str) -> str:
        async with factory() as session:
            snapshot = await session.get(ChargeCalculationSnapshot, UUID(snapshot_id))
            assert snapshot is not None
            return snapshot.snapshot_json["session_facts"]["calculation_date"]

    for index, occurrence_id in enumerate(occurrences):
        suggestion = client.post(
            "/api/v1/charge-suggestions",
            headers=csrf_headers(client, f"local-date-{index}"),
            json={"version_id": version["id"], "occurrence_id": occurrence_id},
        )
        assert suggestion.status_code == 201, suggestion.text
        totals.append(suggestion.json()["amount_rial"])
        dates.append(client.portal.call(snapshot_date, suggestion.json()["snapshot_id"]))
    assert totals == [90000, 80000, 90000, 90000]
    assert dates == ["2026-12-31", "2027-01-01", "2027-01-03", "2027-01-03"]


@pytest.mark.integration
def test_custom_line_inputs_and_rounded_amount_are_preserved_in_snapshot(
    client: TestClient,
) -> None:
    register(client)
    plan = client.post(
        "/api/v1/pricing-plans", headers=csrf_headers(client), json={"name": "Materials"}
    ).json()
    version = client.post(
        f"/api/v1/pricing-plans/{plan['id']}/versions",
        headers=csrf_headers(client),
        json={"effective_from": "2026-01-01"},
    ).json()
    component = client.post(
        f"/api/v1/pricing-versions/{version['id']}/components",
        headers=csrf_headers(client),
        json={
            "name": "Materials",
            "model": "custom",
            "custom_lines": [
                {"description": "Printed workbook", "quantity": "1.5", "unit_rate_rial": "1.5"}
            ],
        },
    )
    assert component.status_code == 201, component.text
    suggestion = client.post(
        "/api/v1/charge-suggestions",
        headers=csrf_headers(client, "custom-snapshot"),
        json={"version_id": version["id"], "planned_minutes": 1},
    )
    assert suggestion.status_code == 201, suggestion.text
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def snapshot_json() -> dict:
        async with factory() as session:
            snapshot = await session.get(
                ChargeCalculationSnapshot, UUID(suggestion.json()["snapshot_id"])
            )
            assert snapshot is not None
            return snapshot.snapshot_json

    snapshot = client.portal.call(snapshot_json)
    assert snapshot["components"][0]["custom_lines"] == [
        {
            "description": "Printed workbook",
            "quantity": "1.5",
            "unit_rate_rial": "1.5",
            "amount_rial": 2,
        }
    ]
    assert snapshot["lines"][0]["amount_rial"] == 2


@pytest.mark.integration
def test_snapshot_preserves_discount_configuration_and_later_versions(client: TestClient) -> None:
    register(client)
    plan = client.post(
        "/api/v1/pricing-plans", headers=csrf_headers(client), json={"name": "Discounted"}
    ).json()
    version = client.post(
        f"/api/v1/pricing-plans/{plan['id']}/versions",
        headers=csrf_headers(client),
        json={"effective_from": "2026-01-01", "effective_until": "2026-12-31"},
    ).json()
    component = client.post(
        f"/api/v1/pricing-versions/{version['id']}/components",
        headers=csrf_headers(client),
        json={"name": "Hourly", "model": "hourly", "rate_per_minute_rial": 1500},
    )
    assert component.status_code == 201
    discount = client.post(
        f"/api/v1/pricing-versions/{version['id']}/discounts",
        headers=csrf_headers(client),
        json={
            "name": "Ten percent",
            "discount_type": "percentage",
            "value": 10,
            "stacking": "sequential",
            "scope": "plan",
            "target_plan_id": plan["id"],
            "valid_from": "2026-01-01",
            "valid_until": "2027-01-01",
        },
    )
    assert discount.status_code == 201
    suggestion = client.post(
        "/api/v1/charge-suggestions",
        headers=csrf_headers(client, "discounted-suggestion"),
        json={
            "version_id": version["id"],
            "planned_minutes": 60,
            "calculation_date": "2026-06-01",
        },
    )
    assert suggestion.status_code == 201
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def snapshot_json() -> dict:
        async with factory() as session:
            snapshot = await session.get(
                ChargeCalculationSnapshot, UUID(suggestion.json()["snapshot_id"])
            )
            assert snapshot is not None
            return snapshot.snapshot_json

    original = client.portal.call(snapshot_json)
    discount_id = discount.json()["id"]
    assert original["discounts"] == [
        {
            "discount_id": discount.json()["id"],
            "description": "Ten percent",
            "discount_type": "percentage",
            "value": "10",
            "stacking": "sequential",
            "scope": "plan",
            "target_plan_id": plan["id"],
            "target_period_start": None,
            "target_period_end": None,
            "target_occurrence_id": None,
            "target_component_id": None,
            "valid_from": "2026-01-01",
            "valid_until": "2027-01-01",
            "amount_rial": 9000,
        }
    ]

    async def discount_immutable() -> None:
        async with factory() as session:
            with pytest.raises(DBAPIError):
                await session.execute(
                    text("UPDATE pricing_discounts SET value = 20 WHERE id = :id"),
                    {"id": UUID(discount_id)},
                )
                await session.commit()
            await session.rollback()
            with pytest.raises(DBAPIError):
                await session.execute(
                    text("DELETE FROM pricing_discounts WHERE id = :id"),
                    {"id": UUID(discount_id)},
                )
                await session.commit()
            await session.rollback()

    client.portal.call(discount_immutable)
    later = client.post(
        f"/api/v1/pricing-plans/{plan['id']}/versions",
        headers=csrf_headers(client),
        json={"effective_from": "2027-01-01"},
    )
    assert later.status_code == 201
    assert client.portal.call(snapshot_json) == original


@pytest.mark.integration
def test_invalid_cross_tenant_composite_foreign_key_is_rejected(client: TestClient) -> None:
    first = register(client)
    version_id = configure(client)
    first_identity = client.portal.call(
        load_identity, client.app.state.session_factory, first["user"]["email"]
    )
    second = register(client)
    second_identity = client.portal.call(
        load_identity, client.app.state.session_factory, second["user"]["email"]
    )
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def reject_mixed_tenant_reference() -> None:
        async with factory() as session:
            with pytest.raises(DBAPIError):
                await session.execute(
                    text(
                        "INSERT INTO pricing_components "
                        "(id, tenant_id, pricing_version_id, name, model, amount_rial, "
                        "adds_charge, consumes_entitlement, informational_only, "
                        "metadata_json, created_at) "
                        "VALUES (:id, :tenant_id, :version_id, 'Invalid', 'hourly', 0, "
                        "true, false, false, '{}'::jsonb, now())"
                    ),
                    {
                        "id": uuid4(),
                        "tenant_id": second_identity[1].id,
                        "version_id": UUID(version_id),
                    },
                )
                await session.commit()

    assert first_identity[1].id != second_identity[1].id
    client.portal.call(reject_mixed_tenant_reference)


@pytest.mark.integration
def test_concurrent_suggestion_creation_is_idempotent(client: TestClient) -> None:
    registration = register(client)
    version_id = configure(client)
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory
    identity = client.portal.call(load_identity, factory, registration["user"]["email"])
    payload = ChargeSuggestionCreate(version_id=UUID(version_id), planned_minutes=60)

    async def create_once() -> UUID:
        async with factory() as session:
            suggestion = await create_suggestion(session, identity, payload, "concurrent-key")
            await session.commit()
            return suggestion.id

    ids = client.portal.call(lambda: asyncio.gather(create_once(), create_once()))
    assert ids[0] == ids[1]


@pytest.mark.integration
def test_cross_tenant_occurrence_and_pricing_are_rejected(client: TestClient) -> None:
    register(client)
    version_id = configure(client)
    occurrence_id = create_occurrence(client)
    client.cookies.clear()
    second = register(client)

    cross_tenant = client.post(
        "/api/v1/charge-suggestions",
        headers=csrf_headers(client, "cross-tenant"),
        json={"version_id": version_id, "occurrence_id": occurrence_id},
    )
    assert cross_tenant.status_code == 404

    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory
    second_identity = client.portal.call(load_identity, factory, second["user"]["email"])

    async def read_foreign_version() -> None:
        async with factory() as session:
            with pytest.raises(AppError) as error:
                await get_version_snapshot(session, second_identity[1].id, UUID(version_id))
            assert error.value.status_code == 404

    client.portal.call(read_foreign_version)


@pytest.mark.integration
def test_pricing_configuration_rows_are_database_immutable(client: TestClient) -> None:
    register(client)
    version_id = configure(client)
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def ids() -> tuple[UUID, UUID]:
        async with factory() as session:
            version = await session.get(PricingVersion, UUID(version_id))
            component = await session.scalar(
                select(PricingComponent).where(
                    PricingComponent.pricing_version_id == UUID(version_id)
                )
            )
            assert version is not None and component is not None
            return version.id, component.id

    version_uuid, component_uuid = client.portal.call(ids)

    async def reject_mutation(statement: str, identifier: UUID) -> None:
        async with factory() as session:
            with pytest.raises(DBAPIError):
                await session.execute(text(statement), {"id": identifier})
                await session.commit()
            await session.rollback()

    for statement, identifier in (
        ("UPDATE pricing_versions SET version_number = 99 WHERE id = :id", version_uuid),
        ("DELETE FROM pricing_versions WHERE id = :id", version_uuid),
        ("UPDATE pricing_components SET amount_rial = 1 WHERE id = :id", component_uuid),
        ("DELETE FROM pricing_components WHERE id = :id", component_uuid),
    ):
        client.portal.call(reject_mutation, statement, identifier)

import asyncio
from datetime import UTC, date, datetime
from typing import Any, cast
from uuid import UUID

import pytest
from fastapi.testclient import TestClient as FastAPITestClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from classco.core.errors import AppError
from classco.modules.finance.models import (
    CustomerCreditAccount,
    EntitlementAccount,
    EntitlementGrant,
    EntitlementMovement,
    EntitlementOperation,
    ExternalRefundSettlement,
    FinancialJournal,
    FinancialJournalLine,
    PackagePurchase,
    Payment,
    PaymentAllocation,
    Refund,
    RefundSourceAllocation,
)


class TestClient(FastAPITestClient):
    app: Any
    portal: Any


def csrf_headers(client: TestClient, key: str) -> dict[str, str]:
    return {"X-CSRF-Token": client.cookies["classco_csrf"], "Idempotency-Key": key}


def register(client: TestClient) -> dict[str, Any]:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"finance-{id(client)}-{datetime.now(UTC).timestamp()}@example.com",
            "password": "correct horse battery staple",
            "display_name": "Finance Teacher",
            "tenant_name": "Finance Tenant",
        },
    )
    assert response.status_code == 201, response.text
    return cast(dict[str, Any], response.json())


def payment_payload(amount: int = 100_000, student_id: str | None = None) -> dict[str, Any]:
    payload = {
        "amount_rial": amount,
        "method": "cash",
        "payer": "Ariel",
        "received_at": "2026-12-30T10:00:00Z",
    }
    if student_id is not None:
        payload["student_id"] = student_id
    return payload


def prepare_allocatable_payment(client: TestClient, amount: int = 100_000) -> tuple[str, str]:
    register(client)
    plan = client.post(
        "/api/v1/pricing-plans",
        headers=csrf_headers(client, "allocation-plan"),
        json={"name": "Allocation race plan"},
    ).json()
    version = client.post(
        f"/api/v1/pricing-plans/{plan['id']}/versions",
        headers=csrf_headers(client, "allocation-version"),
        json={"effective_from": "2026-01-01"},
    ).json()
    component = client.post(
        f"/api/v1/pricing-versions/{version['id']}/components",
        headers=csrf_headers(client, "allocation-component"),
        json={"name": "Allocation session", "model": "per_session", "amount_rial": amount},
    )
    assert component.status_code == 201, component.text
    suggestion = client.post(
        "/api/v1/charge-suggestions",
        headers=csrf_headers(client, "allocation-suggestion"),
        json={"version_id": version["id"], "planned_minutes": 60},
    )
    assert suggestion.status_code == 201, suggestion.text
    approved = client.post(
        f"/api/v1/charge-suggestions/{suggestion.json()['id']}/approve",
        headers=csrf_headers(client, "allocation-approval"),
        json={"reason": "Allocation race"},
    )
    assert approved.status_code == 200, approved.text
    payment = client.post(
        "/api/v1/payments",
        headers=csrf_headers(client, "allocation-payment"),
        json=payment_payload(amount),
    )
    assert payment.status_code == 201, payment.text
    return payment.json()["id"], approved.json()["id"]


async def allocation_identity(session: AsyncSession) -> tuple[Any, Any, Any]:
    from classco.modules.identity.models import Membership, Tenant, UserAccount

    user = await session.scalar(
        select(UserAccount)
        .where(UserAccount.email.like("finance-%@example.com"))
        .order_by(UserAccount.created_at.desc())
    )
    assert user is not None
    membership = await session.scalar(select(Membership).where(Membership.user_id == user.id))
    assert membership is not None
    tenant = await session.get(Tenant, membership.tenant_id)
    assert tenant is not None
    return user, tenant, membership

async def insert_direct_ordinary_refund(
    factory: async_sessionmaker[AsyncSession],
    payment_id: UUID,
    amount_rial: int,
    idempotency_key: str,
    commit: bool = True,
) -> str:
    async with factory() as session:
        user, tenant, _ = await allocation_identity(session)
        session.add(
            Refund(
                tenant_id=tenant.id,
                payment_id=payment_id,
                amount_rial=amount_rial,
                reason="Direct ordinary refund cap test",
                status="posted",
                idempotency_key=idempotency_key,
                request_hash=(idempotency_key[:1] or "x") * 64,
                created_by_user_id=user.id,
                created_at=datetime.now(UTC),
            )
        )
        try:
            await session.flush()
            if commit:
                await session.commit()
            else:
                await session.rollback()
            return "accepted"
        except IntegrityError:
            await session.rollback()
            return "rejected"


async def persisted_refunds(
    factory: async_sessionmaker[AsyncSession],
    payment_id: UUID,
    tenant_id: UUID | None = None,
) -> list[Refund]:
    async with factory() as session:
        statement = select(Refund).where(Refund.payment_id == payment_id)
        if tenant_id is not None:
            statement = statement.where(Refund.tenant_id == tenant_id)
        return list(await session.scalars(statement.order_by(Refund.created_at, Refund.id)))


def prepare_package_refund_case(client: TestClient) -> tuple[str, str]:
    register(client)
    student = client.post(
        "/api/v1/students",
        headers=csrf_headers(client, "package-race-student"),
        json={"full_name": "Package Race Owner"},
    ).json()
    teaching_class = client.post(
        "/api/v1/classes",
        headers=csrf_headers(client, "package-race-class"),
        json={"title": "Package Race Class", "subject": "Math", "start_date": "2026-01-01"},
    ).json()
    enrollment = client.post(
        f"/api/v1/classes/{teaching_class['id']}/enrollments",
        headers=csrf_headers(client, "package-race-enrollment"),
        json={"student_id": student["id"]},
    ).json()
    payment = client.post(
        "/api/v1/payments",
        headers=csrf_headers(client, "package-race-payment"),
        json=payment_payload(100_000, student["id"]),
    ).json()
    plan = client.post(
        "/api/v1/pricing-plans",
        headers=csrf_headers(client, "package-race-plan"),
        json={"name": "Package race plan"},
    ).json()
    version = client.post(
        f"/api/v1/pricing-plans/{plan['id']}/versions",
        headers=csrf_headers(client, "package-race-version"),
        json={"effective_from": "2026-01-01"},
    ).json()
    component = client.post(
        f"/api/v1/pricing-versions/{version['id']}/components",
        headers=csrf_headers(client, "package-race-component"),
        json={
            "name": "Two sessions",
            "model": "package_sessions",
            "amount_rial": 100_000,
            "included_sessions": 2,
        },
    ).json()
    purchase = client.post(
        "/api/v1/package-purchases",
        headers=csrf_headers(client, "package-race-purchase"),
        json={
            "pricing_version_id": version["id"],
            "component_id": component["id"],
            "student_id": student["id"],
            "enrollment_id": enrollment["id"],
            "payment_id": payment["id"],
        },
    )
    assert purchase.status_code == 201, purchase.text
    return payment["id"], purchase.json()["id"]


def prepare_entitlement_package(
    client: TestClient,
    prefix: str,
    expires_at: str | None = None,
    included_sessions: int = 2,
    register_account: bool = True,
    student_id: str | None = None,
    enrollment_id: str | None = None,
) -> dict[str, str]:
    if register_account:
        register(client)
    if student_id is None or enrollment_id is None:
        student = client.post(
            "/api/v1/students",
            headers=csrf_headers(client, f"{prefix}-student"),
            json={"full_name": f"{prefix} owner"},
        ).json()
        teaching_class = client.post(
            "/api/v1/classes",
            headers=csrf_headers(client, f"{prefix}-class"),
            json={"title": f"{prefix} class", "subject": "Math", "start_date": "2026-01-01"},
        ).json()
        enrollment = client.post(
            f"/api/v1/classes/{teaching_class['id']}/enrollments",
            headers=csrf_headers(client, f"{prefix}-enrollment"),
            json={"student_id": student["id"]},
        )
        assert enrollment.status_code == 201, enrollment.text
        student_id = student["id"]
        enrollment_id = enrollment.json()["id"]
    else:
        teaching_class = {"id": ""}
    assert student_id is not None
    assert enrollment_id is not None
    plan = client.post(
        "/api/v1/pricing-plans",
        headers=csrf_headers(client, f"{prefix}-plan"),
        json={"name": f"{prefix} plan"},
    ).json()
    version = client.post(
        f"/api/v1/pricing-plans/{plan['id']}/versions",
        headers=csrf_headers(client, f"{prefix}-version"),
        json={"effective_from": "2026-01-01"},
    ).json()
    component = client.post(
        f"/api/v1/pricing-versions/{version['id']}/components",
        headers=csrf_headers(client, f"{prefix}-component"),
        json={
            "name": f"{prefix} sessions",
            "model": "package_sessions",
            "amount_rial": 0,
            "included_sessions": included_sessions,
        },
    )
    assert component.status_code == 201, component.text
    payload: dict[str, str] = {
        "pricing_version_id": version["id"],
        "component_id": component.json()["id"],
        "student_id": student_id,
        "enrollment_id": enrollment_id,
    }
    if expires_at is not None:
        payload["expires_at"] = expires_at
    purchase = client.post(
        "/api/v1/package-purchases",
        headers=csrf_headers(client, f"{prefix}-purchase"),
        json=payload,
    )
    assert purchase.status_code == 201, purchase.text
    return {
        "student_id": student_id,
        "class_id": teaching_class["id"],
        "enrollment_id": enrollment_id,
        "purchase_id": purchase.json()["id"],
    }


def prepare_multi_allocated_payment(client: TestClient) -> tuple[str, str, str, str]:
    register(client)
    student = client.post(
        "/api/v1/students",
        headers=csrf_headers(client, "multi-refund-student"),
        json={"full_name": "Multi Refund Owner"},
    ).json()
    teaching_class = client.post(
        "/api/v1/classes",
        headers=csrf_headers(client, "multi-refund-class"),
        json={"title": "Multi Refund Class", "subject": "Math", "start_date": "2026-01-01"},
    ).json()
    enrollment = client.post(
        f"/api/v1/classes/{teaching_class['id']}/enrollments",
        headers=csrf_headers(client, "multi-refund-enrollment"),
        json={"student_id": student["id"]},
    ).json()
    plan = client.post(
        "/api/v1/pricing-plans",
        headers=csrf_headers(client, "multi-refund-plan"),
        json={"name": "Multi Refund Plan"},
    ).json()
    version = client.post(
        f"/api/v1/pricing-plans/{plan['id']}/versions",
        headers=csrf_headers(client, "multi-refund-version"),
        json={"effective_from": "2026-01-01"},
    ).json()
    client.post(
        f"/api/v1/pricing-versions/{version['id']}/components",
        headers=csrf_headers(client, "multi-refund-component"),
        json={"name": "Multi Refund Session", "model": "per_session", "amount_rial": 40_000},
    ).json()
    charge_ids: list[str] = []
    for suffix in ("one", "two"):
        suggestion = client.post(
            "/api/v1/charge-suggestions",
            headers=csrf_headers(client, f"multi-refund-suggestion-{suffix}"),
            json={
                "version_id": version["id"],
                "planned_minutes": 60,
                "student_id": student["id"],
            },
        ).json()
        charge = client.post(
            f"/api/v1/charge-suggestions/{suggestion['id']}/approve",
            headers=csrf_headers(client, f"multi-refund-approval-{suffix}"),
            json={"reason": "Multi-source refund"},
        ).json()
        posted = client.post(
            f"/api/v1/charges/{charge['id']}/post",
            headers=csrf_headers(client, f"multi-refund-post-{suffix}"),
        )
        assert posted.status_code == 200, posted.text
        charge_ids.append(charge["id"])
    payment = client.post(
        "/api/v1/payments",
        headers=csrf_headers(client, "multi-refund-payment"),
        json=payment_payload(100_000, student["id"]),
    ).json()
    for suffix, charge_id in zip(("one", "two"), charge_ids, strict=True):
        allocation = client.post(
            f"/api/v1/payments/{payment['id']}/allocations",
            headers=csrf_headers(client, f"multi-refund-allocation-{suffix}"),
            json={"charge_id": charge_id, "amount_rial": 40_000},
        )
        assert allocation.status_code == 201, allocation.text
    return payment["id"], student["id"], enrollment["id"], charge_ids[0]


@pytest.mark.integration
def test_payment_posts_balanced_immutable_journal(client: TestClient) -> None:
    register(client)
    response = client.post(
        "/api/v1/payments",
        headers=csrf_headers(client, "payment-1"),
        json=payment_payload(),
    )
    assert response.status_code == 201, response.text
    payment_id = UUID(response.json()["id"])
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def verify() -> None:
        async with factory() as session:
            journal = await session.scalar(
                select(FinancialJournal).where(
                    FinancialJournal.payment_id == payment_id,
                    FinancialJournal.entry_type == "payment",
                )
            )
            assert journal is not None and journal.status == "posted"
            lines = list(
                await session.scalars(
                    select(FinancialJournalLine).where(
                        FinancialJournalLine.journal_id == journal.id
                    )
                )
            )
            assert sum(line.amount_rial for line in lines if line.direction == "debit") == 100_000
            assert sum(line.amount_rial for line in lines if line.direction == "credit") == 100_000
            with pytest.raises(ProgrammingError):
                await session.execute(
                    text("UPDATE financial_journals SET description = 'changed' WHERE id = :id"),
                    {"id": journal.id},
                )
                await session.commit()

    client.portal.call(verify)


@pytest.mark.integration
def test_m6_schema_matches_orm_nullability_and_credit_allocation_shape(client: TestClient) -> None:
    register(client)
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def verify() -> None:
        async with factory() as session:
            package_enrollment = await session.scalar(
                text(
                    "SELECT is_nullable FROM information_schema.columns WHERE "
                    "table_name = 'package_purchases' AND column_name = 'enrollment_id'"
                )
            )
            allocation_payment = await session.scalar(
                text(
                    "SELECT is_nullable FROM information_schema.columns WHERE "
                    "table_name = 'payment_allocations' AND column_name = 'payment_id'"
                )
            )
            allocation_credit = await session.scalar(
                text(
                    "SELECT is_nullable FROM information_schema.columns WHERE "
                    "table_name = 'payment_allocations' AND column_name = 'credit_account_id'"
                )
            )
            assert package_enrollment == "NO"
            assert allocation_payment == "YES"
            assert allocation_credit == "YES"
            student_fk = await session.scalar(
                text(
                    "SELECT 1 FROM pg_constraint WHERE conname = "
                    "'fk_payment_student_tenant'"
                )
            )
            assert student_fk == 1

    client.portal.call(verify)


@pytest.mark.integration
def test_payment_student_tenant_fk_rejects_cross_tenant_reference(client: TestClient) -> None:
    register(client)
    student = client.post(
        "/api/v1/students",
        headers=csrf_headers(client, "fk-student"),
        json={"full_name": "Tenant A Student"},
    ).json()
    register(client)
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def verify() -> None:
        async with factory() as session:
            user, tenant, _ = await allocation_identity(session)
            payment = Payment(
                tenant_id=tenant.id,
                student_id=UUID(student["id"]),
                amount_rial=1_000,
                currency="IRR",
                method="cash",
                status="posted",
                idempotency_key="cross-tenant-payment",
                request_hash="0" * 64,
                received_at=datetime.now(UTC),
                posted_at=datetime.now(UTC),
                created_by_user_id=user.id,
            )
            session.add(payment)
            with pytest.raises(IntegrityError):
                await session.flush()
            await session.rollback()

    client.portal.call(verify)


@pytest.mark.integration
def test_payment_idempotency_and_concurrent_creation(client: TestClient) -> None:
    register(client)
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def create_once() -> UUID:
        async with factory() as session:
            from classco.modules.finance.schemas import PaymentCreate
            from classco.modules.finance.service import create_payment
            from classco.modules.identity.models import Membership, Tenant, UserAccount

            user = await session.scalar(
                select(UserAccount)
                .where(UserAccount.email.like("finance-%@example.com"))
                .order_by(UserAccount.created_at.desc())
            )
            assert user is not None
            membership = await session.scalar(
                select(Membership).where(Membership.user_id == user.id)
            )
            assert membership is not None
            tenant = await session.get(Tenant, membership.tenant_id)
            assert tenant is not None
            payload = PaymentCreate.model_validate(payment_payload(50_000))
            payment = await create_payment(
                session, (user, tenant, membership), payload, "same-payment-key"
            )
            await session.commit()
            return payment.id

    ids = client.portal.call(lambda: asyncio.gather(create_once(), create_once()))
    assert ids[0] == ids[1]

    async def verify() -> None:
        async with factory() as session:
            tenant_id = (await allocation_identity(session))[1].id
            payments = list(
                await session.scalars(
                    select(Payment).where(
                        Payment.tenant_id == tenant_id,
                        Payment.idempotency_key == "same-payment-key",
                    )
                )
            )
            assert len(payments) == 1
            assert payments[0].id == ids[0]
            assert payments[0].amount_rial == 50_000

    client.portal.call(verify)


@pytest.mark.integration
def test_payment_concurrent_same_key_conflicts_on_payload(client: TestClient) -> None:
    register(client)
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def create_once(amount: int) -> str:
        from classco.modules.finance.schemas import PaymentCreate
        from classco.modules.finance.service import create_payment

        async with factory() as session:
            identity = await allocation_identity(session)
            try:
                payment = await create_payment(
                    session,
                    identity,
                    PaymentCreate.model_validate(payment_payload(amount)),
                    "payment-conflict-key",
                )
                await session.commit()
                return str(payment.id)
            except AppError as error:
                await session.rollback()
                return error.code

    results = client.portal.call(lambda: asyncio.gather(create_once(50_000), create_once(60_000)))
    assert sum(result.startswith("IDEMPOTENCY_CONFLICT") for result in results) == 1


@pytest.mark.integration
def test_package_purchase_concurrent_same_key_is_idempotent(client: TestClient) -> None:
    package = prepare_entitlement_package(client, "package-purchase-race")
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def purchase_once() -> UUID:
        from classco.modules.finance.schemas import PackagePurchaseCreate
        from classco.modules.finance.service import purchase_package

        async with factory() as session:
            identity = await allocation_identity(session)
            existing = await session.get(PackagePurchase, UUID(package["purchase_id"]))
            assert existing is not None
            purchase = await purchase_package(
                session,
                identity,
                PackagePurchaseCreate(
                    pricing_version_id=existing.pricing_version_id,
                    component_id=existing.component_id,
                    student_id=UUID(package["student_id"]),
                    enrollment_id=UUID(package["enrollment_id"]),
                ),
                "package-concurrent-key",
            )
            await session.commit()
            return purchase.id

    ids = client.portal.call(lambda: asyncio.gather(purchase_once(), purchase_once()))
    assert ids[0] == ids[1]

    async def verify() -> None:
        async with factory() as session:
            tenant_id = (await allocation_identity(session))[1].id
            purchases = list(
                await session.scalars(
                    select(PackagePurchase).where(
                        PackagePurchase.tenant_id == tenant_id,
                        PackagePurchase.idempotency_key == "package-concurrent-key"
                    )
                )
            )
            assert len(purchases) == 1
            grants = list(
                await session.scalars(
                    select(EntitlementGrant).where(
                        EntitlementGrant.tenant_id == tenant_id,
                        EntitlementGrant.purchase_id == purchases[0].id
                    )
                )
            )
            assert len(grants) == 1
            movements = list(
                await session.scalars(
                    select(EntitlementMovement).where(
                        EntitlementMovement.operation_id.in_(
                            select(EntitlementOperation.id).where(
                                EntitlementOperation.tenant_id == tenant_id,
                                EntitlementOperation.idempotency_key
                                == "package-concurrent-key:grant"
                            )
                        )
                    )
                )
            )
            assert len(movements) == 1
            accounts = list(
                await session.scalars(
                    select(EntitlementAccount).where(
                        EntitlementAccount.tenant_id == tenant_id,
                        EntitlementAccount.enrollment_id
                        == UUID(package["enrollment_id"])
                    )
                )
            )
            assert len(accounts) == 1
            journals = list(
                await session.scalars(
                    select(FinancialJournal).where(
                        FinancialJournal.tenant_id == tenant_id,
                        FinancialJournal.idempotency_key == "package-concurrent-key:payment",
                    )
                )
            )
            assert len(journals) == 0

    client.portal.call(verify)


@pytest.mark.integration
def test_package_purchase_same_key_conflicts_on_payload_without_duplicates(
    client: TestClient,
) -> None:
    package = prepare_entitlement_package(client, "package-purchase-conflict")
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def create(expires_at: date | None) -> str:
        from classco.modules.finance.schemas import PackagePurchaseCreate
        from classco.modules.finance.service import purchase_package

        async with factory() as session:
            identity = await allocation_identity(session)
            existing = await session.get(PackagePurchase, UUID(package["purchase_id"]))
            assert existing is not None
            try:
                purchase = await purchase_package(
                    session,
                    identity,
                    PackagePurchaseCreate(
                        pricing_version_id=existing.pricing_version_id,
                        component_id=existing.component_id,
                        student_id=UUID(package["student_id"]),
                        enrollment_id=UUID(package["enrollment_id"]),
                        expires_at=expires_at,
                    ),
                    "package-payload-conflict-key",
                )
                await session.commit()
                return str(purchase.id)
            except AppError as error:
                await session.rollback()
                return error.code

    first = client.portal.call(lambda: create(None))
    second = client.portal.call(lambda: create(date(2027, 1, 1)))
    assert not first.startswith("IDEMPOTENCY_CONFLICT")
    assert second == "IDEMPOTENCY_CONFLICT"

    async def verify() -> None:
        async with factory() as session:
            tenant_id = (await allocation_identity(session))[1].id
            assert (
                await session.scalar(
                    select(func.count(PackagePurchase.id)).where(
                        PackagePurchase.tenant_id == tenant_id,
                        PackagePurchase.idempotency_key == "package-payload-conflict-key",
                    )
                )
                == 1
            )
            assert (
                await session.scalar(
                    select(func.count(EntitlementGrant.id)).where(
                        EntitlementGrant.tenant_id == tenant_id,
                        EntitlementGrant.purchase_id
                        == select(PackagePurchase.id)
                        .where(
                            PackagePurchase.tenant_id == tenant_id,
                            PackagePurchase.idempotency_key == "package-payload-conflict-key",
                        )
                        .scalar_subquery(),
                    )
                )
                == 1
            )
            operation_ids = select(EntitlementOperation.id).where(
                EntitlementOperation.tenant_id == tenant_id,
                EntitlementOperation.idempotency_key == "package-payload-conflict-key:grant",
            )
            assert (
                await session.scalar(
                    select(func.count(EntitlementMovement.id)).where(
                        EntitlementMovement.tenant_id == tenant_id,
                        EntitlementMovement.operation_id.in_(operation_ids),
                    )
                )
                == 1
            )
            assert (
                await session.scalar(
                    select(func.count(FinancialJournal.id)).where(
                        FinancialJournal.tenant_id == tenant_id,
                        FinancialJournal.idempotency_key
                        == "package-payload-conflict-key:payment",
                    )
                )
                == 0
            )

    client.portal.call(verify)


@pytest.mark.integration
def test_package_purchase_concurrent_same_key_conflict_is_atomic(client: TestClient) -> None:
    package = prepare_entitlement_package(client, "package-concurrent-conflict")
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def create(expires_at: date | None) -> str:
        from classco.modules.finance.schemas import PackagePurchaseCreate
        from classco.modules.finance.service import purchase_package

        async with factory() as session:
            identity = await allocation_identity(session)
            existing = await session.get(PackagePurchase, UUID(package["purchase_id"]))
            assert existing is not None
            try:
                purchase = await purchase_package(
                    session,
                    identity,
                    PackagePurchaseCreate(
                        pricing_version_id=existing.pricing_version_id,
                        component_id=existing.component_id,
                        student_id=UUID(package["student_id"]),
                        enrollment_id=UUID(package["enrollment_id"]),
                        expires_at=expires_at,
                    ),
                    "package-concurrent-conflict-key",
                )
                await session.commit()
                return str(purchase.id)
            except AppError as error:
                await session.rollback()
                return error.code

    results = client.portal.call(
        lambda: asyncio.gather(create(None), create(date(2027, 1, 1)))
    )
    assert sum(result == "IDEMPOTENCY_CONFLICT" for result in results) == 1
    assert sum(result != "IDEMPOTENCY_CONFLICT" for result in results) == 1


@pytest.mark.integration
def test_paid_package_purchase_concurrent_same_key_has_one_balanced_journal(
    client: TestClient,
) -> None:
    payment_id, purchase_id = prepare_package_refund_case(client)
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory
    package_payload = client.portal.call(
        _get_package_purchase_payload, factory, UUID(purchase_id)
    )
    payment = client.post(
        "/api/v1/payments",
        headers=csrf_headers(client, "paid-package-second-payment"),
        json=payment_payload(200_000, package_payload["student_id"]),
    )
    assert payment.status_code == 201, payment.text

    async def purchase_once() -> UUID:
        from classco.modules.finance.schemas import PackagePurchaseCreate
        from classco.modules.finance.service import purchase_package

        async with factory() as session:
            identity = await allocation_identity(session)
            existing = await session.get(PackagePurchase, UUID(purchase_id))
            assert existing is not None
            purchase = await purchase_package(
                session,
                identity,
                PackagePurchaseCreate(
                    pricing_version_id=existing.pricing_version_id,
                    component_id=existing.component_id,
                    student_id=existing.student_id,
                    enrollment_id=existing.enrollment_id,
                    payment_id=UUID(payment.json()["id"]),
                ),
                "paid-package-concurrent-key",
            )
            await session.commit()
            return purchase.id

    ids = client.portal.call(lambda: asyncio.gather(purchase_once(), purchase_once()))
    assert ids[0] == ids[1]

    async def verify() -> None:
        async with factory() as session:
            tenant_id = (await allocation_identity(session))[1].id
            journals = list(
                await session.scalars(
                    select(FinancialJournal).where(
                        FinancialJournal.tenant_id == tenant_id,
                        FinancialJournal.idempotency_key == "paid-package-concurrent-key:payment",
                    )
                )
            )
            assert len(journals) == 1
            lines = list(
                await session.scalars(
                    select(FinancialJournalLine).where(
                        FinancialJournalLine.journal_id == journals[0].id
                    )
                )
            )
            assert {(line.account, line.direction, line.amount_rial) for line in lines} == {
                ("customer_credit", "debit", 100_000),
                ("revenue", "credit", 100_000),
            }

    client.portal.call(verify)


@pytest.mark.integration
def test_paid_package_purchase_rolls_back_all_artifacts_on_late_failure(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    payment_id, purchase_id = prepare_package_refund_case(client)
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory
    package_payload = client.portal.call(
        _get_package_purchase_payload, factory, UUID(purchase_id)
    )
    import classco.modules.finance.service as finance_service

    payment = client.post(
        "/api/v1/payments",
        headers=csrf_headers(client, "paid-package-rollback-payment"),
        json=payment_payload(200_000, package_payload["student_id"]),
    )
    assert payment.status_code == 201, payment.text
    payment_id = payment.json()["id"]

    async def fail_journal(*args: object, **kwargs: object) -> None:
        raise AppError("TEST_PACKAGE_JOURNAL_FAILURE", "forced package journal failure", 500)

    monkeypatch.setattr(finance_service, "_post_journal", fail_journal)

    async def attempt() -> None:
        from classco.modules.finance.schemas import PackagePurchaseCreate
        from classco.modules.finance.service import purchase_package

        async with factory() as session:
            identity = await allocation_identity(session)
            existing = await session.get(PackagePurchase, UUID(purchase_id))
            assert existing is not None
            with pytest.raises(AppError, match="forced package journal failure"):
                await purchase_package(
                    session,
                    identity,
                    PackagePurchaseCreate(
                        pricing_version_id=existing.pricing_version_id,
                        component_id=existing.component_id,
                        student_id=existing.student_id,
                        enrollment_id=existing.enrollment_id,
                        payment_id=UUID(payment_id),
                    ),
                    "paid-package-rollback-key",
                )
            await session.rollback()

    client.portal.call(attempt)

    async def verify() -> None:
        async with factory() as session:
            tenant_id = (await allocation_identity(session))[1].id
            purchase = await session.scalar(
                select(PackagePurchase).where(
                    PackagePurchase.tenant_id == tenant_id,
                    PackagePurchase.idempotency_key == "paid-package-rollback-key",
                )
            )
            assert purchase is None
            assert (
                await session.scalar(
                    select(func.count(FinancialJournal.id)).where(
                        FinancialJournal.tenant_id == tenant_id,
                        FinancialJournal.idempotency_key == "paid-package-rollback-key:payment",
                    )
                )
                == 0
            )

    client.portal.call(verify)


@pytest.mark.integration
def test_ordinary_refunds_concurrent_same_key_are_idempotent(client: TestClient) -> None:
    payment_id, _, _, _ = prepare_multi_allocated_payment(client)
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def refund_once() -> str:
        from classco.modules.finance.schemas import RefundCreate
        from classco.modules.finance.service import refund_payment

        async with factory() as session:
            identity = await allocation_identity(session)
            refund = await refund_payment(
                session,
                identity,
                UUID(payment_id),
                RefundCreate(amount_rial=70_000, reason="Concurrent refund"),
                "ordinary-concurrent-key",
            )
            await session.commit()
            return str(refund.id)

    ids = client.portal.call(lambda: asyncio.gather(refund_once(), refund_once()))
    assert ids[0] == ids[1]

    async def verify() -> None:
        async with factory() as session:
            tenant_id = (await allocation_identity(session))[1].id
            assert (
                await session.scalar(
                    select(func.count(Refund.id)).where(
                        Refund.tenant_id == tenant_id,
                        Refund.idempotency_key == "ordinary-concurrent-key",
                    )
                )
                == 1
            )
            assert (
                await session.scalar(
                    select(func.sum(RefundSourceAllocation.amount_rial)).where(
                        RefundSourceAllocation.tenant_id == tenant_id
                    )
                )
                == 70_000
            )
            journal = await session.scalar(
                select(FinancialJournal).where(
                    FinancialJournal.tenant_id == tenant_id,
                    FinancialJournal.refund_id == UUID(ids[0]),
                )
            )
            assert journal is not None
            lines = list(
                await session.scalars(
                    select(FinancialJournalLine).where(
                        FinancialJournalLine.journal_id == journal.id
                    )
                )
            )
            assert sum(line.amount_rial for line in lines if line.direction == "debit") == 70_000
            assert sum(line.amount_rial for line in lines if line.direction == "credit") == 70_000

    client.portal.call(verify)


@pytest.mark.integration
def test_ordinary_refunds_concurrent_conflict_and_balance_races(client: TestClient) -> None:
    payment_id, _, _, _ = prepare_multi_allocated_payment(client)
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def refund_once(amount: int, key: str) -> str:
        from classco.modules.finance.schemas import RefundCreate
        from classco.modules.finance.service import refund_payment

        async with factory() as session:
            identity = await allocation_identity(session)
            try:
                refund = await refund_payment(
                    session,
                    identity,
                    UUID(payment_id),
                    RefundCreate(amount_rial=amount, reason="Concurrent refund race"),
                    key,
                )
                await session.commit()
                return str(refund.id)
            except AppError as error:
                await session.rollback()
                return error.code

    conflict = client.portal.call(
        lambda: asyncio.gather(
            refund_once(30_000, "ordinary-conflict-key"),
            refund_once(40_000, "ordinary-conflict-key"),
        )
    )
    assert sum(result == "IDEMPOTENCY_CONFLICT" for result in conflict) == 1

    limited = client.portal.call(
        lambda: asyncio.gather(
            refund_once(70_000, "ordinary-balance-key-one"),
            refund_once(70_000, "ordinary-balance-key-two"),
        )
    )
    assert sum(result == "REFUND_EXCEEDS_REMAINDER" for result in limited) == 1


@pytest.mark.integration
def test_refund_source_cap_rejects_direct_over_allocation_write(client: TestClient) -> None:
    payment_id, _, _, _ = prepare_multi_allocated_payment(client)
    partial = client.post(
        f"/api/v1/payments/{payment_id}/refunds",
        headers=csrf_headers(client, "direct-cap-existing-refund"),
        json={"amount_rial": 20_000, "reason": "Cap test"},
    )
    assert partial.status_code == 201, partial.text
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def attempt_invalid_write() -> None:
        async with factory() as session:
            user, tenant, _ = await allocation_identity(session)
            source = await session.scalar(
                select(RefundSourceAllocation).where(
                    RefundSourceAllocation.tenant_id == tenant.id
                )
            )
            assert source is not None
            refund = Refund(
                tenant_id=tenant.id,
                payment_id=UUID(payment_id),
                amount_rial=21_000,
                reason="Direct cap test",
                status="posted",
                idempotency_key="direct-cap-invalid-refund",
                request_hash="2" * 64,
                created_by_user_id=user.id,
                created_at=datetime.now(UTC),
            )
            session.add(refund)
            await session.flush()
            session.add(
                RefundSourceAllocation(
                    tenant_id=tenant.id,
                    refund_id=refund.id,
                    payment_allocation_id=source.payment_allocation_id,
                    source_journal_line_id=source.source_journal_line_id,
                    amount_rial=21_000,
                    created_at=datetime.now(UTC),
                )
            )
            with pytest.raises(IntegrityError):
                await session.flush()
            await session.rollback()

    client.portal.call(attempt_invalid_write)

@pytest.mark.integration
def test_database_ordinary_refund_cap_accepts_valid_rows_and_rejects_excess(
    client: TestClient,
) -> None:
    register(client)
    payment = client.post(
        "/api/v1/payments",
        headers=csrf_headers(client, "ordinary-cap-payment"),
        json=payment_payload(100_000),
    )
    assert payment.status_code == 201, payment.text
    payment_id = UUID(payment.json()["id"])
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    assert client.portal.call(
        insert_direct_ordinary_refund,
        factory,
        payment_id,
        40_000,
        "ordinary-cap-one",
    ) == "accepted"
    assert client.portal.call(
        insert_direct_ordinary_refund,
        factory,
        payment_id,
        60_000,
        "ordinary-cap-two",
    ) == "accepted"
    assert client.portal.call(
        insert_direct_ordinary_refund,
        factory,
        payment_id,
        1,
        "ordinary-cap-three",
    ) == "rejected"
    refunds = client.portal.call(persisted_refunds, factory, payment_id)
    assert len(refunds) == 2
    assert sum(refund.amount_rial for refund in refunds) == 100_000
    assert {refund.idempotency_key for refund in refunds} == {
        "ordinary-cap-one",
        "ordinary-cap-two",
    }

@pytest.mark.integration
def test_database_ordinary_refund_cap_serializes_concurrent_inserts(client: TestClient) -> None:
    register(client)
    payment = client.post(
        "/api/v1/payments",
        headers=csrf_headers(client, "ordinary-cap-race-payment"),
        json=payment_payload(100_000),
    )
    assert payment.status_code == 201, payment.text
    payment_id = UUID(payment.json()["id"])
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory
    results = client.portal.call(
        lambda: asyncio.gather(
            insert_direct_ordinary_refund(
                factory, payment_id, 60_000, "ordinary-cap-race-one"
            ),
            insert_direct_ordinary_refund(
                factory, payment_id, 60_000, "ordinary-cap-race-two"
            ),
        )
    )
    assert sorted(results) == ["accepted", "rejected"]
    refunds = client.portal.call(persisted_refunds, factory, payment_id)
    assert len(refunds) == 1
    assert sum(refund.amount_rial for refund in refunds) == 60_000

@pytest.mark.integration
def test_database_ordinary_refund_cap_rollback_releases_capacity(client: TestClient) -> None:
    register(client)
    payment = client.post(
        "/api/v1/payments",
        headers=csrf_headers(client, "ordinary-cap-rollback-payment"),
        json=payment_payload(100_000),
    )
    assert payment.status_code == 201, payment.text
    payment_id = UUID(payment.json()["id"])
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def insert_then_rollback() -> None:
        async with factory() as session:
            user, tenant, _ = await allocation_identity(session)
            session.add(
                Refund(
                    tenant_id=tenant.id,
                    payment_id=payment_id,
                    amount_rial=60_000,
                    reason="Rolled back ordinary refund",
                    status="posted",
                    idempotency_key="ordinary-cap-rollback",
                    request_hash="r" * 64,
                    created_by_user_id=user.id,
                    created_at=datetime.now(UTC),
                )
            )
            await session.flush()
            await session.rollback()

    client.portal.call(insert_then_rollback)
    assert client.portal.call(
        insert_direct_ordinary_refund,
        factory,
        payment_id,
        60_000,
        "ordinary-cap-after-rollback",
    ) == "accepted"
    refunds = client.portal.call(persisted_refunds, factory, payment_id)
    assert len(refunds) == 1
    assert refunds[0].idempotency_key == "ordinary-cap-after-rollback"
    assert sum(refund.amount_rial for refund in refunds) == 60_000

@pytest.mark.integration
def test_database_ordinary_refund_cap_is_tenant_scoped(client: TestClient) -> None:
    register(client)
    payment = client.post(
        "/api/v1/payments",
        headers=csrf_headers(client, "ordinary-cap-tenant-payment"),
        json=payment_payload(100_000),
    )
    assert payment.status_code == 201, payment.text
    payment_id = UUID(payment.json()["id"])
    register(client)
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def current_tenant_id() -> UUID:
        async with factory() as session:
            tenant_id = (await allocation_identity(session))[1].id
            assert isinstance(tenant_id, UUID)
            return tenant_id

    tenant_id = client.portal.call(current_tenant_id)
    other_payment = client.post(
        "/api/v1/payments",
        headers=csrf_headers(client, "ordinary-cap-other-tenant-payment"),
        json=payment_payload(20_000),
    )
    assert other_payment.status_code == 201, other_payment.text
    other_payment_id = UUID(other_payment.json()["id"])
    assert client.portal.call(
        insert_direct_ordinary_refund,
        factory,
        other_payment_id,
        1_000,
        "ordinary-cap-other-tenant-refund",
    ) == "accepted"

    async def insert_cross_tenant_refund() -> str:
        async with factory() as session:
            user, tenant, _ = await allocation_identity(session)
            session.add(
                Refund(
                    tenant_id=tenant.id,
                    payment_id=payment_id,
                    amount_rial=1,
                    reason="Cross-tenant refund",
                    status="posted",
                    idempotency_key="ordinary-cap-cross-tenant",
                    request_hash="t" * 64,
                    created_by_user_id=user.id,
                    created_at=datetime.now(UTC),
                )
            )
            try:
                await session.flush()
            except IntegrityError:
                await session.rollback()
                return "rejected"
            await session.rollback()
            return "accepted"

    assert client.portal.call(insert_cross_tenant_refund) == "rejected"
    assert client.portal.call(persisted_refunds, factory, payment_id, tenant_id) == []
    other_tenant_refunds = client.portal.call(
        persisted_refunds,
        factory,
        other_payment_id,
        tenant_id,
    )
    assert len(other_tenant_refunds) == 1
    assert sum(refund.amount_rial for refund in other_tenant_refunds) == 1_000


@pytest.mark.integration
def test_legacy_ambiguous_refund_reserves_unmapped_source_capacity(client: TestClient) -> None:
    payment_id, _, _, charge_id = prepare_multi_allocated_payment(client)
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def create_legacy_refund() -> None:
        async with factory() as session:
            user, tenant, _ = await allocation_identity(session)
            source_journal = await session.scalar(
                select(FinancialJournal).where(
                    FinancialJournal.tenant_id == tenant.id,
                    FinancialJournal.charge_id == UUID(charge_id),
                    FinancialJournal.entry_type == "receivable",
                    FinancialJournal.status == "posted",
                )
            )
            assert source_journal is not None
            session.add(
                Refund(
                    tenant_id=tenant.id,
                    payment_id=UUID(payment_id),
                    source_charge_id=UUID(charge_id),
                    source_journal_id=source_journal.id,
                    amount_rial=20_000,
                    reason="Legacy ambiguous refund",
                    status="posted",
                    idempotency_key="legacy-ambiguous-refund",
                    request_hash="3" * 64,
                    created_by_user_id=user.id,
                    created_at=datetime.now(UTC),
                )
            )
            await session.commit()

    client.portal.call(create_legacy_refund)
    response = client.post(
        f"/api/v1/payments/{payment_id}/refunds",
        headers=csrf_headers(client, "legacy-ambiguous-follow-up"),
        json={"amount_rial": 70_000, "reason": "Conservative follow-up refund"},
    )
    assert response.status_code == 201, response.text

    async def verify() -> None:
        async with factory() as session:
            tenant_id = (await allocation_identity(session))[1].id
            assert (
                await session.scalar(
                    select(func.sum(RefundSourceAllocation.amount_rial)).where(
                        RefundSourceAllocation.tenant_id == tenant_id
                    )
                )
                == 60_000
            )

    client.portal.call(verify)


@pytest.mark.integration
def test_multi_allocation_refund_rolls_back_after_journal_failure(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    payment_id, _, _, _ = prepare_multi_allocated_payment(client)
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory
    import classco.modules.finance.service as finance_service

    async def fail_journal(*args: object, **kwargs: object) -> None:
        raise AppError("TEST_REFUND_JOURNAL_FAILURE", "forced refund journal failure", 500)

    monkeypatch.setattr(finance_service, "_post_journal", fail_journal)

    async def attempt() -> None:
        from classco.modules.finance.schemas import RefundCreate
        from classco.modules.finance.service import refund_payment

        async with factory() as session:
            identity = await allocation_identity(session)
            with pytest.raises(AppError, match="forced refund journal failure"):
                await refund_payment(
                    session,
                    identity,
                    UUID(payment_id),
                    RefundCreate(amount_rial=70_000, reason="Rollback refund"),
                    "ordinary-rollback-key",
                )
            await session.rollback()

    client.portal.call(attempt)

    async def verify() -> None:
        async with factory() as session:
            tenant_id = (await allocation_identity(session))[1].id
            assert (
                await session.scalar(
                    select(func.count(Refund.id)).where(
                        Refund.tenant_id == tenant_id,
                        Refund.idempotency_key == "ordinary-rollback-key",
                    )
                )
                == 0
            )
            assert (
                await session.scalar(
                    select(func.count(RefundSourceAllocation.id)).where(
                        RefundSourceAllocation.tenant_id == tenant_id
                    )
                )
                == 0
            )

    client.portal.call(verify)


@pytest.mark.integration
def test_package_purchase_reversed_payment_creates_no_artifacts(client: TestClient) -> None:
    package = prepare_entitlement_package(client, "package-reversed-payment")
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def create_reversed_payment() -> tuple[UUID, UUID, int, int, int, int]:
        async with factory() as session:
            user, tenant, _ = await allocation_identity(session)
            existing = await session.get(PackagePurchase, UUID(package["purchase_id"]))
            assert existing is not None
            payment = Payment(
                tenant_id=tenant.id,
                student_id=existing.student_id,
                amount_rial=1_000,
                currency="IRR",
                method="cash",
                status="reversed",
                idempotency_key="reversed-package-payment",
                request_hash="1" * 64,
                received_at=datetime.now(UTC),
                posted_at=datetime.now(UTC),
                created_by_user_id=user.id,
            )
            session.add(payment)
            await session.flush()
            counts: tuple[int, int, int, int] = (
                int(await session.scalar(select(func.count(EntitlementAccount.id))) or 0),
                int(await session.scalar(select(func.count(EntitlementGrant.id))) or 0),
                int(await session.scalar(select(func.count(EntitlementMovement.id))) or 0),
                int(await session.scalar(select(func.count(FinancialJournal.id))) or 0),
            )
            await session.commit()
            return payment.id, existing.id, *counts

    payment_id, purchase_id, accounts_before, grants_before, movements_before, journals_before = (
        client.portal.call(create_reversed_payment)
    )
    existing = client.portal.call(
        lambda: _get_package_purchase_payload(factory, purchase_id)
    )
    response = client.post(
        "/api/v1/package-purchases",
        headers=csrf_headers(client, "reversed-package-purchase"),
        json={
            "pricing_version_id": existing["pricing_version_id"],
            "component_id": existing["component_id"],
            "student_id": existing["student_id"],
            "enrollment_id": existing["enrollment_id"],
            "payment_id": str(payment_id),
        },
    )
    assert response.status_code == 409

    async def verify() -> None:
        async with factory() as session:
            assert (
                await session.scalar(select(func.count(EntitlementAccount.id))) == accounts_before
            )
            assert await session.scalar(select(func.count(EntitlementGrant.id))) == grants_before
            assert (
                await session.scalar(select(func.count(EntitlementMovement.id))) == movements_before
            )
            assert await session.scalar(select(func.count(FinancialJournal.id))) == journals_before
            assert (
                await session.scalar(
                    select(func.count(PackagePurchase.id)).where(
                        PackagePurchase.idempotency_key == "reversed-package-purchase"
                    )
                )
                == 0
            )

    client.portal.call(verify)


async def _get_package_purchase_payload(
    factory: async_sessionmaker[AsyncSession], purchase_id: UUID
) -> dict[str, str]:
    async with factory() as session:
        purchase = await session.get(PackagePurchase, purchase_id)
        assert purchase is not None
        return {
            "pricing_version_id": str(purchase.pricing_version_id),
            "component_id": str(purchase.component_id),
            "student_id": str(purchase.student_id),
            "enrollment_id": str(purchase.enrollment_id),
        }


def _prepare_two_approved_charges(client: TestClient) -> tuple[str, str]:
    register(client)
    student = client.post(
        "/api/v1/students",
        headers=csrf_headers(client, "charge-post-race-student"),
        json={"full_name": "Charge Post Race Owner"},
    ).json()
    plan = client.post(
        "/api/v1/pricing-plans",
        headers=csrf_headers(client, "charge-post-race-plan"),
        json={"name": "Charge Post Race Plan"},
    ).json()
    version = client.post(
        f"/api/v1/pricing-plans/{plan['id']}/versions",
        headers=csrf_headers(client, "charge-post-race-version"),
        json={"effective_from": "2026-01-01"},
    ).json()
    client.post(
        f"/api/v1/pricing-versions/{version['id']}/components",
        headers=csrf_headers(client, "charge-post-race-component"),
        json={"name": "Charge Post Race Session", "model": "per_session", "amount_rial": 10_000},
    ).json()
    charge_ids: list[str] = []
    for suffix in ("one", "two"):
        suggestion = client.post(
            "/api/v1/charge-suggestions",
            headers=csrf_headers(client, f"charge-post-race-suggestion-{suffix}"),
            json={
                "version_id": version["id"],
                "planned_minutes": 60,
                "student_id": student["id"],
            },
        ).json()
        charge = client.post(
            f"/api/v1/charge-suggestions/{suggestion['id']}/approve",
            headers=csrf_headers(client, f"charge-post-race-approval-{suffix}"),
            json={"reason": "Charge post idempotency"},
        ).json()
        charge_ids.append(charge["id"])
    return charge_ids[0], charge_ids[1]


@pytest.mark.integration
def test_payment_allocation_locks_and_prevents_overallocation(client: TestClient) -> None:
    register(client)
    plan = client.post(
        "/api/v1/pricing-plans",
        headers={"X-CSRF-Token": client.cookies["classco_csrf"]},
        json={"name": "Finance plan"},
    ).json()
    version = client.post(
        f"/api/v1/pricing-plans/{plan['id']}/versions",
        headers={"X-CSRF-Token": client.cookies["classco_csrf"]},
        json={"effective_from": "2026-01-01"},
    ).json()
    component = client.post(
        f"/api/v1/pricing-versions/{version['id']}/components",
        headers={"X-CSRF-Token": client.cookies["classco_csrf"]},
        json={"name": "Session", "model": "per_session", "amount_rial": 100_000},
    )
    assert component.status_code == 201
    suggestion = client.post(
        "/api/v1/charge-suggestions",
        headers=csrf_headers(client, "charge-suggestion"),
        json={"version_id": version["id"], "planned_minutes": 60},
    )
    assert suggestion.status_code == 201
    approved = client.post(
        f"/api/v1/charge-suggestions/{suggestion.json()['id']}/approve",
        headers=csrf_headers(client, "charge-approval"),
        json={"reason": "Finance allocation test"},
    )
    assert approved.status_code == 200
    payment = client.post(
        "/api/v1/payments",
        headers=csrf_headers(client, "payment-alloc"),
        json=payment_payload(100_000),
    )
    assert payment.status_code == 201
    existing_charge = UUID(approved.json()["id"])
    allocation = client.post(
        f"/api/v1/payments/{payment.json()['id']}/allocations",
        headers=csrf_headers(client, "allocation-1"),
        json={"charge_id": str(existing_charge), "amount_rial": 60_000},
    )
    assert allocation.status_code == 201, allocation.text
    over = client.post(
        f"/api/v1/payments/{payment.json()['id']}/allocations",
        headers=csrf_headers(client, "allocation-over"),
        json={"charge_id": str(existing_charge), "amount_rial": 50_000},
    )
    assert over.status_code == 409


@pytest.mark.integration
def test_payment_allocation_concurrent_same_key_is_idempotent(client: TestClient) -> None:
    payment_id, charge_id = prepare_allocatable_payment(client)
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def allocate_once() -> UUID:
        from classco.modules.finance.schemas import AllocationCreate
        from classco.modules.finance.service import allocate_payment

        async with factory() as session:
            identity = await allocation_identity(session)
            allocation = await allocate_payment(
                session,
                identity,
                UUID(payment_id),
                AllocationCreate(charge_id=UUID(charge_id), amount_rial=60_000),
                "allocation-race-key",
            )
            await session.commit()
            return allocation.id

    ids = client.portal.call(lambda: asyncio.gather(allocate_once(), allocate_once()))
    assert ids[0] == ids[1]

    async def verify() -> None:
        async with factory() as session:
            tenant_id = (await allocation_identity(session))[1].id
            allocations = list(
                await session.scalars(
                    select(PaymentAllocation).where(
                        PaymentAllocation.tenant_id == tenant_id,
                        PaymentAllocation.idempotency_key == "allocation-race-key",
                    )
                )
            )
            assert len(allocations) == 1
            assert allocations[0].id == ids[0]
            assert allocations[0].amount_rial == 60_000

    client.portal.call(verify)


@pytest.mark.integration
def test_payment_allocation_concurrent_same_key_conflicts_on_payload(client: TestClient) -> None:
    payment_id, charge_id = prepare_allocatable_payment(client)
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def allocate(amount: int) -> str:
        from classco.modules.finance.schemas import AllocationCreate
        from classco.modules.finance.service import allocate_payment

        async with factory() as session:
            identity = await allocation_identity(session)
            try:
                allocation = await allocate_payment(
                    session,
                    identity,
                    UUID(payment_id),
                    AllocationCreate(charge_id=UUID(charge_id), amount_rial=amount),
                    "allocation-conflict-key",
                )
                await session.commit()
                return str(allocation.id)
            except AppError as error:
                await session.rollback()
                return error.code

    results = client.portal.call(lambda: asyncio.gather(allocate(60_000), allocate(50_000)))
    assert sum(result.startswith("IDEMPOTENCY_CONFLICT") for result in results) == 1

    async def verify() -> None:
        async with factory() as session:
            tenant_id = (await allocation_identity(session))[1].id
            allocations = list(
                await session.scalars(
                    select(PaymentAllocation).where(
                        PaymentAllocation.tenant_id == tenant_id,
                        PaymentAllocation.idempotency_key == "allocation-conflict-key",
                    )
                )
            )
            assert len(allocations) == 1
            assert allocations[0].amount_rial == 60_000

    client.portal.call(verify)


@pytest.mark.integration
def test_payment_allocation_concurrent_different_keys_serialize_balance(client: TestClient) -> None:
    payment_id, charge_id = prepare_allocatable_payment(client)
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def allocate(key: str) -> str:
        from classco.modules.finance.schemas import AllocationCreate
        from classco.modules.finance.service import allocate_payment

        async with factory() as session:
            identity = await allocation_identity(session)
            try:
                allocation = await allocate_payment(
                    session,
                    identity,
                    UUID(payment_id),
                    AllocationCreate(charge_id=UUID(charge_id), amount_rial=60_000),
                    key,
                )
                await session.commit()
                return str(allocation.id)
            except AppError as error:
                await session.rollback()
                return error.code

    results = client.portal.call(
        lambda: asyncio.gather(allocate("allocation-balance-1"), allocate("allocation-balance-2"))
    )
    assert sum(result.startswith("PAYMENT_ALLOCATION_EXCEEDS_REMAINDER") for result in results) == 1

    async def verify() -> None:
        async with factory() as session:
            allocations = list(
                await session.scalars(
                    select(PaymentAllocation).where(
                        PaymentAllocation.payment_id == UUID(payment_id)
                    )
                )
            )
            assert len(allocations) == 1
            assert sum(allocation.amount_rial for allocation in allocations) == 60_000

    client.portal.call(verify)


@pytest.mark.integration
def test_payment_allocation_rolls_back_when_journal_posting_fails(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    payment_id, charge_id = prepare_allocatable_payment(client)
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory
    import classco.modules.finance.service as finance_service

    async def fail_journal(*args: object, **kwargs: object) -> None:
        raise AppError("TEST_JOURNAL_FAILURE", "forced journal failure", 500)

    monkeypatch.setattr(finance_service, "_post_journal", fail_journal)

    async def attempt() -> None:
        from classco.modules.finance.schemas import AllocationCreate
        from classco.modules.finance.service import allocate_payment

        async with factory() as session:
            identity = await allocation_identity(session)
            with pytest.raises(AppError, match="forced journal failure"):
                await allocate_payment(
                    session,
                    identity,
                    UUID(payment_id),
                    AllocationCreate(charge_id=UUID(charge_id), amount_rial=60_000),
                    "allocation-rollback-key",
                )
            await session.rollback()

    client.portal.call(attempt)

    async def verify() -> None:
        async with factory() as session:
            assert (
                await session.scalar(
                    select(PaymentAllocation).where(
                        PaymentAllocation.idempotency_key == "allocation-rollback-key"
                    )
                )
                is None
            )
            assert (
                await session.scalar(
                    select(FinancialJournal).where(
                        FinancialJournal.idempotency_key == "allocation-rollback-key:allocation"
                    )
                )
                is None
            )

    client.portal.call(verify)


@pytest.mark.integration
def test_unallocated_payment_refund_is_partial_and_idempotent(client: TestClient) -> None:
    register(client)
    payment = client.post(
        "/api/v1/payments",
        headers=csrf_headers(client, "payment-refund"),
        json=payment_payload(100_000),
    )
    assert payment.status_code == 201
    refund = client.post(
        f"/api/v1/payments/{payment.json()['id']}/refunds",
        headers=csrf_headers(client, "refund-1"),
        json={"amount_rial": 40_000, "reason": "Returned unused credit"},
    )
    assert refund.status_code == 201, refund.text
    repeated = client.post(
        f"/api/v1/payments/{payment.json()['id']}/refunds",
        headers=csrf_headers(client, "refund-1"),
        json={"amount_rial": 40_000, "reason": "Returned unused credit"},
    )
    assert repeated.status_code == 201
    assert repeated.json()["id"] == refund.json()["id"]
    too_large = client.post(
        f"/api/v1/payments/{payment.json()['id']}/refunds",
        headers=csrf_headers(client, "refund-2"),
        json={"amount_rial": 70_001, "reason": "Too much"},
    )
    assert too_large.status_code == 409


@pytest.mark.integration
def test_allocated_refund_creates_internal_credit_without_cash_outflow(
    client: TestClient,
) -> None:
    register(client)
    student = client.post(
        "/api/v1/students",
        headers=csrf_headers(client, "allocated-refund-student"),
        json={"full_name": "Allocated Refund Owner"},
    ).json()
    plan = client.post(
        "/api/v1/pricing-plans",
        headers=csrf_headers(client, "allocated-refund-plan"),
        json={"name": "Allocated Refund Plan"},
    ).json()
    version = client.post(
        f"/api/v1/pricing-plans/{plan['id']}/versions",
        headers=csrf_headers(client, "allocated-refund-version"),
        json={"effective_from": "2026-01-01"},
    ).json()
    component_response = client.post(
        f"/api/v1/pricing-versions/{version['id']}/components",
        headers=csrf_headers(client, "allocated-refund-component"),
        json={"name": "Allocated Refund Session", "model": "per_session", "amount_rial": 60_000},
    )
    assert component_response.status_code == 201, component_response.text
    suggestion = client.post(
        "/api/v1/charge-suggestions",
        headers=csrf_headers(client, "allocated-refund-suggestion"),
        json={"version_id": version["id"], "planned_minutes": 60, "student_id": student["id"]},
    ).json()
    charge = client.post(
        f"/api/v1/charge-suggestions/{suggestion['id']}/approve",
        headers=csrf_headers(client, "allocated-refund-approval"),
        json={"reason": "Allocated refund"},
    ).json()
    posted_charge = client.post(
        f"/api/v1/charges/{charge['id']}/post",
        headers=csrf_headers(client, "allocated-refund-charge-post"),
    )
    assert posted_charge.status_code == 200, posted_charge.text
    payment = client.post(
        "/api/v1/payments",
        headers=csrf_headers(client, "allocated-refund-payment"),
        json=payment_payload(100_000, student["id"]),
    ).json()
    allocation = client.post(
        f"/api/v1/payments/{payment['id']}/allocations",
        headers=csrf_headers(client, "allocated-refund-allocation"),
        json={"charge_id": charge["id"], "amount_rial": 60_000},
    )
    assert allocation.status_code == 201, allocation.text
    refund = client.post(
        f"/api/v1/payments/{payment['id']}/refunds",
        headers=csrf_headers(client, "allocated-refund-key"),
        json={"amount_rial": 60_000, "reason": "Internal credit refund"},
    )
    assert refund.status_code == 201, refund.text
    repeated = client.post(
        f"/api/v1/payments/{payment['id']}/refunds",
        headers=csrf_headers(client, "allocated-refund-key"),
        json={"amount_rial": 60_000, "reason": "Internal credit refund"},
    )
    assert repeated.status_code == 201
    assert repeated.json()["id"] == refund.json()["id"]

    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def verify() -> None:
        async with factory() as session:
            refund_row = await session.get(Refund, UUID(refund.json()["id"]))
            assert refund_row is not None
            assert refund_row.source_charge_id == UUID(charge["id"])
            assert refund_row.source_journal_id is not None
            journal = await session.scalar(
                select(FinancialJournal).where(FinancialJournal.refund_id == refund_row.id)
            )
            assert journal is not None
            assert "external_settlement_required" not in (journal.metadata or {})
            lines = list(
                await session.scalars(
                    select(FinancialJournalLine).where(
                        FinancialJournalLine.journal_id == journal.id
                    )
                )
            )
            assert {(line.account, line.direction, line.amount_rial) for line in lines} == {
                ("revenue", "debit", 60_000),
                ("customer_credit", "credit", 60_000),
            }
            assert not any(line.account == "received_funds" for line in lines)
            assert (
                await session.scalar(
                    select(func.count(FinancialJournal.id)).where(
                        FinancialJournal.refund_id == refund_row.id
                    )
                )
                == 1
            )

    client.portal.call(verify)


@pytest.mark.integration
def test_multi_allocation_refund_reverses_each_source_once(client: TestClient) -> None:
    payment_id, _, _, _ = prepare_multi_allocated_payment(client)
    first = client.post(
        f"/api/v1/payments/{payment_id}/refunds",
        headers=csrf_headers(client, "multi-source-refund-one"),
        json={"amount_rial": 70_000, "reason": "Multi-source refund"},
    )
    assert first.status_code == 201, first.text
    second = client.post(
        f"/api/v1/payments/{payment_id}/refunds",
        headers=csrf_headers(client, "multi-source-refund-two"),
        json={"amount_rial": 30_000, "reason": "Remaining refund"},
    )
    assert second.status_code == 201, second.text

    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def verify() -> None:
        async with factory() as session:
            tenant_id = (await allocation_identity(session))[1].id
            source_rows = list(
                await session.scalars(
                    select(RefundSourceAllocation).where(
                        RefundSourceAllocation.tenant_id == tenant_id
                    )
                )
            )
            assert len(source_rows) == 3
            assert sum(row.amount_rial for row in source_rows) == 80_000
            assert sorted(row.amount_rial for row in source_rows) == [10_000, 30_000, 40_000]
            journals = list(
                await session.scalars(
                    select(FinancialJournal).where(
                        FinancialJournal.refund_id.in_([
                            UUID(first.json()["id"]), UUID(second.json()["id"])
                        ])
                    )
                )
            )
            assert len(journals) == 2
            for journal in journals:
                lines = list(
                    await session.scalars(
                        select(FinancialJournalLine).where(
                            FinancialJournalLine.journal_id == journal.id
                        )
                    )
                )
                assert sum(line.amount_rial for line in lines if line.direction == "debit") == sum(
                    line.amount_rial for line in lines if line.direction == "credit"
                )
                assert not any(line.account == "received_funds" for line in lines)

    client.portal.call(verify)


@pytest.mark.integration
def test_external_settlement_is_idempotent_and_does_not_post_cash_journal(
    client: TestClient,
) -> None:
    register(client)
    payment = client.post(
        "/api/v1/payments",
        headers=csrf_headers(client, "settlement-payment"),
        json=payment_payload(),
    )
    assert payment.status_code == 201
    refund = client.post(
        f"/api/v1/payments/{payment.json()['id']}/refunds",
        headers=csrf_headers(client, "settlement-refund"),
        json={"amount_rial": 40_000, "reason": "Internal refund eligibility"},
    )
    assert refund.status_code == 201
    settlement_url = f"/api/v1/refunds/{refund.json()['id']}/external-settlement"
    first = client.post(
        settlement_url,
        headers=csrf_headers(client, "settlement-1"),
        json={"external_reference": "provider-1"},
    )
    assert first.status_code == 201, first.text
    repeated = client.post(
        settlement_url,
        headers=csrf_headers(client, "settlement-1"),
        json={"external_reference": "provider-1"},
    )
    assert repeated.status_code == 201
    assert repeated.json()["id"] == first.json()["id"]
    conflict = client.post(
        settlement_url,
        headers=csrf_headers(client, "settlement-1"),
        json={"external_reference": "provider-2"},
    )
    assert conflict.status_code == 409

    refund_id = UUID(refund.json()["id"])
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def verify() -> None:
        async with factory() as session:
            assert (
                await session.scalar(
                    select(FinancialJournal).where(FinancialJournal.refund_id == refund_id)
                )
                is None
            )

    client.portal.call(verify)


@pytest.mark.integration
def test_external_settlement_concurrent_same_key_is_idempotent(client: TestClient) -> None:
    register(client)
    payment = client.post(
        "/api/v1/payments",
        headers=csrf_headers(client, "concurrent-settlement-payment"),
        json=payment_payload(),
    )
    refund = client.post(
        f"/api/v1/payments/{payment.json()['id']}/refunds",
        headers=csrf_headers(client, "concurrent-settlement-refund"),
        json={"amount_rial": 40_000, "reason": "Settlement race"},
    )
    assert payment.status_code == 201 and refund.status_code == 201
    refund_id = UUID(refund.json()["id"])
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def report_once() -> UUID:
        async with factory() as session:
            from classco.modules.finance.schemas import ExternalRefundSettlementCreate
            from classco.modules.finance.service import report_external_refund_settlement
            from classco.modules.identity.models import Membership, Tenant, UserAccount

            user = await session.scalar(
                select(UserAccount)
                .where(UserAccount.email.like("finance-%@example.com"))
                .order_by(UserAccount.created_at.desc())
            )
            assert user is not None
            membership = await session.scalar(
                select(Membership).where(Membership.user_id == user.id)
            )
            assert membership is not None
            tenant = await session.get(Tenant, membership.tenant_id)
            assert tenant is not None
            settlement = await report_external_refund_settlement(
                session,
                (user, tenant, membership),
                refund_id,
                ExternalRefundSettlementCreate(external_reference="concurrent-provider"),
                "concurrent-settlement-key",
            )
            await session.commit()
            return settlement.id

    ids = client.portal.call(lambda: asyncio.gather(report_once(), report_once()))
    assert ids[0] == ids[1]

    async def verify() -> None:
        async with factory() as session:
            settlements = list(
                await session.scalars(
                    select(ExternalRefundSettlement).where(
                        ExternalRefundSettlement.refund_id == refund_id
                    )
                )
            )
            assert len(settlements) == 1
            assert settlements[0].id == ids[0]
            assert settlements[0].external_reference == "concurrent-provider"

    client.portal.call(verify)


@pytest.mark.integration
def test_customer_credit_is_owned_readable_and_consumed_once(client: TestClient) -> None:
    register(client)
    student = client.post(
        "/api/v1/students",
        headers=csrf_headers(client, "credit-student"),
        json={"full_name": "Credit Owner"},
    )
    assert student.status_code == 201, student.text
    payment = client.post(
        "/api/v1/payments",
        headers=csrf_headers(client, "owned-payment"),
        json=payment_payload(100_000, student.json()["id"]),
    )
    assert payment.status_code == 201, payment.text
    plan = client.post(
        "/api/v1/pricing-plans",
        headers=csrf_headers(client, "credit-plan"),
        json={"name": "Credit plan"},
    ).json()
    version = client.post(
        f"/api/v1/pricing-plans/{plan['id']}/versions",
        headers=csrf_headers(client, "credit-version"),
        json={"effective_from": "2026-01-01"},
    ).json()
    component = client.post(
        f"/api/v1/pricing-versions/{version['id']}/components",
        headers=csrf_headers(client, "credit-component"),
        json={"name": "Session", "model": "per_session", "amount_rial": 60_000},
    )
    assert component.status_code == 201
    suggestion = client.post(
        "/api/v1/charge-suggestions",
        headers=csrf_headers(client, "credit-suggestion"),
        json={
            "version_id": version["id"],
            "planned_minutes": 60,
            "student_id": student.json()["id"],
        },
    )
    assert suggestion.status_code == 201, suggestion.text
    approved = client.post(
        f"/api/v1/charge-suggestions/{suggestion.json()['id']}/approve",
        headers=csrf_headers(client, "credit-approve"),
        json={"reason": "Credit allocation"},
    )
    assert approved.status_code == 200, approved.text
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def account_id() -> UUID:
        async with factory() as session:
            account = await session.scalar(
                select(CustomerCreditAccount).where(
                    CustomerCreditAccount.student_id == UUID(student.json()["id"])
                )
            )
            assert account is not None
            return account.id

    credit_id = client.portal.call(account_id)
    balance = client.get(f"/api/v1/customer-credit-accounts/{credit_id}")
    assert balance.status_code == 200
    assert balance.json()["balance_rial"] == 100_000
    allocation = client.post(
        f"/api/v1/customer-credit-accounts/{credit_id}/allocations",
        headers=csrf_headers(client, "credit-allocation"),
        json={"charge_id": approved.json()["id"], "amount_rial": 60_000},
    )
    assert allocation.status_code == 201, allocation.text
    assert (
        client.get(f"/api/v1/customer-credit-accounts/{credit_id}").json()["balance_rial"] == 40_000
    )
    overuse = client.post(
        f"/api/v1/customer-credit-accounts/{credit_id}/allocations",
        headers=csrf_headers(client, "credit-overuse"),
        json={"charge_id": approved.json()["id"], "amount_rial": 50_000},
    )
    assert overuse.status_code == 409


@pytest.mark.integration
def test_customer_credit_concurrent_same_key_is_idempotent_and_conflicts_on_payload(
    client: TestClient,
) -> None:
    register(client)
    student = client.post(
        "/api/v1/students",
        headers=csrf_headers(client, "credit-race-student"),
        json={"full_name": "Credit Race Owner"},
    )
    payment = client.post(
        "/api/v1/payments",
        headers=csrf_headers(client, "credit-race-payment"),
        json=payment_payload(100_000, student.json()["id"]),
    )
    assert student.status_code == 201 and payment.status_code == 201
    plan = client.post(
        "/api/v1/pricing-plans",
        headers=csrf_headers(client, "credit-race-plan"),
        json={"name": "Credit race plan"},
    ).json()
    version = client.post(
        f"/api/v1/pricing-plans/{plan['id']}/versions",
        headers=csrf_headers(client, "credit-race-version"),
        json={"effective_from": "2026-01-01"},
    ).json()
    component = client.post(
        f"/api/v1/pricing-versions/{version['id']}/components",
        headers=csrf_headers(client, "credit-race-component"),
        json={"name": "Race session", "model": "per_session", "amount_rial": 60_000},
    )
    assert component.status_code == 201, component.text
    suggestion = client.post(
        "/api/v1/charge-suggestions",
        headers=csrf_headers(client, "credit-race-suggestion"),
        json={
            "version_id": version["id"],
            "planned_minutes": 60,
            "student_id": student.json()["id"],
        },
    ).json()
    approved = client.post(
        f"/api/v1/charge-suggestions/{suggestion['id']}/approve",
        headers=csrf_headers(client, "credit-race-approve"),
        json={"reason": "Credit race"},
    ).json()
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def account_id() -> UUID:
        async with factory() as session:
            account = await session.scalar(
                select(CustomerCreditAccount).where(
                    CustomerCreditAccount.student_id == UUID(student.json()["id"])
                )
            )
            assert account is not None
            return account.id

    credit_id = client.portal.call(account_id)
    payload = {"charge_id": approved["id"], "amount_rial": 60_000}

    async def post_allocation(body: dict[str, Any]) -> object:
        return await asyncio.to_thread(
            client.post,
            f"/api/v1/customer-credit-accounts/{credit_id}/allocations",
            headers=csrf_headers(client, "credit-race-key"),
            json=body,
        )

    responses = client.portal.call(
        lambda: asyncio.gather(post_allocation(payload), post_allocation(payload))
    )
    assert sorted(response.status_code for response in responses) == [201, 201]
    conflict = client.post(
        f"/api/v1/customer-credit-accounts/{credit_id}/allocations",
        headers=csrf_headers(client, "credit-race-key"),
        json={"charge_id": approved["id"], "amount_rial": 50_000},
    )
    assert conflict.status_code == 409

    async def verify() -> None:
        from classco.modules.finance.service import get_customer_credit

        async with factory() as session:
            allocations = list(
                await session.scalars(
                    select(PaymentAllocation).where(
                        PaymentAllocation.credit_account_id == credit_id,
                        PaymentAllocation.idempotency_key == "credit-race-key",
                    )
                )
            )
            assert len(allocations) == 1
            assert allocations[0].amount_rial == 60_000
            _, balance = await get_customer_credit(
                session, await allocation_identity(session), credit_id
            )
            assert balance == 40_000

    client.portal.call(verify)


@pytest.mark.integration
def test_finance_tenant_isolation_blocks_cross_tenant_reads_and_mutations(
    client: TestClient,
) -> None:
    payment_id, purchase_id = prepare_package_refund_case(client)
    refund = client.post(
        f"/api/v1/payments/{payment_id}/refunds",
        headers=csrf_headers(client, "tenant-isolation-refund"),
        json={"package_purchase_id": purchase_id, "quantity": 1, "reason": "Tenant A refund"},
    )
    assert refund.status_code == 201, refund.text
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def credit_account_id() -> UUID:
        async with factory() as session:
            account = await session.scalar(
                select(CustomerCreditAccount).order_by(CustomerCreditAccount.created_at.desc())
            )
            assert account is not None
            return account.id

    credit_id = client.portal.call(credit_account_id)
    register(client)
    cross_tenant_read = client.get(f"/api/v1/customer-credit-accounts/{credit_id}")
    assert cross_tenant_read.status_code == 404, cross_tenant_read.text
    cross_tenant_mutation = client.post(
        f"/api/v1/payments/{payment_id}/refunds",
        headers=csrf_headers(client, "tenant-isolation-cross-refund"),
        json={"package_purchase_id": purchase_id, "quantity": 1, "reason": "Tenant B attempt"},
    )
    assert cross_tenant_mutation.status_code == 404, cross_tenant_mutation.text


@pytest.mark.integration
def test_customer_credit_allocation_rolls_back_when_journal_fails(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    register(client)
    student = client.post(
        "/api/v1/students",
        headers=csrf_headers(client, "credit-rollback-student"),
        json={"full_name": "Credit Rollback Owner"},
    ).json()
    payment = client.post(
        "/api/v1/payments",
        headers=csrf_headers(client, "credit-rollback-payment"),
        json=payment_payload(100_000, student["id"]),
    )
    assert payment.status_code == 201, payment.text
    plan = client.post(
        "/api/v1/pricing-plans",
        headers=csrf_headers(client, "credit-rollback-plan"),
        json={"name": "Credit rollback plan"},
    ).json()
    version = client.post(
        f"/api/v1/pricing-plans/{plan['id']}/versions",
        headers=csrf_headers(client, "credit-rollback-version"),
        json={"effective_from": "2026-01-01"},
    ).json()
    component = client.post(
        f"/api/v1/pricing-versions/{version['id']}/components",
        headers=csrf_headers(client, "credit-rollback-component"),
        json={"name": "Credit rollback session", "model": "per_session", "amount_rial": 60_000},
    )
    assert component.status_code == 201, component.text
    suggestion = client.post(
        "/api/v1/charge-suggestions",
        headers=csrf_headers(client, "credit-rollback-suggestion"),
        json={"version_id": version["id"], "planned_minutes": 60, "student_id": student["id"]},
    )
    assert suggestion.status_code == 201, suggestion.text
    approved = client.post(
        f"/api/v1/charge-suggestions/{suggestion.json()['id']}/approve",
        headers=csrf_headers(client, "credit-rollback-approval"),
        json={"reason": "Credit rollback"},
    )
    assert approved.status_code == 200, approved.text
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def credit_account_id() -> UUID:
        async with factory() as session:
            account = await session.scalar(
                select(CustomerCreditAccount).where(
                    CustomerCreditAccount.student_id == UUID(student["id"])
                )
            )
            assert account is not None
            return account.id

    credit_id = client.portal.call(credit_account_id)
    import classco.modules.finance.service as finance_service

    async def fail_journal(*args: object, **kwargs: object) -> None:
        raise AppError("TEST_CREDIT_JOURNAL_FAILURE", "forced credit journal failure", 500)

    monkeypatch.setattr(finance_service, "_post_journal", fail_journal)

    async def attempt() -> None:
        from classco.modules.finance.schemas import CustomerCreditAllocationCreate
        from classco.modules.finance.service import allocate_customer_credit

        async with factory() as session:
            identity = await allocation_identity(session)
            with pytest.raises(AppError, match="forced credit journal failure"):
                await allocate_customer_credit(
                    session,
                    identity,
                    credit_id,
                    CustomerCreditAllocationCreate(
                        charge_id=UUID(approved.json()["id"]), amount_rial=60_000
                    ),
                    "credit-rollback-key",
                )
            await session.rollback()

    client.portal.call(attempt)

    async def verify() -> None:
        async with factory() as session:
            allocation = await session.scalar(
                select(PaymentAllocation).where(
                    PaymentAllocation.idempotency_key == "credit-rollback-key"
                )
            )
            assert allocation is None
            account_allocations = list(
                await session.scalars(
                    select(PaymentAllocation).where(
                        PaymentAllocation.credit_account_id == credit_id
                    )
                )
            )
            assert account_allocations == []

    client.portal.call(verify)


@pytest.mark.integration
def test_entitlement_consumption_splits_grants_and_retries_by_operation(client: TestClient) -> None:
    register(client)
    student = client.post(
        "/api/v1/students",
        headers=csrf_headers(client, "split-student"),
        json={"full_name": "Split Owner"},
    ).json()
    teaching_class = client.post(
        "/api/v1/classes",
        headers=csrf_headers(client, "split-class"),
        json={"title": "Split Class", "subject": "Math", "start_date": "2026-01-01"},
    ).json()
    enrollment = client.post(
        f"/api/v1/classes/{teaching_class['id']}/enrollments",
        headers=csrf_headers(client, "split-enrollment"),
        json={"student_id": student["id"]},
    )
    assert enrollment.status_code == 201, enrollment.text
    plan = client.post(
        "/api/v1/pricing-plans",
        headers=csrf_headers(client, "split-plan"),
        json={"name": "Split Plan"},
    ).json()
    version = client.post(
        f"/api/v1/pricing-plans/{plan['id']}/versions",
        headers=csrf_headers(client, "split-version"),
        json={"effective_from": "2026-01-01"},
    ).json()
    component = client.post(
        f"/api/v1/pricing-versions/{version['id']}/components",
        headers=csrf_headers(client, "split-component"),
        json={
            "name": "Two Sessions",
            "model": "package_sessions",
            "amount_rial": 0,
            "included_sessions": 2,
        },
    )
    assert component.status_code == 201
    for key in ("split-purchase-1", "split-purchase-2"):
        purchase = client.post(
            "/api/v1/package-purchases",
            headers=csrf_headers(client, key),
            json={
                "pricing_version_id": version["id"],
                "component_id": component.json()["id"],
                "student_id": student["id"],
                "enrollment_id": enrollment.json()["id"],
            },
        )
        assert purchase.status_code == 201, purchase.text
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def entitlement_account_id() -> UUID:
        async with factory() as session:
            account = await session.scalar(
                select(EntitlementAccount).where(
                    EntitlementAccount.enrollment_id == UUID(enrollment.json()["id"])
                )
            )
            assert account is not None
            return account.id

    entitlement_account = client.portal.call(entitlement_account_id)
    consumed = client.post(
        f"/api/v1/entitlement-accounts/{entitlement_account}/consume",
        headers=csrf_headers(client, "split-consumption"),
        json={"quantity": 3, "reason": "Split test"},
    )
    assert consumed.status_code == 201, consumed.text
    repeated = client.post(
        f"/api/v1/entitlement-accounts/{entitlement_account}/consume",
        headers=csrf_headers(client, "split-consumption"),
        json={"quantity": 3, "reason": "Split test"},
    )
    assert repeated.status_code == 201
    assert repeated.json()["id"] == consumed.json()["id"]
    restored = client.post(
        f"/api/v1/entitlement-accounts/{entitlement_account}/restore",
        headers=csrf_headers(client, "split-restore"),
        json={
            "quantity": 2,
            "source_movement_id": consumed.json()["id"],
            "reason": "Restore split test",
        },
    )
    assert restored.status_code == 201, restored.text
    over_restored = client.post(
        f"/api/v1/entitlement-accounts/{entitlement_account}/restore",
        headers=csrf_headers(client, "split-restore-over"),
        json={"quantity": 1, "source_movement_id": consumed.json()["id"], "reason": "Over restore"},
    )
    assert over_restored.status_code == 409

    async def verify() -> None:
        async with factory() as session:
            movements = list(
                await session.scalars(
                    select(EntitlementMovement).where(
                        EntitlementMovement.operation_id == UUID(consumed.json()["operation_id"]),
                        EntitlementMovement.movement_type == "consume",
                    )
                )
            )
            assert len(movements) == 2
            assert sum(movement.quantity for movement in movements) == 3

    client.portal.call(verify)


@pytest.mark.integration
def test_same_occurrence_allows_multiple_consumptions_and_preserves_operation_idempotency(
    client: TestClient,
) -> None:
    register(client)
    student = client.post(
        "/api/v1/students",
        headers=csrf_headers(client, "occurrence-consume-student"),
        json={"full_name": "Occurrence Owner"},
    ).json()
    teaching_class = client.post(
        "/api/v1/classes",
        headers=csrf_headers(client, "occurrence-consume-class"),
        json={"title": "Occurrence Class", "subject": "Math", "start_date": "2026-01-01"},
    ).json()
    enrollment = client.post(
        f"/api/v1/classes/{teaching_class['id']}/enrollments",
        headers=csrf_headers(client, "occurrence-consume-enrollment"),
        json={"student_id": student["id"]},
    )
    assert enrollment.status_code == 201, enrollment.text
    occurrence = client.post(
        "/api/v1/occurrences/one-off",
        headers=csrf_headers(client, "occurrence-consume-one-off"),
        json={
            "class_id": teaching_class["id"],
            "local_date": "2026-12-30",
            "local_start_time": "10:00:00",
            "duration_minutes": 60,
            "timezone": "UTC",
        },
    )
    assert occurrence.status_code == 201, occurrence.text
    plan = client.post(
        "/api/v1/pricing-plans",
        headers=csrf_headers(client, "occurrence-consume-plan"),
        json={"name": "Occurrence Plan"},
    ).json()
    version = client.post(
        f"/api/v1/pricing-plans/{plan['id']}/versions",
        headers=csrf_headers(client, "occurrence-consume-version"),
        json={"effective_from": "2026-01-01"},
    ).json()
    component = client.post(
        f"/api/v1/pricing-versions/{version['id']}/components",
        headers=csrf_headers(client, "occurrence-consume-component"),
        json={
            "name": "Occurrence Sessions",
            "model": "package_sessions",
            "amount_rial": 0,
            "included_sessions": 2,
        },
    )
    assert component.status_code == 201, component.text
    purchase = client.post(
        "/api/v1/package-purchases",
        headers=csrf_headers(client, "occurrence-consume-purchase"),
        json={
            "pricing_version_id": version["id"],
            "component_id": component.json()["id"],
            "student_id": student["id"],
            "enrollment_id": enrollment.json()["id"],
        },
    )
    assert purchase.status_code == 201, purchase.text
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def entitlement_account_id() -> UUID:
        async with factory() as session:
            account = await session.scalar(
                select(EntitlementAccount).where(
                    EntitlementAccount.enrollment_id == UUID(enrollment.json()["id"])
                )
            )
            assert account is not None
            return account.id

    account_id = client.portal.call(entitlement_account_id)
    consume_payload = {
        "quantity": 1,
        "occurrence_id": occurrence.json()["id"],
        "reason": "Same occurrence consumption",
    }
    first = client.post(
        f"/api/v1/entitlement-accounts/{account_id}/consume",
        headers=csrf_headers(client, "occurrence-consume-1"),
        json=consume_payload,
    )
    assert first.status_code == 201, first.text
    second = client.post(
        f"/api/v1/entitlement-accounts/{account_id}/consume",
        headers=csrf_headers(client, "occurrence-consume-2"),
        json=consume_payload,
    )
    assert second.status_code == 201, second.text
    retry = client.post(
        f"/api/v1/entitlement-accounts/{account_id}/consume",
        headers=csrf_headers(client, "occurrence-consume-1"),
        json=consume_payload,
    )
    assert retry.status_code == 201, retry.text
    assert retry.json()["operation_id"] == first.json()["operation_id"]
    conflict = client.post(
        f"/api/v1/entitlement-accounts/{account_id}/consume",
        headers=csrf_headers(client, "occurrence-consume-1"),
        json={**consume_payload, "reason": "Changed request"},
    )
    assert conflict.status_code == 409, conflict.text
    assert conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"

    async def verify() -> None:
        async with factory() as session:
            operations = list(
                await session.scalars(
                    select(EntitlementOperation).where(
                        EntitlementOperation.account_id == account_id,
                        EntitlementOperation.occurrence_id == UUID(occurrence.json()["id"]),
                    )
                )
            )
            movements = list(
                await session.scalars(
                    select(EntitlementMovement).where(
                        EntitlementMovement.account_id == account_id,
                        EntitlementMovement.occurrence_id == UUID(occurrence.json()["id"]),
                        EntitlementMovement.movement_type == "consume",
                    )
                )
            )
            assert len(operations) == 2
            assert len(movements) == 2
            assert sum(movement.quantity for movement in movements) == 2

    client.portal.call(verify)


@pytest.mark.integration
def test_entitlement_consumption_concurrent_is_bounded(client: TestClient) -> None:
    register(client)
    student = client.post(
        "/api/v1/students",
        headers=csrf_headers(client, "bounded-student"),
        json={"full_name": "Bounded Owner"},
    ).json()
    teaching_class = client.post(
        "/api/v1/classes",
        headers=csrf_headers(client, "bounded-class"),
        json={"title": "Bounded Class", "subject": "Math", "start_date": "2026-01-01"},
    ).json()
    enrollment = client.post(
        f"/api/v1/classes/{teaching_class['id']}/enrollments",
        headers=csrf_headers(client, "bounded-enrollment"),
        json={"student_id": student["id"]},
    ).json()
    plan = client.post(
        "/api/v1/pricing-plans",
        headers=csrf_headers(client, "bounded-plan"),
        json={"name": "Bounded Plan"},
    ).json()
    version = client.post(
        f"/api/v1/pricing-plans/{plan['id']}/versions",
        headers=csrf_headers(client, "bounded-version"),
        json={"effective_from": "2026-01-01"},
    ).json()
    component = client.post(
        f"/api/v1/pricing-versions/{version['id']}/components",
        headers=csrf_headers(client, "bounded-component"),
        json={
            "name": "Two Sessions",
            "model": "package_sessions",
            "amount_rial": 0,
            "included_sessions": 2,
        },
    ).json()
    for key in ("bounded-purchase-1", "bounded-purchase-2"):
        purchase = client.post(
            "/api/v1/package-purchases",
            headers=csrf_headers(client, key),
            json={
                "pricing_version_id": version["id"],
                "component_id": component["id"],
                "student_id": student["id"],
                "enrollment_id": enrollment["id"],
            },
        )
        assert purchase.status_code == 201, purchase.text
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def entitlement_account_id() -> UUID:
        async with factory() as session:
            account = await session.scalar(
                select(EntitlementAccount).where(
                    EntitlementAccount.enrollment_id == UUID(enrollment["id"])
                )
            )
            assert account is not None
            return account.id

    account_id = client.portal.call(entitlement_account_id)

    async def consume_once(key: str) -> str:
        from classco.modules.finance.schemas import EntitlementConsumeCreate
        from classco.modules.finance.service import move_entitlement

        async with factory() as session:
            identity = await allocation_identity(session)
            try:
                movement = await move_entitlement(
                    session,
                    identity,
                    account_id,
                    EntitlementConsumeCreate(quantity=3, reason="Concurrent consumption"),
                    key,
                    "consume",
                )
                await session.commit()
                return str(movement.id)
            except AppError as error:
                await session.rollback()
                return error.code

    results = client.portal.call(
        lambda: asyncio.gather(consume_once("bounded-consume-1"), consume_once("bounded-consume-2"))
    )
    assert sum(result == "INSUFFICIENT_ENTITLEMENT" for result in results) == 1
    assert sum(result != "INSUFFICIENT_ENTITLEMENT" for result in results) == 1

    async def verify() -> None:
        async with factory() as session:
            movements = list(
                await session.scalars(
                    select(EntitlementMovement).where(
                        EntitlementMovement.account_id == account_id,
                        EntitlementMovement.movement_type == "consume",
                    )
                )
            )
            assert sum(movement.quantity for movement in movements) == 3

    client.portal.call(verify)


@pytest.mark.integration
def test_expired_entitlement_is_not_consumable(client: TestClient) -> None:
    register(client)
    student = client.post(
        "/api/v1/students",
        headers=csrf_headers(client, "expiry-student"),
        json={"full_name": "Expiry Owner"},
    ).json()
    teaching_class = client.post(
        "/api/v1/classes",
        headers=csrf_headers(client, "expiry-class"),
        json={"title": "Expiry Class", "subject": "Math", "start_date": "2026-01-01"},
    ).json()
    enrollment = client.post(
        f"/api/v1/classes/{teaching_class['id']}/enrollments",
        headers=csrf_headers(client, "expiry-enrollment"),
        json={"student_id": student["id"]},
    ).json()
    plan = client.post(
        "/api/v1/pricing-plans",
        headers=csrf_headers(client, "expiry-plan"),
        json={"name": "Expiry Plan"},
    ).json()
    version = client.post(
        f"/api/v1/pricing-plans/{plan['id']}/versions",
        headers=csrf_headers(client, "expiry-version"),
        json={"effective_from": "2026-01-01"},
    ).json()
    component = client.post(
        f"/api/v1/pricing-versions/{version['id']}/components",
        headers=csrf_headers(client, "expiry-component"),
        json={
            "name": "Expired Session",
            "model": "package_sessions",
            "amount_rial": 0,
            "included_sessions": 1,
        },
    ).json()
    purchase = client.post(
        "/api/v1/package-purchases",
        headers=csrf_headers(client, "expiry-purchase"),
        json={
            "pricing_version_id": version["id"],
            "component_id": component["id"],
            "student_id": student["id"],
            "enrollment_id": enrollment["id"],
            "expires_at": "2020-01-01",
        },
    )
    assert purchase.status_code == 201, purchase.text
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def entitlement_account_id() -> UUID:
        async with factory() as session:
            account = await session.scalar(
                select(EntitlementAccount).where(
                    EntitlementAccount.enrollment_id == UUID(enrollment["id"])
                )
            )
            assert account is not None
            return account.id

    account_id = client.portal.call(entitlement_account_id)
    response = client.post(
        f"/api/v1/entitlement-accounts/{account_id}/consume",
        headers=csrf_headers(client, "expiry-consume"),
        json={"quantity": 1, "reason": "Expired session"},
    )
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "INSUFFICIENT_ENTITLEMENT"


@pytest.mark.integration
def test_entitlement_is_consumable_on_exact_expiry_date(client: TestClient) -> None:
    package = prepare_entitlement_package(
        client, "expiry-boundary", expires_at="2026-12-30", included_sessions=1
    )
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def entitlement_account_id() -> UUID:
        async with factory() as session:
            account = await session.scalar(
                select(EntitlementAccount).where(
                    EntitlementAccount.enrollment_id == UUID(package["enrollment_id"])
                )
            )
            assert account is not None
            return account.id

    account_id = client.portal.call(entitlement_account_id)
    response = client.post(
        f"/api/v1/entitlement-accounts/{account_id}/consume",
        headers=csrf_headers(client, "expiry-boundary-consume"),
        json={"quantity": 1, "reason": "Boundary session"},
    )
    assert response.status_code == 201, response.text


@pytest.mark.integration
def test_expired_entitlement_restore_is_rejected(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    package = prepare_entitlement_package(
        client, "expiry-restore", expires_at="2026-12-29", included_sessions=1
    )
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def entitlement_account_id() -> UUID:
        async with factory() as session:
            account = await session.scalar(
                select(EntitlementAccount).where(
                    EntitlementAccount.enrollment_id == UUID(package["enrollment_id"])
                )
            )
            assert account is not None
            return account.id

    account_id = client.portal.call(entitlement_account_id)
    import classco.modules.finance.service as finance_service

    async def before_expiry(session: AsyncSession, tenant_id: UUID) -> date:
        return date(2026, 12, 28)

    async def after_expiry(session: AsyncSession, tenant_id: UUID) -> date:
        return date(2026, 12, 30)

    monkeypatch.setattr(finance_service, "_tenant_local_date", before_expiry)
    consumed = client.post(
        f"/api/v1/entitlement-accounts/{account_id}/consume",
        headers=csrf_headers(client, "expiry-restore-consume"),
        json={"quantity": 1, "reason": "Consume before expiry"},
    )
    assert consumed.status_code == 201, consumed.text
    monkeypatch.setattr(finance_service, "_tenant_local_date", after_expiry)
    restored = client.post(
        f"/api/v1/entitlement-accounts/{account_id}/restore",
        headers=csrf_headers(client, "expiry-restore-attempt"),
        json={
            "quantity": 1,
            "source_movement_id": consumed.json()["id"],
            "reason": "Expired restoration",
        },
    )
    assert restored.status_code == 409, restored.text
    assert restored.json()["error"]["code"] == "ENTITLEMENT_EXPIRED"


@pytest.mark.integration
def test_entitlement_restore_concurrent_same_source_is_bounded(client: TestClient) -> None:
    package = prepare_entitlement_package(
        client, "restore-race", expires_at="2026-12-30", included_sessions=2
    )
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def entitlement_account_and_grant() -> tuple[UUID, UUID]:
        async with factory() as session:
            account = await session.scalar(
                select(EntitlementAccount).where(
                    EntitlementAccount.enrollment_id == UUID(package["enrollment_id"])
                )
            )
            assert account is not None
            grant = await session.scalar(
                select(EntitlementGrant).where(EntitlementGrant.account_id == account.id)
            )
            assert grant is not None
            return account.id, grant.id

    account_id, grant_id = client.portal.call(entitlement_account_and_grant)
    consumed = client.post(
        f"/api/v1/entitlement-accounts/{account_id}/consume",
        headers=csrf_headers(client, "restore-race-consume"),
        json={"quantity": 2, "reason": "Restore race source"},
    )
    assert consumed.status_code == 201, consumed.text
    source_movement_id = UUID(consumed.json()["id"])

    async def restore_once(key: str) -> str:
        from classco.modules.finance.schemas import EntitlementConsumeCreate
        from classco.modules.finance.service import move_entitlement

        async with factory() as session:
            identity = await allocation_identity(session)
            try:
                movement = await move_entitlement(
                    session,
                    identity,
                    account_id,
                    EntitlementConsumeCreate(
                        quantity=2,
                        source_movement_id=source_movement_id,
                        reason="Concurrent restore",
                    ),
                    key,
                    "restore",
                )
                await session.commit()
                return str(movement.id)
            except AppError as error:
                await session.rollback()
                return error.code

    results = client.portal.call(
        lambda: asyncio.gather(
            restore_once("restore-race-1"),
            restore_once("restore-race-2"),
        )
    )
    assert sum(result == "RESTORE_EXCEEDS_SOURCE" for result in results) == 1
    successful_ids = [result for result in results if result != "RESTORE_EXCEEDS_SOURCE"]
    assert len(successful_ids) == 1

    async def verify() -> None:
        async with factory() as session:
            grant = await session.get(EntitlementGrant, grant_id)
            assert grant is not None
            assert grant.expires_at == date(2026, 12, 30)
            movements = list(
                await session.scalars(
                    select(EntitlementMovement).where(
                        EntitlementMovement.account_id == account_id,
                        EntitlementMovement.reversal_of_movement_id == source_movement_id,
                        EntitlementMovement.movement_type == "restore",
                    )
                )
            )
            assert len(movements) == 1
            assert movements[0].id == UUID(successful_ids[0])
            assert movements[0].grant_id == grant_id
            assert movements[0].quantity == 2
            source = await session.get(EntitlementMovement, source_movement_id)
            assert source is not None
            assert source.grant_id == grant_id
            assert source.quantity == 2
            failed_key = (
                "restore-race-1" if results[0] == "RESTORE_EXCEEDS_SOURCE" else "restore-race-2"
            )
            failed_operation = await session.scalar(
                select(EntitlementOperation).where(
                    EntitlementOperation.idempotency_key == failed_key
                )
            )
            assert failed_operation is None
            grant_movements = list(
                await session.scalars(
                    select(EntitlementMovement).where(
                        EntitlementMovement.grant_id == grant_id,
                        EntitlementMovement.movement_type.in_(["grant", "consume", "restore"]),
                    )
                )
            )
            balance = sum(
                movement.quantity
                if movement.movement_type in {"grant", "restore"}
                else -movement.quantity
                for movement in grant_movements
            )
            assert balance == 2

    client.portal.call(verify)


@pytest.mark.integration
def test_equal_expiry_grants_are_consumed_in_creation_order(client: TestClient) -> None:
    first = prepare_entitlement_package(
        client, "equal-expiry-first", expires_at="2026-12-30", included_sessions=2
    )
    prepare_entitlement_package(
        client,
        "equal-expiry-second",
        expires_at="2026-12-30",
        included_sessions=2,
        register_account=False,
        student_id=first["student_id"],
        enrollment_id=first["enrollment_id"],
    )
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def entitlement_account_id() -> UUID:
        async with factory() as session:
            account = await session.scalar(
                select(EntitlementAccount).where(
                    EntitlementAccount.enrollment_id == UUID(first["enrollment_id"])
                )
            )
            assert account is not None
            return account.id

    account_id = client.portal.call(entitlement_account_id)
    consumed = client.post(
        f"/api/v1/entitlement-accounts/{account_id}/consume",
        headers=csrf_headers(client, "equal-expiry-consume"),
        json={"quantity": 3, "reason": "Equal expiry ordering"},
    )
    assert consumed.status_code == 201, consumed.text

    async def verify_order() -> None:
        async with factory() as session:
            grants = list(
                await session.scalars(
                    select(EntitlementGrant)
                    .where(EntitlementGrant.account_id == account_id)
                    .order_by(EntitlementGrant.created_at.asc(), EntitlementGrant.id.asc())
                )
            )
            movements = list(
                await session.scalars(
                    select(EntitlementMovement)
                    .where(
                        EntitlementMovement.account_id == account_id,
                        EntitlementMovement.movement_type == "consume",
                    )
                    .order_by(EntitlementMovement.created_at.asc())
                )
            )
            assert len(grants) == 2
            assert len(movements) == 2
            assert movements[0].grant_id == grants[0].id
            assert movements[0].quantity == 2
            assert movements[1].grant_id == grants[1].id
            assert movements[1].quantity == 1

    client.portal.call(verify_order)


@pytest.mark.integration
def test_package_refund_is_proportional_repeated_and_cannot_refund_consumption(
    client: TestClient,
) -> None:
    register(client)
    student = client.post(
        "/api/v1/students",
        headers=csrf_headers(client, "refund-student"),
        json={"full_name": "Refund Owner"},
    ).json()
    teaching_class = client.post(
        "/api/v1/classes",
        headers=csrf_headers(client, "refund-class"),
        json={"title": "Refund Class", "subject": "Math", "start_date": "2026-01-01"},
    ).json()
    enrollment = client.post(
        f"/api/v1/classes/{teaching_class['id']}/enrollments",
        headers=csrf_headers(client, "refund-enrollment"),
        json={"student_id": student["id"]},
    ).json()
    payment = client.post(
        "/api/v1/payments",
        headers=csrf_headers(client, "refund-payment"),
        json=payment_payload(100_000, student["id"]),
    )
    assert payment.status_code == 201
    plan = client.post(
        "/api/v1/pricing-plans",
        headers=csrf_headers(client, "refund-plan"),
        json={"name": "Refund Plan"},
    ).json()
    version = client.post(
        f"/api/v1/pricing-plans/{plan['id']}/versions",
        headers=csrf_headers(client, "refund-version"),
        json={"effective_from": "2026-01-01"},
    ).json()
    component = client.post(
        f"/api/v1/pricing-versions/{version['id']}/components",
        headers=csrf_headers(client, "refund-component"),
        json={
            "name": "Two Sessions",
            "model": "package_sessions",
            "amount_rial": 100_000,
            "included_sessions": 2,
        },
    )
    assert component.status_code == 201
    purchase = client.post(
        "/api/v1/package-purchases",
        headers=csrf_headers(client, "refund-purchase"),
        json={
            "pricing_version_id": version["id"],
            "component_id": component.json()["id"],
            "student_id": student["id"],
            "enrollment_id": enrollment["id"],
            "payment_id": payment.json()["id"],
        },
    )
    assert purchase.status_code == 201, purchase.text
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def entitlement_account_id() -> UUID:
        async with factory() as session:
            account = await session.scalar(
                select(EntitlementAccount).where(
                    EntitlementAccount.enrollment_id == UUID(enrollment["id"])
                )
            )
            assert account is not None
            return account.id

    entitlement_account = client.portal.call(entitlement_account_id)
    consumed = client.post(
        f"/api/v1/entitlement-accounts/{entitlement_account}/consume",
        headers=csrf_headers(client, "refund-consume"),
        json={"quantity": 1, "reason": "Use one session"},
    )
    assert consumed.status_code == 201, consumed.text
    first = client.post(
        f"/api/v1/payments/{payment.json()['id']}/refunds",
        headers=csrf_headers(client, "package-refund-1"),
        json={
            "package_purchase_id": purchase.json()["id"],
            "quantity": 1,
            "reason": "Unused package session",
        },
    )
    assert first.status_code == 201, first.text
    assert first.json()["amount_rial"] == 50_000
    refund_id = UUID(first.json()["id"])
    purchase_id = UUID(purchase.json()["id"])
    payment_id = UUID(payment.json()["id"])

    async def verify_refund_accounting() -> None:
        async with factory() as session:
            refund = await session.get(Refund, refund_id)
            assert refund is not None
            assert refund.tenant_id == (await allocation_identity(session))[1].id
            assert refund.package_purchase_id == purchase_id
            assert refund.payment_id == payment_id
            assert refund.refunded_quantity == 1
            assert refund.grant_id is not None
            assert refund.credit_account_id is not None
            assert (
                await session.scalar(
                    select(CustomerCreditAccount).where(
                        CustomerCreditAccount.id == refund.credit_account_id
                    )
                )
                is not None
            )
            credit_balance = await session.scalar(
                select(
                    text(
                        "coalesce(sum(case when direction = 'credit' then amount_rial "
                        "else -amount_rial end), 0)"
                    )
                )
                .select_from(FinancialJournalLine)
                .where(
                    FinancialJournalLine.credit_account_id == refund.credit_account_id,
                    FinancialJournalLine.account == "customer_credit",
                )
            )
            assert credit_balance == 50_000
            journal = await session.scalar(
                select(FinancialJournal).where(FinancialJournal.refund_id == refund.id)
            )
            assert journal is not None and journal.entry_type == "refund"
            lines = list(
                await session.scalars(
                    select(FinancialJournalLine).where(
                        FinancialJournalLine.journal_id == journal.id
                    )
                )
            )
            assert {(line.account, line.direction, line.amount_rial) for line in lines} == {
                ("revenue", "debit", 50_000),
                ("customer_credit", "credit", 50_000),
            }
            assert not any(line.account in {"received_funds", "refund"} for line in lines)
            reversal = await session.scalar(
                select(EntitlementMovement).where(
                    EntitlementMovement.operation_id == refund.id,
                    EntitlementMovement.movement_type == "reverse",
                )
            )
            assert reversal is not None and reversal.quantity == 1

    client.portal.call(verify_refund_accounting)
    second = client.post(
        f"/api/v1/payments/{payment.json()['id']}/refunds",
        headers=csrf_headers(client, "package-refund-2"),
        json={
            "package_purchase_id": purchase.json()["id"],
            "quantity": 1,
            "reason": "Unused package session",
        },
    )
    assert second.status_code == 409


@pytest.mark.integration
def test_package_refunds_concurrent_are_bounded_and_balanced(client: TestClient) -> None:
    payment_id, purchase_id = prepare_package_refund_case(client)
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def refund_once(key: str) -> str:
        from classco.modules.finance.schemas import RefundCreate
        from classco.modules.finance.service import refund_payment

        async with factory() as session:
            identity = await allocation_identity(session)
            try:
                refund = await refund_payment(
                    session,
                    identity,
                    UUID(payment_id),
                    RefundCreate(
                        package_purchase_id=UUID(purchase_id),
                        quantity=1,
                        reason="Concurrent refund",
                    ),
                    key,
                )
                await session.commit()
                return str(refund.id)
            except AppError as error:
                await session.rollback()
                return error.code

    results = client.portal.call(
        lambda: asyncio.gather(refund_once("package-race-1"), refund_once("package-race-2"))
    )
    assert sum(result.startswith("REFUND_EXCEEDS") for result in results) == 0
    assert len(set(result for result in results if not result.startswith("REFUND_"))) == 2

    async def verify() -> None:
        async with factory() as session:
            refunds = list(
                await session.scalars(
                    select(Refund).where(Refund.package_purchase_id == UUID(purchase_id))
                )
            )
            assert len(refunds) == 2
            assert sum(refund.refunded_quantity or 0 for refund in refunds) == 2
            assert sum(refund.amount_rial for refund in refunds) == 100_000
            journals = list(
                await session.scalars(
                    select(FinancialJournal).where(
                        FinancialJournal.refund_id.in_([refund.id for refund in refunds])
                    )
                )
            )
            assert len(journals) == 2
            for journal in journals:
                lines = list(
                    await session.scalars(
                        select(FinancialJournalLine).where(
                            FinancialJournalLine.journal_id == journal.id
                        )
                    )
                )
                assert sum(line.amount_rial for line in lines if line.direction == "debit") == sum(
                    line.amount_rial for line in lines if line.direction == "credit"
                )

    client.portal.call(verify)


@pytest.mark.integration
def test_package_refund_rolls_back_after_reversal_starts(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    payment_id, purchase_id = prepare_package_refund_case(client)
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory
    import classco.modules.finance.service as finance_service

    async def fail_journal(*args: object, **kwargs: object) -> None:
        raise AppError("TEST_REFUND_JOURNAL_FAILURE", "forced refund journal failure", 500)

    monkeypatch.setattr(finance_service, "_post_journal", fail_journal)

    async def attempt() -> None:
        from classco.modules.finance.schemas import RefundCreate
        from classco.modules.finance.service import refund_payment

        async with factory() as session:
            identity = await allocation_identity(session)
            with pytest.raises(AppError, match="forced refund journal failure"):
                await refund_payment(
                    session,
                    identity,
                    UUID(payment_id),
                    RefundCreate(
                        package_purchase_id=UUID(purchase_id), quantity=1, reason="Rollback refund"
                    ),
                    "package-rollback-key",
                )
            await session.rollback()

    client.portal.call(attempt)

    async def verify() -> None:
        async with factory() as session:
            assert (
                await session.scalar(
                    select(Refund).where(Refund.idempotency_key == "package-rollback-key")
                )
                is None
            )
            assert (
                await session.scalar(
                    select(EntitlementMovement).where(
                        EntitlementMovement.operation_id
                        == UUID("00000000-0000-0000-0000-000000000000")
                    )
                )
                is None
            )
            assert (
                await session.scalar(
                    select(FinancialJournal).where(
                        FinancialJournal.idempotency_key == "package-rollback-key:refund"
                    )
                )
                is None
            )

    client.portal.call(verify)


@pytest.mark.integration
def test_split_entitlement_consumption_rolls_back_and_retries(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    register(client)
    student = client.post(
        "/api/v1/students",
        headers=csrf_headers(client, "rollback-split-student"),
        json={"full_name": "Rollback Split Owner"},
    ).json()
    teaching_class = client.post(
        "/api/v1/classes",
        headers=csrf_headers(client, "rollback-split-class"),
        json={"title": "Rollback Split Class", "subject": "Math", "start_date": "2026-01-01"},
    ).json()
    enrollment = client.post(
        f"/api/v1/classes/{teaching_class['id']}/enrollments",
        headers=csrf_headers(client, "rollback-split-enrollment"),
        json={"student_id": student["id"]},
    ).json()
    plan = client.post(
        "/api/v1/pricing-plans",
        headers=csrf_headers(client, "rollback-split-plan"),
        json={"name": "Rollback Split Plan"},
    ).json()
    version = client.post(
        f"/api/v1/pricing-plans/{plan['id']}/versions",
        headers=csrf_headers(client, "rollback-split-version"),
        json={"effective_from": "2026-01-01"},
    ).json()
    component = client.post(
        f"/api/v1/pricing-versions/{version['id']}/components",
        headers=csrf_headers(client, "rollback-split-component"),
        json={
            "name": "Two Sessions",
            "model": "package_sessions",
            "amount_rial": 0,
            "included_sessions": 2,
        },
    ).json()
    for key in ("rollback-split-purchase-1", "rollback-split-purchase-2"):
        purchase = client.post(
            "/api/v1/package-purchases",
            headers=csrf_headers(client, key),
            json={
                "pricing_version_id": version["id"],
                "component_id": component["id"],
                "student_id": student["id"],
                "enrollment_id": enrollment["id"],
            },
        )
        assert purchase.status_code == 201, purchase.text
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def account_id() -> UUID:
        async with factory() as session:
            account = await session.scalar(
                select(EntitlementAccount).where(
                    EntitlementAccount.enrollment_id == UUID(enrollment["id"])
                )
            )
            assert account is not None
            return account.id

    entitlement_account = client.portal.call(account_id)

    async def attempt() -> None:
        from classco.modules.finance.schemas import EntitlementConsumeCreate
        from classco.modules.finance.service import move_entitlement

        async with factory() as session:
            identity = await allocation_identity(session)
            original_flush = cast(Any, session.flush)
            flush_count = 0

            async def fail_after_operation(*args: object, **kwargs: object) -> None:
                nonlocal flush_count
                flush_count += 1
                if flush_count >= 2:
                    raise AppError("TEST_SPLIT_FAILURE", "forced split failure", 500)
                await original_flush(*args, **kwargs)

            monkeypatch.setattr(session, "flush", fail_after_operation)
            with pytest.raises(AppError, match="forced split failure"):
                await move_entitlement(
                    session,
                    identity,
                    entitlement_account,
                    EntitlementConsumeCreate(quantity=3, reason="Rollback split"),
                    "split-rollback-key",
                    "consume",
                )
            await session.rollback()
            monkeypatch.undo()

    client.portal.call(attempt)

    async def verify_and_retry() -> None:
        from classco.modules.finance.models import EntitlementOperation
        from classco.modules.finance.schemas import EntitlementConsumeCreate
        from classco.modules.finance.service import move_entitlement

        async with factory() as session:
            identity = await allocation_identity(session)
            operation = await session.scalar(
                select(EntitlementOperation).where(
                    EntitlementOperation.tenant_id == identity[1].id,
                    EntitlementOperation.idempotency_key == "split-rollback-key",
                )
            )
            assert operation is None
            consume = await session.scalar(
                select(EntitlementMovement).where(
                    EntitlementMovement.account_id == entitlement_account,
                    EntitlementMovement.movement_type == "consume",
                )
            )
            assert consume is None
            movement = await move_entitlement(
                session,
                identity,
                entitlement_account,
                EntitlementConsumeCreate(quantity=3, reason="Retry split"),
                "split-rollback-key",
                "consume",
            )
            await session.commit()
            assert movement.quantity > 0

    client.portal.call(verify_and_retry)


@pytest.mark.integration
def test_stored_value_package_refund_is_rejected(client: TestClient) -> None:
    register(client)
    student = client.post(
        "/api/v1/students",
        headers=csrf_headers(client, "stored-value-student"),
        json={"full_name": "Stored Value Owner"},
    ).json()
    teaching_class = client.post(
        "/api/v1/classes",
        headers=csrf_headers(client, "stored-value-class"),
        json={"title": "Stored Value Class", "subject": "Math", "start_date": "2026-01-01"},
    ).json()
    enrollment = client.post(
        f"/api/v1/classes/{teaching_class['id']}/enrollments",
        headers=csrf_headers(client, "stored-value-enrollment"),
        json={"student_id": student["id"]},
    ).json()
    payment = client.post(
        "/api/v1/payments",
        headers=csrf_headers(client, "stored-value-payment"),
        json=payment_payload(100_000, student["id"]),
    ).json()
    plan = client.post(
        "/api/v1/pricing-plans",
        headers=csrf_headers(client, "stored-value-plan"),
        json={"name": "Stored value plan"},
    ).json()
    version = client.post(
        f"/api/v1/pricing-plans/{plan['id']}/versions",
        headers=csrf_headers(client, "stored-value-version"),
        json={"effective_from": "2026-01-01"},
    ).json()
    component = client.post(
        f"/api/v1/pricing-versions/{version['id']}/components",
        headers=csrf_headers(client, "stored-value-component"),
        json={"name": "Stored value", "model": "stored_value", "amount_rial": 100_000},
    ).json()
    purchase = client.post(
        "/api/v1/package-purchases",
        headers=csrf_headers(client, "stored-value-purchase"),
        json={
            "pricing_version_id": version["id"],
            "component_id": component["id"],
            "student_id": student["id"],
            "enrollment_id": enrollment["id"],
            "payment_id": payment["id"],
        },
    )
    assert purchase.status_code == 201, purchase.text
    refund = client.post(
        f"/api/v1/payments/{payment['id']}/refunds",
        headers=csrf_headers(client, "stored-value-refund"),
        json={
            "package_purchase_id": purchase.json()["id"],
            "quantity": 1,
            "reason": "Stored value",
        },
    )
    assert refund.status_code == 422
    assert refund.json()["error"]["code"] == "STORED_VALUE_REFUND_UNVALUED"


@pytest.mark.integration
def test_ordinary_refund_reserves_paid_package_commitment(client: TestClient) -> None:
    payment_id, purchase_id = prepare_package_refund_case(client)
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    ordinary = client.post(
        f"/api/v1/payments/{payment_id}/refunds",
        headers=csrf_headers(client, "paid-package-ordinary-refund"),
        json={"amount_rial": 1, "reason": "Cannot refund active package value"},
    )
    assert ordinary.status_code == 409
    assert ordinary.json()["error"]["code"] == "REFUND_EXCEEDS_REMAINDER"

    package_refund = client.post(
        f"/api/v1/payments/{payment_id}/refunds",
        headers=csrf_headers(client, "paid-package-internal-refund"),
        json={"package_purchase_id": purchase_id, "quantity": 1, "reason": "Unused package"},
    )
    assert package_refund.status_code == 201, package_refund.text
    ordinary_after_package_refund = client.post(
        f"/api/v1/payments/{payment_id}/refunds",
        headers=csrf_headers(client, "paid-package-ordinary-after-refund"),
        json={"amount_rial": 1, "reason": "Package value remains reserved"},
    )
    assert ordinary_after_package_refund.status_code == 409

    async def verify() -> None:
        async with factory() as session:
            tenant_id = (await allocation_identity(session))[1].id
            assert (
                await session.scalar(
                    select(func.count(Refund.id)).where(
                        Refund.tenant_id == tenant_id,
                        Refund.payment_id == UUID(payment_id),
                        Refund.package_purchase_id.is_(None),
                    )
                )
                == 0
            )

    client.portal.call(verify)


@pytest.mark.integration
def test_unassigned_payment_cannot_fund_package_and_rolls_back(client: TestClient) -> None:
    package = prepare_entitlement_package(client, "unassigned-package-payment")
    payment = client.post(
        "/api/v1/payments",
        headers=csrf_headers(client, "unassigned-package-payment"),
        json=payment_payload(100_000),
    )
    assert payment.status_code == 201, payment.text
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory
    payload = client.portal.call(
        _get_package_purchase_payload, factory, UUID(package["purchase_id"])
    )
    payload["payment_id"] = payment.json()["id"]
    response = client.post(
        "/api/v1/package-purchases",
        headers=csrf_headers(client, "unassigned-package-attempt"),
        json=payload,
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "PAYMENT_OWNER_REQUIRED"

    async def verify() -> None:
        async with factory() as session:
            tenant_id = (await allocation_identity(session))[1].id
            assert (
                await session.scalar(
                    select(func.count(PackagePurchase.id)).where(
                        PackagePurchase.tenant_id == tenant_id,
                        PackagePurchase.idempotency_key == "unassigned-package-attempt",
                    )
                )
                == 0
            )
            assert (
                await session.scalar(
                    select(func.count(FinancialJournal.id)).where(
                        FinancialJournal.tenant_id == tenant_id,
                        FinancialJournal.idempotency_key == "unassigned-package-attempt:payment",
                    )
                )
                == 0
            )

    client.portal.call(verify)


@pytest.mark.integration
def test_database_rejects_unassigned_funded_package_and_cross_tenant_payment(
    client: TestClient,
) -> None:
    package = prepare_entitlement_package(client, "database-payment-owner")
    payment = client.post(
        "/api/v1/payments",
        headers=csrf_headers(client, "database-unassigned-payment"),
        json=payment_payload(100_000),
    )
    assert payment.status_code == 201, payment.text
    payment_id = UUID(payment.json()["id"])
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def attempt_direct_write() -> str:
        async with factory() as session:
            user, tenant, _ = await allocation_identity(session)
            existing = await session.get(PackagePurchase, UUID(package["purchase_id"]))
            assert existing is not None
            session.add(
                PackagePurchase(
                    tenant_id=tenant.id,
                    pricing_version_id=existing.pricing_version_id,
                    component_id=existing.component_id,
                    payment_id=payment_id,
                    student_id=existing.student_id,
                    enrollment_id=existing.enrollment_id,
                    quantity=existing.quantity,
                    amount_rial=existing.amount_rial,
                    unit=existing.unit,
                    expires_at=existing.expires_at,
                    snapshot_json=existing.snapshot_json,
                    idempotency_key="database-unassigned-package",
                    request_hash="d" * 64,
                    created_by_user_id=user.id,
                    created_at=datetime.now(UTC),
                )
            )
            try:
                await session.flush()
            except IntegrityError:
                await session.rollback()
                return "rejected"
            await session.rollback()
            return "accepted"

    assert client.portal.call(attempt_direct_write) == "rejected"

    register(client)
    tenant_b_package = prepare_entitlement_package(client, "cross-tenant-package-payment")
    cross_tenant = client.post(
        "/api/v1/package-purchases",
        headers=csrf_headers(client, "cross-tenant-package-attempt"),
        json={
            **client.portal.call(
                _get_package_purchase_payload,
                client.app.state.session_factory,
                UUID(tenant_b_package["purchase_id"]),
            ),
            "payment_id": str(payment_id),
        },
    )
    assert cross_tenant.status_code == 404


@pytest.mark.integration
def test_charge_post_idempotency_key_conflict_is_atomic(client: TestClient) -> None:
    charge_ids = _prepare_two_approved_charges(client)
    first = client.post(
        f"/api/v1/charges/{charge_ids[0]}/post",
        headers=csrf_headers(client, "charge-post-reuse"),
    )
    assert first.status_code == 200, first.text
    repeated = client.post(
        f"/api/v1/charges/{charge_ids[0]}/post",
        headers=csrf_headers(client, "charge-post-reuse"),
    )
    assert repeated.status_code == 200
    conflict = client.post(
        f"/api/v1/charges/{charge_ids[1]}/post",
        headers=csrf_headers(client, "charge-post-reuse"),
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"

    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def verify() -> None:
        async with factory() as session:
            tenant_id = (await allocation_identity(session))[1].id
            journals = list(
                await session.scalars(
                    select(FinancialJournal).where(
                        FinancialJournal.tenant_id == tenant_id,
                        FinancialJournal.idempotency_key == "charge-post-reuse",
                    )
                )
            )
            assert len(journals) == 1
            assert journals[0].charge_id == UUID(charge_ids[0])

    client.portal.call(verify)


@pytest.mark.integration
def test_concurrent_charge_post_key_reuse_creates_one_journal(client: TestClient) -> None:
    charge_ids = _prepare_two_approved_charges(client)
    factory: async_sessionmaker[AsyncSession] = client.app.state.session_factory

    async def post_once(charge_id: str) -> str:
        from classco.modules.finance.service import post_charge

        async with factory() as session:
            identity = await allocation_identity(session)
            try:
                await post_charge(session, identity, UUID(charge_id), "charge-post-race")
                await session.commit()
                return "posted"
            except AppError as error:
                await session.rollback()
                return error.code

    results = client.portal.call(
        lambda: asyncio.gather(post_once(charge_ids[0]), post_once(charge_ids[1]))
    )
    assert sorted(results) == ["IDEMPOTENCY_CONFLICT", "posted"]

    async def verify() -> None:
        async with factory() as session:
            tenant_id = (await allocation_identity(session))[1].id
            assert (
                await session.scalar(
                    select(func.count(FinancialJournal.id)).where(
                        FinancialJournal.tenant_id == tenant_id,
                        FinancialJournal.idempotency_key == "charge-post-race",
                    )
                )
                == 1
            )

    client.portal.call(verify)

import hashlib
import json
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from classco.core.errors import AppError
from classco.modules.billing.models import AuditEvent, Charge, ChargeSuggestion
from classco.modules.education.models import ClassEnrollment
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
from classco.modules.identity.models import Membership, Tenant, TenantSettings, UserAccount, utc_now
from classco.modules.pricing.models import PricingComponent, PricingVersion
from classco.modules.pricing.service import get_version_snapshot
from classco.modules.scheduling.models import ScheduledOccurrence

Identity = tuple[UserAccount, Tenant, Membership]


def _hash(payload: dict[str, Any]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _not_found(message: str = "The financial resource was not found.") -> AppError:
    return AppError("RESOURCE_NOT_FOUND", message, 404)


async def _get_or_create_credit_account(
    session: AsyncSession,
    tenant_id: UUID,
    student_id: UUID,
) -> CustomerCreditAccount:
    account = await session.scalar(
        select(CustomerCreditAccount)
        .where(
            CustomerCreditAccount.tenant_id == tenant_id,
            CustomerCreditAccount.student_id == student_id,
        )
        .with_for_update()
    )
    if account is not None:
        return account
    account = CustomerCreditAccount(
        tenant_id=tenant_id, student_id=student_id, created_at=utc_now()
    )
    try:
        async with session.begin_nested():
            session.add(account)
            await session.flush()
    except IntegrityError:
        account = await session.scalar(
            select(CustomerCreditAccount)
            .where(
                CustomerCreditAccount.tenant_id == tenant_id,
                CustomerCreditAccount.student_id == student_id,
            )
            .with_for_update()
        )
        if account is None:
            raise
    return account


async def _credit_balance(session: AsyncSession, tenant_id: UUID, account_id: UUID) -> int:
    balance = await session.scalar(
        select(
            func.coalesce(
                func.sum(
                    case(
                        (
                            FinancialJournalLine.direction == "credit",
                            FinancialJournalLine.amount_rial,
                        ),
                        else_=-FinancialJournalLine.amount_rial,
                    )
                ),
                0,
            )
        ).where(
            FinancialJournalLine.tenant_id == tenant_id,
            FinancialJournalLine.credit_account_id == account_id,
            FinancialJournalLine.account == "customer_credit",
        )
    )
    return int(balance or 0)


async def _tenant_local_date(session: AsyncSession, tenant_id: UUID) -> date:
    settings = await session.scalar(
        select(TenantSettings).where(TenantSettings.tenant_id == tenant_id)
    )
    timezone = "UTC" if settings is None else settings.timezone
    return datetime.now(UTC).astimezone(ZoneInfo(timezone)).date()


async def _post_journal(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    user_id: UUID,
    entry_type: str,
    idempotency_key: str,
    description: str,
    lines: list[tuple[str, str, int, str] | tuple[str, str, int, str, UUID | None]],
    charge_id: UUID | None = None,
    payment_id: UUID | None = None,
    refund_id: UUID | None = None,
    metadata: dict[str, Any] | None = None,
) -> FinancialJournal:
    if not lines or sum(line[2] for line in lines if line[1] == "debit") != sum(
        line[2] for line in lines if line[1] == "credit"
    ):
        raise AppError("UNBALANCED_JOURNAL", "A financial journal must balance.", 422)
    journal = FinancialJournal(
        tenant_id=tenant_id,
        entry_type=entry_type,
        status="draft",
        currency="IRR",
        charge_id=charge_id,
        payment_id=payment_id,
        refund_id=refund_id,
        idempotency_key=idempotency_key,
        description=description,
        metadata_json=metadata or {},
        posted_at=utc_now(),
        created_by_user_id=user_id,
    )
    session.add(journal)
    await session.flush()
    for line in lines:
        account, direction, amount, line_description = line[:4]
        session.add(
            FinancialJournalLine(
                tenant_id=tenant_id,
                journal_id=journal.id,
                account=account,
                direction=direction,
                amount_rial=amount,
                description=line_description,
                credit_account_id=line[4] if len(line) == 5 else None,
            )
        )
    await session.flush()
    journal.status = "posted"
    await session.flush()
    return journal


async def _payment_commitment_totals(
    session: AsyncSession, payment_id: UUID
) -> tuple[int, int, int, int, int]:
    allocated = int(
        await session.scalar(
            select(func.coalesce(func.sum(PaymentAllocation.amount_rial), 0)).where(
                PaymentAllocation.payment_id == payment_id
            )
        )
        or 0
    )
    package_spent = int(
        await session.scalar(
            select(func.coalesce(func.sum(PackagePurchase.amount_rial), 0)).where(
                PackagePurchase.payment_id == payment_id
            )
        )
        or 0
    )
    ordinary_refunded = int(
        await session.scalar(
            select(func.coalesce(func.sum(Refund.amount_rial), 0)).where(
                Refund.payment_id == payment_id,
                Refund.status == "posted",
                Refund.package_purchase_id.is_(None),
            )
        )
        or 0
    )
    package_refunded = int(
        await session.scalar(
            select(func.coalesce(func.sum(Refund.amount_rial), 0)).where(
                Refund.payment_id == payment_id,
                Refund.status == "posted",
                Refund.package_purchase_id.is_not(None),
            )
        )
        or 0
    )
    source_reversed = int(
        await session.scalar(
            select(func.coalesce(func.sum(RefundSourceAllocation.amount_rial), 0))
            .join(Refund, Refund.id == RefundSourceAllocation.refund_id)
            .where(Refund.payment_id == payment_id, Refund.status == "posted")
        )
        or 0
    )
    return allocated, package_spent, ordinary_refunded, package_refunded, source_reversed


def _ordinary_refundable_remainder(
    payment_amount: int,
    package_spent: int,
    ordinary_refunded: int,
) -> int:
    return payment_amount - package_spent - ordinary_refunded


async def post_charge(
    session: AsyncSession,
    identity: Identity,
    charge_id: UUID,
    idempotency_key: str,
    request_id: str | None = None,
) -> tuple[Charge, FinancialJournal]:
    user, tenant, _ = identity
    existing_by_key = await session.scalar(
        select(FinancialJournal).where(
            FinancialJournal.tenant_id == tenant.id,
            FinancialJournal.idempotency_key == idempotency_key,
        )
    )
    if existing_by_key is not None:
        if existing_by_key.charge_id != charge_id:
            raise AppError("IDEMPOTENCY_CONFLICT", "The idempotency key was already used.", 409)
        charge = await session.scalar(
            select(Charge).where(
                Charge.tenant_id == tenant.id, Charge.id == charge_id
            )
        )
        if charge is None:
            raise _not_found("The charge was not found.")
        return charge, existing_by_key
    charge = await session.scalar(
        select(Charge)
        .where(Charge.tenant_id == tenant.id, Charge.id == charge_id)
        .with_for_update()
    )
    if charge is None:
        raise _not_found("The charge was not found.")
    existing = await session.scalar(
        select(FinancialJournal).where(
            FinancialJournal.tenant_id == tenant.id,
            FinancialJournal.charge_id == charge.id,
        )
    )
    if existing is not None:
        if existing.idempotency_key != idempotency_key:
            raise AppError("IDEMPOTENCY_CONFLICT", "The charge has already been posted.", 409)
        return charge, existing
    if charge.status != "approved":
        raise AppError("CHARGE_REQUIRES_APPROVAL", "Only approved charges can be posted.", 409)
    try:
        async with session.begin_nested():
            journal = await _post_journal(
                session,
                tenant_id=tenant.id,
                user_id=user.id,
                entry_type="receivable",
                idempotency_key=idempotency_key,
                description="Approved charge receivable",
                charge_id=charge.id,
                lines=[
                    ("receivable", "debit", charge.amount_rial, "Approved amount owed"),
                    ("revenue", "credit", charge.amount_rial, "Approved charge revenue"),
                ],
                metadata={
                    "snapshot_id": str(charge.snapshot_id),
                    "suggestion_id": str(charge.suggestion_id),
                },
            )
    except IntegrityError as exc:
        existing_by_key = await session.scalar(
            select(FinancialJournal).where(
                FinancialJournal.tenant_id == tenant.id,
                FinancialJournal.idempotency_key == idempotency_key,
            )
        )
        if existing_by_key is None:
            raise
        if existing_by_key.charge_id != charge.id:
            raise AppError(
                "IDEMPOTENCY_CONFLICT", "The idempotency key was already used.", 409
            ) from exc
        return charge, existing_by_key
    session.add(
        AuditEvent(
            tenant_id=tenant.id,
            actor_user_id=user.id,
            action="finance.charge_posted",
            entity_type="financial_journal",
            entity_id=journal.id,
            after_json={"charge_id": str(charge.id), "amount_rial": charge.amount_rial},
            request_id=request_id,
            created_at=utc_now(),
        )
    )
    return charge, journal


async def create_payment(
    session: AsyncSession,
    identity: Identity,
    payload: Any,
    idempotency_key: str,
    request_id: str | None = None,
) -> Payment:
    user, tenant, _ = identity
    tenant_id = tenant.id
    request_hash = _hash(payload.model_dump(mode="json"))
    existing = await session.scalar(
        select(Payment).where(
            Payment.tenant_id == tenant_id, Payment.idempotency_key == idempotency_key
        )
    )
    if existing is not None:
        if existing.request_hash != request_hash:
            raise AppError("IDEMPOTENCY_CONFLICT", "The idempotency key was already used.", 409)
        return existing
    payment = Payment(
        tenant_id=tenant_id,
        student_id=payload.student_id,
        amount_rial=payload.amount_rial,
        currency="IRR",
        method=payload.method,
        payer=payload.payer,
        external_reference=payload.external_reference,
        note=payload.note,
        status="posted",
        idempotency_key=idempotency_key,
        request_hash=request_hash,
        received_at=payload.received_at,
        posted_at=utc_now(),
        created_by_user_id=user.id,
    )
    credit_account = (
        None
        if payload.student_id is None
        else await _get_or_create_credit_account(session, tenant_id, payload.student_id)
    )
    session.add(payment)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        existing = await session.scalar(
            select(Payment).where(
                Payment.tenant_id == tenant_id, Payment.idempotency_key == idempotency_key
            )
        )
        if existing is None:
            raise
        if existing.request_hash != request_hash:
            raise AppError(
                "IDEMPOTENCY_CONFLICT", "The idempotency key was already used.", 409
            ) from exc
        return existing
    await _post_journal(
        session,
        tenant_id=tenant_id,
        user_id=user.id,
        entry_type="payment",
        idempotency_key=f"{idempotency_key}:payment",
        description="Payment received",
        payment_id=payment.id,
        lines=[
            ("received_funds", "debit", payment.amount_rial, "Funds received"),
            (
                "customer_credit",
                "credit",
                payment.amount_rial,
                "Unallocated customer credit",
                None if credit_account is None else credit_account.id,
            ),
        ],
    )
    session.add(
        AuditEvent(
            tenant_id=tenant_id,
            actor_user_id=user.id,
            action="finance.payment_posted",
            entity_type="payment",
            entity_id=payment.id,
            after_json={"amount_rial": payment.amount_rial},
            request_id=request_id,
            created_at=utc_now(),
        )
    )
    return payment


async def allocate_payment(
    session: AsyncSession,
    identity: Identity,
    payment_id: UUID,
    payload: Any,
    idempotency_key: str,
    request_id: str | None = None,
) -> PaymentAllocation:
    user, tenant, _ = identity
    request_hash = _hash(payload.model_dump(mode="json"))
    existing = await session.scalar(
        select(PaymentAllocation).where(
            PaymentAllocation.tenant_id == tenant.id,
            PaymentAllocation.idempotency_key == idempotency_key,
        )
    )
    if existing is not None:
        if existing.request_hash != request_hash:
            raise AppError("IDEMPOTENCY_CONFLICT", "The idempotency key was already used.", 409)
        return existing
    payment = await session.scalar(
        select(Payment)
        .where(Payment.tenant_id == tenant.id, Payment.id == payment_id)
        .with_for_update()
    )
    charge = await session.scalar(
        select(Charge)
        .where(Charge.tenant_id == tenant.id, Charge.id == payload.charge_id)
        .with_for_update()
    )
    if payment is None or charge is None:
        raise _not_found("The payment or charge was not found.")
    existing = await session.scalar(
        select(PaymentAllocation).where(
            PaymentAllocation.tenant_id == tenant.id,
            PaymentAllocation.idempotency_key == idempotency_key,
        )
    )
    if existing is not None:
        if existing.request_hash != request_hash:
            raise AppError("IDEMPOTENCY_CONFLICT", "The idempotency key was already used.", 409)
        return existing
    if payment.status != "posted" or charge.status != "approved":
        raise AppError(
            "INVALID_FINANCIAL_STATE", "Payment and charge must be posted and approved.", 409
        )
    suggestion = await session.scalar(
        select(ChargeSuggestion).where(
            ChargeSuggestion.tenant_id == tenant.id, ChargeSuggestion.id == charge.suggestion_id
        )
    )
    if payment.student_id is not None and (
        suggestion is None or suggestion.student_id != payment.student_id
    ):
        raise AppError(
            "PAYMENT_CHARGE_OWNER_MISMATCH",
            "Payment credit can only settle the owner's charge.",
            409,
        )
    allocated_payment = await session.scalar(
        select(func.coalesce(func.sum(PaymentAllocation.amount_rial), 0)).where(
            PaymentAllocation.tenant_id == tenant.id, PaymentAllocation.payment_id == payment.id
        )
    )
    package_spent = await session.scalar(
        select(func.coalesce(func.sum(PackagePurchase.amount_rial), 0)).where(
            PackagePurchase.tenant_id == tenant.id, PackagePurchase.payment_id == payment.id
        )
    )
    refunded = await session.scalar(
        select(func.coalesce(func.sum(Refund.amount_rial), 0)).where(
            Refund.tenant_id == tenant.id,
            Refund.payment_id == payment.id,
            Refund.status == "posted",
        )
    )
    allocated_charge = await session.scalar(
        select(func.coalesce(func.sum(PaymentAllocation.amount_rial), 0)).where(
            PaymentAllocation.tenant_id == tenant.id, PaymentAllocation.charge_id == charge.id
        )
    )
    if payload.amount_rial > payment.amount_rial - int(allocated_payment or 0) - int(
        package_spent or 0
    ) - int(refunded or 0):
        raise AppError(
            "PAYMENT_ALLOCATION_EXCEEDS_REMAINDER",
            "The allocation exceeds available payment credit.",
            409,
        )
    if payload.amount_rial > charge.amount_rial - int(allocated_charge or 0):
        raise AppError(
            "PAYMENT_ALLOCATION_EXCEEDS_REMAINDER",
            "The allocation exceeds the charge remainder.",
            409,
        )
    credit_account = (
        None
        if payment.student_id is None
        else await _get_or_create_credit_account(session, tenant.id, payment.student_id)
    )
    allocation = PaymentAllocation(
        tenant_id=tenant.id,
        payment_id=payment.id,
        credit_account_id=None if credit_account is None else credit_account.id,
        charge_id=charge.id,
        amount_rial=payload.amount_rial,
        idempotency_key=idempotency_key,
        request_hash=request_hash,
        created_by_user_id=user.id,
        created_at=utc_now(),
    )
    try:
        async with session.begin_nested():
            session.add(allocation)
            await session.flush()
    except IntegrityError as exc:
        existing = await session.scalar(
            select(PaymentAllocation).where(
                PaymentAllocation.tenant_id == tenant.id,
                PaymentAllocation.idempotency_key == idempotency_key,
            )
        )
        if existing is None:
            raise
        if existing.request_hash != request_hash:
            raise AppError(
                "IDEMPOTENCY_CONFLICT", "The idempotency key was already used.", 409
            ) from exc
        return existing
    await _post_journal(
        session,
        tenant_id=tenant.id,
        user_id=user.id,
        entry_type="allocation",
        idempotency_key=f"{idempotency_key}:allocation",
        description="Payment allocated to receivable",
        payment_id=payment.id,
        lines=[
            (
                "customer_credit",
                "debit",
                allocation.amount_rial,
                "Applied customer credit",
                None if credit_account is None else credit_account.id,
            ),
            ("receivable", "credit", allocation.amount_rial, "Settled receivable"),
        ],
        metadata={"charge_id": str(charge.id), "allocation_id": str(allocation.id)},
    )
    return allocation


async def get_customer_credit(
    session: AsyncSession,
    identity: Identity,
    account_id: UUID,
) -> tuple[CustomerCreditAccount, int]:
    _, tenant, _ = identity
    account = await session.scalar(
        select(CustomerCreditAccount).where(
            CustomerCreditAccount.tenant_id == tenant.id, CustomerCreditAccount.id == account_id
        )
    )
    if account is None:
        raise _not_found("The customer credit account was not found.")
    return account, await _credit_balance(session, tenant.id, account.id)


async def allocate_customer_credit(
    session: AsyncSession,
    identity: Identity,
    account_id: UUID,
    payload: Any,
    idempotency_key: str,
    request_id: str | None = None,
) -> PaymentAllocation:
    user, tenant, _ = identity
    request_hash = _hash(payload.model_dump(mode="json"))
    existing = await session.scalar(
        select(PaymentAllocation).where(
            PaymentAllocation.tenant_id == tenant.id,
            PaymentAllocation.idempotency_key == idempotency_key,
        )
    )
    if existing is not None:
        if existing.request_hash != request_hash:
            raise AppError("IDEMPOTENCY_CONFLICT", "The idempotency key was already used.", 409)
        return existing
    account = await session.scalar(
        select(CustomerCreditAccount)
        .where(CustomerCreditAccount.tenant_id == tenant.id, CustomerCreditAccount.id == account_id)
        .with_for_update()
    )
    charge = await session.scalar(
        select(Charge)
        .where(Charge.tenant_id == tenant.id, Charge.id == payload.charge_id)
        .with_for_update()
    )
    if account is None or charge is None:
        raise _not_found("The customer credit account or charge was not found.")
    existing = await session.scalar(
        select(PaymentAllocation).where(
            PaymentAllocation.tenant_id == tenant.id,
            PaymentAllocation.idempotency_key == idempotency_key,
        )
    )
    if existing is not None:
        if existing.request_hash != request_hash:
            raise AppError("IDEMPOTENCY_CONFLICT", "The idempotency key was already used.", 409)
        return existing
    if charge.status != "approved":
        raise AppError("INVALID_FINANCIAL_STATE", "The charge must be approved.", 409)
    suggestion = await session.scalar(
        select(ChargeSuggestion).where(
            ChargeSuggestion.tenant_id == tenant.id, ChargeSuggestion.id == charge.suggestion_id
        )
    )
    if suggestion is None or suggestion.student_id != account.student_id:
        raise AppError(
            "CUSTOMER_CREDIT_CHARGE_MISMATCH",
            "Customer credit can only settle the owner's charge.",
            409,
        )
    balance = await _credit_balance(session, tenant.id, account.id)
    allocated_charge = await session.scalar(
        select(func.coalesce(func.sum(PaymentAllocation.amount_rial), 0)).where(
            PaymentAllocation.tenant_id == tenant.id, PaymentAllocation.charge_id == charge.id
        )
    )
    if payload.amount_rial > balance or payload.amount_rial > charge.amount_rial - int(
        allocated_charge or 0
    ):
        raise AppError(
            "CUSTOMER_CREDIT_EXCEEDS_REMAINDER",
            "The credit or charge remainder is insufficient.",
            409,
        )
    allocation = PaymentAllocation(
        tenant_id=tenant.id,
        payment_id=None,
        credit_account_id=account.id,
        charge_id=charge.id,
        amount_rial=payload.amount_rial,
        idempotency_key=idempotency_key,
        request_hash=request_hash,
        created_by_user_id=user.id,
        created_at=utc_now(),
    )
    try:
        async with session.begin_nested():
            session.add(allocation)
            await session.flush()
    except IntegrityError as exc:
        existing = await session.scalar(
            select(PaymentAllocation).where(
                PaymentAllocation.tenant_id == tenant.id,
                PaymentAllocation.idempotency_key == idempotency_key,
            )
        )
        if existing is None:
            raise
        if existing.request_hash != request_hash:
            raise AppError(
                "IDEMPOTENCY_CONFLICT", "The idempotency key was already used.", 409
            ) from exc
        return existing
    await _post_journal(
        session,
        tenant_id=tenant.id,
        user_id=user.id,
        entry_type="credit_allocation",
        idempotency_key=f"{idempotency_key}:allocation",
        description="Customer credit allocated to receivable",
        lines=[
            (
                "customer_credit",
                "debit",
                allocation.amount_rial,
                "Applied owned customer credit",
                account.id,
            ),
            ("receivable", "credit", allocation.amount_rial, "Settled receivable"),
        ],
        metadata={
            "charge_id": str(charge.id),
            "allocation_id": str(allocation.id),
            "credit_account_id": str(account.id),
        },
    )
    session.add(
        AuditEvent(
            tenant_id=tenant.id,
            actor_user_id=user.id,
            action="finance.customer_credit_allocated",
            entity_type="payment_allocation",
            entity_id=allocation.id,
            after_json={
                "credit_account_id": str(account.id),
                "charge_id": str(charge.id),
                "amount_rial": allocation.amount_rial,
            },
            request_id=request_id,
            created_at=utc_now(),
        )
    )
    return allocation


async def refund_payment(
    session: AsyncSession,
    identity: Identity,
    payment_id: UUID,
    payload: Any,
    idempotency_key: str,
    request_id: str | None = None,
) -> Refund:
    user, tenant, _ = identity
    request_hash = _hash(payload.model_dump(mode="json"))
    existing = await session.scalar(
        select(Refund).where(
            Refund.tenant_id == tenant.id, Refund.idempotency_key == idempotency_key
        )
    )
    if existing is not None:
        if existing.request_hash != request_hash:
            raise AppError("IDEMPOTENCY_CONFLICT", "The idempotency key was already used.", 409)
        return existing
    if payload.package_purchase_id is not None:
        return await refund_package_purchase(
            session, identity, payment_id, payload, idempotency_key, request_id
        )
    if payload.amount_rial is None:
        raise AppError("REFUND_AMOUNT_REQUIRED", "A payment refund requires an amount.", 422)
    payment = await session.scalar(
        select(Payment)
        .where(Payment.tenant_id == tenant.id, Payment.id == payment_id)
        .with_for_update()
    )
    if payment is None:
        raise _not_found("The payment was not found.")
    existing = await session.scalar(
        select(Refund).where(
            Refund.tenant_id == tenant.id, Refund.idempotency_key == idempotency_key
        )
    )
    if existing is not None:
        if existing.request_hash != request_hash:
            raise AppError("IDEMPOTENCY_CONFLICT", "The idempotency key was already used.", 409)
        return existing
    _, package_spent, ordinary_refunded, _, _ = await _payment_commitment_totals(
        session, payment.id
    )
    if payload.amount_rial > _ordinary_refundable_remainder(
        payment.amount_rial, package_spent, ordinary_refunded
    ):
        raise AppError(
            "REFUND_EXCEEDS_REMAINDER", "The refund exceeds the refundable payment balance.", 409
        )
    source_allocations: list[tuple[PaymentAllocation, FinancialJournalLine, int]] = []
    remaining_source_amount = payload.amount_rial
    legacy_reserved = await session.scalar(
        select(func.coalesce(func.sum(Refund.amount_rial), 0))
        .where(
            Refund.tenant_id == tenant.id,
            Refund.payment_id == payment.id,
            Refund.status == "posted",
            Refund.source_charge_id.is_not(None),
            Refund.source_journal_id.is_not(None),
            ~select(RefundSourceAllocation.id)
            .where(
                RefundSourceAllocation.tenant_id == Refund.tenant_id,
                RefundSourceAllocation.refund_id == Refund.id,
            )
            .exists(),
        )
    )
    legacy_reserved_remaining = int(legacy_reserved or 0)
    allocations = list(
        await session.scalars(
            select(PaymentAllocation)
            .where(
                PaymentAllocation.tenant_id == tenant.id,
                PaymentAllocation.payment_id == payment.id,
            )
            .order_by(PaymentAllocation.created_at.asc(), PaymentAllocation.id.asc())
            .with_for_update()
        )
    )
    for allocation in allocations:
        if remaining_source_amount <= 0:
            break
        source_refunded = await session.scalar(
            select(func.coalesce(func.sum(RefundSourceAllocation.amount_rial), 0)).where(
                RefundSourceAllocation.tenant_id == tenant.id,
                RefundSourceAllocation.payment_allocation_id == allocation.id,
            )
        )
        available = allocation.amount_rial - int(source_refunded or 0)
        if legacy_reserved_remaining > 0:
            reserved = min(available, legacy_reserved_remaining)
            available -= reserved
            legacy_reserved_remaining -= reserved
        if available <= 0:
            continue
        source_line = await session.scalar(
            select(FinancialJournalLine)
            .join(
                FinancialJournal,
                (FinancialJournal.tenant_id == FinancialJournalLine.tenant_id)
                & (FinancialJournal.id == FinancialJournalLine.journal_id),
            )
            .where(
                FinancialJournalLine.tenant_id == tenant.id,
                FinancialJournalLine.direction == "credit",
                FinancialJournal.tenant_id == tenant.id,
                FinancialJournal.charge_id == allocation.charge_id,
                FinancialJournal.entry_type == "receivable",
                FinancialJournal.status == "posted",
            )
            .order_by(FinancialJournalLine.id.asc())
        )
        if source_line is None:
            raise AppError(
                "REFUND_SOURCE_INCOMPLETE",
                "An allocated refund requires a posted source charge journal.",
                409,
            )
        source_amount = min(remaining_source_amount, available)
        source_allocations.append((allocation, source_line, source_amount))
        remaining_source_amount -= source_amount

    source_charge_id = (
        None if not source_allocations else source_allocations[0][0].charge_id
    )
    source_journal_id = (
        None if not source_allocations else source_allocations[0][1].journal_id
    )
    refund = Refund(
        tenant_id=tenant.id,
        payment_id=payment.id,
        amount_rial=payload.amount_rial,
        source_charge_id=source_charge_id,
        source_journal_id=source_journal_id,
        reason=payload.reason,
        status="posted",
        idempotency_key=idempotency_key,
        request_hash=request_hash,
        created_by_user_id=user.id,
        created_at=utc_now(),
    )
    session.add(refund)
    await session.flush()
    if source_allocations:
        if payment.student_id is None:
            raise AppError(
                "REFUND_SOURCE_INCOMPLETE",
                "An allocated refund requires a student.",
                409,
            )
        for allocation, source_line, source_amount in source_allocations:
            session.add(
                RefundSourceAllocation(
                    tenant_id=tenant.id,
                    refund_id=refund.id,
                    payment_allocation_id=allocation.id,
                    source_journal_line_id=source_line.id,
                    amount_rial=source_amount,
                    created_at=utc_now(),
                )
            )
        credit_account = await _get_or_create_credit_account(
            session, tenant.id, payment.student_id
        )
        await _post_journal(
            session,
            tenant_id=tenant.id,
            user_id=user.id,
            entry_type="refund",
            idempotency_key=f"{idempotency_key}:refund",
            description="Approved refund issued as internal customer credit",
            payment_id=payment.id,
            refund_id=refund.id,
            lines=[
                *[
                    (
                        source_line.account,
                        "debit",
                        source_amount,
                        "Reverse source charge revenue",
                    )
                    for _, source_line, source_amount in source_allocations
                ],
                (
                    "customer_credit",
                    "credit",
                    sum(source_amount for _, _, source_amount in source_allocations),
                    "Internal customer credit liability",
                    credit_account.id,
                ),
            ],
            metadata={
                "source_allocations": [
                    {
                        "allocation_id": str(allocation.id),
                        "source_journal_line_id": str(source_line.id),
                        "amount_rial": source_amount,
                    }
                    for allocation, source_line, source_amount in source_allocations
                ],
            },
        )
    session.add(
        AuditEvent(
            tenant_id=tenant.id,
            actor_user_id=user.id,
            action="finance.payment_refund_approved",
            entity_type="refund",
            entity_id=refund.id,
            reason=refund.reason,
            request_id=request_id,
            created_at=utc_now(),
        )
    )
    return refund


async def refund_package_purchase(
    session: AsyncSession,
    identity: Identity,
    payment_id: UUID,
    payload: Any,
    idempotency_key: str,
    request_id: str | None = None,
) -> Refund:
    user, tenant, _ = identity
    request_hash = _hash(payload.model_dump(mode="json"))
    existing = await session.scalar(
        select(Refund).where(
            Refund.tenant_id == tenant.id, Refund.idempotency_key == idempotency_key
        )
    )
    if existing is not None:
        if existing.request_hash != request_hash:
            raise AppError("IDEMPOTENCY_CONFLICT", "The idempotency key was already used.", 409)
        return existing
    purchase = await session.scalar(
        select(PackagePurchase)
        .where(
            PackagePurchase.tenant_id == tenant.id,
            PackagePurchase.id == payload.package_purchase_id,
            PackagePurchase.payment_id == payment_id,
        )
        .with_for_update()
    )
    payment = await session.scalar(
        select(Payment)
        .where(Payment.tenant_id == tenant.id, Payment.id == payment_id)
        .with_for_update()
    )
    if purchase is None or payment is None:
        raise _not_found("The package purchase or payment was not found.")
    existing = await session.scalar(
        select(Refund).where(
            Refund.tenant_id == tenant.id, Refund.idempotency_key == idempotency_key
        )
    )
    if existing is not None:
        if existing.request_hash != request_hash:
            raise AppError("IDEMPOTENCY_CONFLICT", "The idempotency key was already used.", 409)
        return existing
    if purchase.unit == "rial":
        raise AppError(
            "STORED_VALUE_REFUND_UNVALUED",
            "Stored-value refunds require an approved valuation rule.",
            422,
        )
    quantity = payload.quantity
    if quantity is None:
        raise AppError("REFUND_QUANTITY_REQUIRED", "Package refunds require a quantity.", 422)
    grant = await session.scalar(
        select(EntitlementGrant)
        .where(EntitlementGrant.tenant_id == tenant.id, EntitlementGrant.purchase_id == purchase.id)
        .with_for_update()
    )
    if grant is None:
        raise _not_found("The package entitlement grant was not found.")
    positive = await session.scalar(
        select(func.coalesce(func.sum(EntitlementMovement.quantity), 0)).where(
            EntitlementMovement.tenant_id == tenant.id,
            EntitlementMovement.grant_id == grant.id,
            EntitlementMovement.movement_type.in_(["grant", "restore", "adjust"]),
        )
    )
    negative = await session.scalar(
        select(func.coalesce(func.sum(EntitlementMovement.quantity), 0)).where(
            EntitlementMovement.tenant_id == tenant.id,
            EntitlementMovement.grant_id == grant.id,
            EntitlementMovement.movement_type.in_(["consume", "expire", "reverse"]),
        )
    )
    available = int(positive or 0) - int(negative or 0)
    if quantity > available:
        raise AppError(
            "REFUND_EXCEEDS_UNUSED_ENTITLEMENT", "Consumed entitlement cannot be refunded.", 409
        )
    prior = await session.scalar(
        select(func.coalesce(func.sum(Refund.amount_rial), 0)).where(
            Refund.tenant_id == tenant.id,
            Refund.package_purchase_id == purchase.id,
            Refund.status == "posted",
        )
    )
    calculated = int(
        (Decimal(purchase.amount_rial) * Decimal(quantity) / Decimal(purchase.quantity)).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
    )
    amount = min(calculated, purchase.amount_rial - int(prior or 0))
    if amount <= 0:
        raise AppError(
            "REFUND_EXCEEDS_REMAINDER",
            "The package purchase has no refundable financial remainder.",
            409,
        )
    grant_movement = await session.scalar(
        select(EntitlementMovement)
        .where(
            EntitlementMovement.tenant_id == tenant.id,
            EntitlementMovement.grant_id == grant.id,
            EntitlementMovement.movement_type == "grant",
        )
        .order_by(EntitlementMovement.created_at.asc())
        .with_for_update()
    )
    credit_account = await _get_or_create_credit_account(session, tenant.id, purchase.student_id)
    refund = Refund(
        tenant_id=tenant.id,
        payment_id=payment.id,
        package_purchase_id=purchase.id,
        grant_id=grant.id,
        credit_account_id=credit_account.id,
        amount_rial=amount,
        refunded_quantity=quantity,
        reason=payload.reason,
        status="posted",
        idempotency_key=idempotency_key,
        request_hash=request_hash,
        created_by_user_id=user.id,
        created_at=utc_now(),
    )
    session.add(refund)
    await session.flush()
    session.add(
        EntitlementOperation(
            id=refund.id,
            tenant_id=tenant.id,
            account_id=grant.account_id,
            movement_type="reverse",
            quantity=quantity,
            idempotency_key=f"{idempotency_key}:entitlement",
            request_hash=request_hash,
            created_by_user_id=user.id,
            created_at=utc_now(),
        )
    )
    await session.flush()
    session.add(
        EntitlementMovement(
            tenant_id=tenant.id,
            account_id=grant.account_id,
            grant_id=grant.id,
            movement_type="reverse",
            quantity=quantity,
            reason=f"Package refund {refund.id}",
            reversal_of_movement_id=None if grant_movement is None else grant_movement.id,
            operation_id=refund.id,
            idempotency_key=f"{idempotency_key}:entitlement",
            request_hash=request_hash,
            effective_at=utc_now(),
            created_by_user_id=user.id,
            created_at=utc_now(),
        )
    )
    await _post_journal(
        session,
        tenant_id=tenant.id,
        user_id=user.id,
        entry_type="refund",
        idempotency_key=f"{idempotency_key}:refund",
        description="Package refund credited internally",
        payment_id=payment.id,
        refund_id=refund.id,
        lines=[
            ("revenue", "debit", amount, "Reverse package revenue"),
            (
                "customer_credit",
                "credit",
                amount,
                "Customer credit issued internally",
                credit_account.id,
            ),
        ],
        metadata={"package_purchase_id": str(purchase.id), "quantity": quantity},
    )
    session.add(
        AuditEvent(
            tenant_id=tenant.id,
            actor_user_id=user.id,
            action="finance.package_refunded",
            entity_type="refund",
            entity_id=refund.id,
            reason=refund.reason,
            request_id=request_id,
            created_at=utc_now(),
        )
    )
    return refund


async def report_external_refund_settlement(
    session: AsyncSession,
    identity: Identity,
    refund_id: UUID,
    payload: Any,
    idempotency_key: str,
    request_id: str | None = None,
) -> ExternalRefundSettlement:
    user, tenant, _ = identity
    request_hash = _hash(payload.model_dump(mode="json"))
    refund = await session.scalar(
        select(Refund)
        .where(Refund.tenant_id == tenant.id, Refund.id == refund_id)
        .with_for_update()
    )
    if refund is None:
        raise _not_found("The refund was not found.")
    existing = await session.scalar(
        select(ExternalRefundSettlement).where(
            ExternalRefundSettlement.tenant_id == tenant.id,
            ExternalRefundSettlement.idempotency_key == idempotency_key,
        )
    )
    if existing is not None:
        if existing.request_hash != request_hash or existing.refund_id != refund.id:
            raise AppError("IDEMPOTENCY_CONFLICT", "The idempotency key was already used.", 409)
        return existing
    existing_refund = await session.scalar(
        select(ExternalRefundSettlement).where(
            ExternalRefundSettlement.tenant_id == tenant.id,
            ExternalRefundSettlement.refund_id == refund.id,
        )
    )
    if existing_refund is not None:
        if (
            existing_refund.idempotency_key != idempotency_key
            or existing_refund.request_hash != request_hash
        ):
            raise AppError(
                "IDEMPOTENCY_CONFLICT",
                "An external settlement is already recorded for this refund.",
                409,
            )
        return existing_refund
    settlement = ExternalRefundSettlement(
        tenant_id=tenant.id,
        refund_id=refund.id,
        external_reference=payload.external_reference,
        note=payload.note,
        idempotency_key=idempotency_key,
        request_hash=request_hash,
        reported_by_user_id=user.id,
        reported_at=utc_now(),
    )
    try:
        async with session.begin_nested():
            session.add(settlement)
            session.add(
                AuditEvent(
                    tenant_id=tenant.id,
                    actor_user_id=user.id,
                    action="finance.external_refund_settlement_reported",
                    entity_type="refund",
                    entity_id=refund.id,
                    after_json={"external_reference": payload.external_reference},
                    request_id=request_id,
                    created_at=utc_now(),
                )
            )
            await session.flush()
    except IntegrityError as exc:
        existing = await session.scalar(
            select(ExternalRefundSettlement).where(
                ExternalRefundSettlement.tenant_id == tenant.id,
                ExternalRefundSettlement.idempotency_key == idempotency_key,
            )
        )
        if existing is None:
            existing = await session.scalar(
                select(ExternalRefundSettlement).where(
                    ExternalRefundSettlement.tenant_id == tenant.id,
                    ExternalRefundSettlement.refund_id == refund.id,
                )
            )
        if existing is None:
            raise
        if existing.request_hash != request_hash or existing.refund_id != refund.id:
            raise AppError(
                "IDEMPOTENCY_CONFLICT", "The idempotency key was already used.", 409
            ) from exc
        return existing
    return settlement


async def purchase_package(
    session: AsyncSession,
    identity: Identity,
    payload: Any,
    idempotency_key: str,
    request_id: str | None = None,
) -> PackagePurchase:
    user, tenant, _ = identity
    request_hash = _hash(payload.model_dump(mode="json"))
    existing = await session.scalar(
        select(PackagePurchase).where(
            PackagePurchase.tenant_id == tenant.id,
            PackagePurchase.idempotency_key == idempotency_key,
        )
    )
    if existing is not None:
        if existing.request_hash != request_hash:
            raise AppError("IDEMPOTENCY_CONFLICT", "The idempotency key was already used.", 409)
        return existing
    enrollment = await session.scalar(
        select(ClassEnrollment).where(
            ClassEnrollment.tenant_id == tenant.id,
            ClassEnrollment.id == payload.enrollment_id,
            ClassEnrollment.student_id == payload.student_id,
        )
    )
    version = await session.scalar(
        select(PricingVersion).where(
            PricingVersion.tenant_id == tenant.id, PricingVersion.id == payload.pricing_version_id
        )
    )
    component = await session.scalar(
        select(PricingComponent).where(
            PricingComponent.tenant_id == tenant.id,
            PricingComponent.pricing_version_id == payload.pricing_version_id,
            PricingComponent.id == payload.component_id,
        )
    )
    if enrollment is None or version is None or component is None:
        raise _not_found("The package, version, or enrollment was not found.")
    if component.model not in {"package_sessions", "package_duration", "stored_value"}:
        raise AppError("INVALID_PACKAGE_COMPONENT", "The selected component is not a package.", 422)
    quantity = (
        component.included_sessions
        if component.model == "package_sessions"
        else component.included_minutes
    )
    unit = "session" if component.model == "package_sessions" else "minute"
    if component.model == "stored_value":
        quantity = component.amount_rial
        unit = "rial"
    if not quantity or quantity <= 0:
        raise AppError(
            "INVALID_PACKAGE_COMPONENT", "The package has no positive entitlement quantity.", 422
        )
    if component.amount_rial > 0 and payload.payment_id is None:
        raise AppError(
            "PAYMENT_REQUIRED", "An explicit payment is required for this package purchase.", 422
        )
    payment = None
    if payload.payment_id is not None:
        payment = await session.scalar(
            select(Payment)
            .where(Payment.tenant_id == tenant.id, Payment.id == payload.payment_id)
            .with_for_update()
        )
        if payment is None:
            raise _not_found("The payment was not found.")
        if payment.status != "posted":
            raise AppError(
                "PAYMENT_NOT_POSTED",
                "Only posted payments can fund a package purchase.",
                409,
            )
        if payment.student_id is None:
            raise AppError(
                "PAYMENT_OWNER_REQUIRED",
                "A package purchase requires a payment owned by the same student.",
                409,
            )
        if payment.student_id is not None and payment.student_id != payload.student_id:
            raise AppError(
                "PAYMENT_PURCHASE_OWNER_MISMATCH",
                "A payment may only fund the same student's package.",
                409,
            )
        allocated = await session.scalar(
            select(func.coalesce(func.sum(PaymentAllocation.amount_rial), 0)).where(
                PaymentAllocation.tenant_id == tenant.id, PaymentAllocation.payment_id == payment.id
            )
        )
        package_spent = await session.scalar(
            select(func.coalesce(func.sum(PackagePurchase.amount_rial), 0)).where(
                PackagePurchase.tenant_id == tenant.id, PackagePurchase.payment_id == payment.id
            )
        )
        _, package_spent, ordinary_refunded, package_refunded, _ = (
            await _payment_commitment_totals(session, payment.id)
        )
        if component.amount_rial > payment.amount_rial - int(allocated or 0) - package_spent - (
            ordinary_refunded + package_refunded
        ):
            raise AppError(
                "PAYMENT_ALLOCATION_EXCEEDS_REMAINDER",
                "The payment cannot fund this package purchase.",
                409,
            )
    snapshot = await get_version_snapshot(session, tenant.id, version.id)
    purchase = PackagePurchase(
        tenant_id=tenant.id,
        pricing_version_id=version.id,
        component_id=component.id,
        payment_id=None if payment is None else payment.id,
        student_id=payload.student_id,
        enrollment_id=payload.enrollment_id,
        quantity=int(quantity),
        amount_rial=component.amount_rial,
        unit=unit,
        expires_at=payload.expires_at,
        snapshot_json={
            "pricing_version_id": snapshot.version_id,
            "version_number": snapshot.version_number,
            "component_id": str(component.id),
            "component_model": component.model,
            "amount_rial": component.amount_rial,
            "quantity": int(quantity),
            "unit": unit,
        },
        idempotency_key=idempotency_key,
        request_hash=request_hash,
        created_by_user_id=user.id,
        created_at=utc_now(),
    )
    try:
        async with session.begin_nested():
            session.add(purchase)
            await session.flush()
    except IntegrityError as exc:
        existing = await session.scalar(
            select(PackagePurchase).where(
                PackagePurchase.tenant_id == tenant.id,
                PackagePurchase.idempotency_key == idempotency_key,
            )
        )
        if existing is None:
            raise
        if existing.request_hash != request_hash:
            raise AppError(
                "IDEMPOTENCY_CONFLICT", "The idempotency key was already used.", 409
            ) from exc
        return existing
    account = await session.scalar(
        select(EntitlementAccount)
        .where(
            EntitlementAccount.tenant_id == tenant.id,
            EntitlementAccount.enrollment_id == enrollment.id,
            EntitlementAccount.entitlement_type
            == (
                "sessions"
                if unit == "session"
                else "minutes"
                if unit == "minute"
                else "stored_value"
            ),
            EntitlementAccount.unit == unit,
        )
        .with_for_update()
    )
    if account is None:
        account = EntitlementAccount(
            tenant_id=tenant.id,
            enrollment_id=enrollment.id,
            entitlement_type="sessions"
            if unit == "session"
            else "minutes"
            if unit == "minute"
            else "stored_value",
            unit=unit,
            created_at=utc_now(),
        )
        try:
            async with session.begin_nested():
                session.add(account)
                await session.flush()
        except IntegrityError:
            account = await session.scalar(
                select(EntitlementAccount)
                .where(
                    EntitlementAccount.tenant_id == tenant.id,
                    EntitlementAccount.enrollment_id == enrollment.id,
                    EntitlementAccount.entitlement_type
                    == (
                        "sessions"
                        if unit == "session"
                        else "minutes"
                        if unit == "minute"
                        else "stored_value"
                    ),
                    EntitlementAccount.unit == unit,
                )
                .with_for_update()
            )
            if account is None:
                raise
    grant = EntitlementGrant(
        tenant_id=tenant.id,
        account_id=account.id,
        purchase_id=purchase.id,
        quantity=int(quantity),
        expires_at=payload.expires_at,
        policy_snapshot={
            "expiry": "explicit",
            "rollover": False,
            "consumption_order": "oldest_expiring_first",
            "restoration": "explicit_reversal",
        },
        created_at=utc_now(),
    )
    session.add(grant)
    await session.flush()
    grant_operation = EntitlementOperation(
        tenant_id=tenant.id,
        account_id=account.id,
        movement_type="grant",
        quantity=int(quantity),
        idempotency_key=f"{idempotency_key}:grant",
        request_hash=_hash({"purchase": str(purchase.id), "quantity": int(quantity)}),
        created_by_user_id=user.id,
        created_at=utc_now(),
    )
    session.add(grant_operation)
    await session.flush()
    session.add(
        EntitlementMovement(
            tenant_id=tenant.id,
            account_id=account.id,
            grant_id=grant.id,
            movement_type="grant",
            quantity=int(quantity),
            reason="Package purchase grant",
            operation_id=grant_operation.id,
            idempotency_key=f"{idempotency_key}:grant",
            request_hash=_hash({"purchase": str(purchase.id), "quantity": int(quantity)}),
            effective_at=utc_now(),
            created_by_user_id=user.id,
            created_at=utc_now(),
        )
    )
    if payment is not None and component.amount_rial > 0:
        credit_account = await _get_or_create_credit_account(
            session, tenant.id, purchase.student_id
        )
        await _post_journal(
            session,
            tenant_id=tenant.id,
            user_id=user.id,
            entry_type="package_purchase",
            idempotency_key=f"{idempotency_key}:payment",
            description="Package purchase applied to customer credit",
            payment_id=payment.id,
            lines=[
                (
                    "customer_credit",
                    "debit",
                    component.amount_rial,
                    "Package purchase payment",
                    credit_account.id,
                ),
                ("revenue", "credit", component.amount_rial, "Package purchase revenue"),
            ],
            metadata={"purchase_id": str(purchase.id)},
        )
    session.add(
        AuditEvent(
            tenant_id=tenant.id,
            actor_user_id=user.id,
            action="finance.package_purchased",
            entity_type="package_purchase",
            entity_id=purchase.id,
            after_json=purchase.snapshot_json,
            request_id=request_id,
            created_at=utc_now(),
        )
    )
    return purchase


async def move_entitlement(
    session: AsyncSession,
    identity: Identity,
    account_id: UUID,
    payload: Any,
    idempotency_key: str,
    movement_type: str,
    request_id: str | None = None,
) -> EntitlementMovement:
    user, tenant, _ = identity
    request_hash = _hash(payload.model_dump(mode="json"))
    existing_operation = await session.scalar(
        select(EntitlementOperation).where(
            EntitlementOperation.tenant_id == tenant.id,
            EntitlementOperation.idempotency_key == idempotency_key,
        )
    )
    if existing_operation is not None:
        if existing_operation.request_hash != request_hash:
            raise AppError("IDEMPOTENCY_CONFLICT", "The idempotency key was already used.", 409)
        existing_movement = await session.scalar(
            select(EntitlementMovement)
            .where(
                EntitlementMovement.tenant_id == tenant.id,
                EntitlementMovement.operation_id == existing_operation.id,
            )
            .order_by(EntitlementMovement.created_at.asc(), EntitlementMovement.id.asc())
        )
        if existing_movement is None:
            raise AppError(
                "ENTITLEMENT_OPERATION_INCOMPLETE",
                "The entitlement operation has no allocations.",
                409,
            )
        return existing_movement
    account = await session.scalar(
        select(EntitlementAccount)
        .where(EntitlementAccount.tenant_id == tenant.id, EntitlementAccount.id == account_id)
        .with_for_update()
    )
    if account is None:
        raise _not_found("The entitlement account was not found.")
    source_movement = None
    if movement_type == "restore":
        if payload.source_movement_id is None:
            raise AppError(
                "RESTORE_SOURCE_REQUIRED",
                "A restoration must reference the consumed movement being restored.",
                422,
            )
        source_movement = await session.scalar(
            select(EntitlementMovement)
            .where(
                EntitlementMovement.tenant_id == tenant.id,
                EntitlementMovement.id == payload.source_movement_id,
                EntitlementMovement.account_id == account.id,
                EntitlementMovement.movement_type == "consume",
            )
            .with_for_update()
        )
        if source_movement is None:
            raise _not_found("The source entitlement movement was not found.")
        grant = await session.scalar(
            select(EntitlementGrant)
            .where(
                EntitlementGrant.tenant_id == tenant.id,
                EntitlementGrant.id == source_movement.grant_id,
            )
            .with_for_update()
        )
        source_occurrence = (
            None
            if source_movement.occurrence_id is None
            else await session.scalar(
                select(ScheduledOccurrence).where(
                    ScheduledOccurrence.tenant_id == tenant.id,
                    ScheduledOccurrence.id == source_movement.occurrence_id,
                )
            )
        )
        decision_date = (
            source_occurrence.local_occurrence_date
            if source_occurrence is not None and source_occurrence.local_occurrence_date is not None
            else await _tenant_local_date(session, tenant.id)
        )
        if grant is None or (grant.expires_at is not None and grant.expires_at < decision_date):
            raise AppError("ENTITLEMENT_EXPIRED", "An expired entitlement cannot be restored.", 409)
        restored = await session.scalar(
            select(func.coalesce(func.sum(EntitlementMovement.quantity), 0)).where(
                EntitlementMovement.tenant_id == tenant.id,
                EntitlementMovement.reversal_of_movement_id == source_movement.id,
                EntitlementMovement.movement_type == "restore",
            )
        )
        if payload.quantity > source_movement.quantity - int(restored or 0):
            raise AppError(
                "RESTORE_EXCEEDS_SOURCE",
                "The restoration exceeds the consumed source movement.",
                409,
            )
    if movement_type == "consume":
        expiry_date = await _tenant_local_date(session, tenant.id)
        if payload.occurrence_id is not None:
            occurrence = await session.scalar(
                select(ScheduledOccurrence).where(
                    ScheduledOccurrence.tenant_id == tenant.id,
                    ScheduledOccurrence.id == payload.occurrence_id,
                )
            )
            if occurrence is not None and occurrence.local_occurrence_date is not None:
                expiry_date = occurrence.local_occurrence_date
        grants = (
            await session.scalars(
                select(EntitlementGrant)
                .where(
                    EntitlementGrant.tenant_id == tenant.id,
                    EntitlementGrant.account_id == account.id,
                    (
                        EntitlementGrant.expires_at.is_(None)
                        | (EntitlementGrant.expires_at >= expiry_date)
                    ),
                )
                .order_by(
                    EntitlementGrant.expires_at.asc().nullslast(),
                    EntitlementGrant.created_at.asc(),
                    EntitlementGrant.id.asc(),
                )
                .with_for_update()
            )
        ).all()
        balances: list[tuple[EntitlementGrant, int]] = []
        for grant in grants:
            positive = await session.scalar(
                select(func.coalesce(func.sum(EntitlementMovement.quantity), 0)).where(
                    EntitlementMovement.tenant_id == tenant.id,
                    EntitlementMovement.grant_id == grant.id,
                    EntitlementMovement.movement_type.in_(["grant", "restore", "adjust"]),
                )
            )
            negative = await session.scalar(
                select(func.coalesce(func.sum(EntitlementMovement.quantity), 0)).where(
                    EntitlementMovement.tenant_id == tenant.id,
                    EntitlementMovement.grant_id == grant.id,
                    EntitlementMovement.movement_type.in_(["consume", "expire", "reverse"]),
                )
            )
            balance = int(positive or 0) - int(negative or 0)
            if balance > 0:
                balances.append((grant, balance))
        if sum(balance for _, balance in balances) < payload.quantity:
            raise AppError(
                "INSUFFICIENT_ENTITLEMENT", "The entitlement balance is insufficient.", 409
            )
    operation: EntitlementOperation | None = EntitlementOperation(
        tenant_id=tenant.id,
        account_id=account.id,
        movement_type=movement_type,
        quantity=payload.quantity,
        occurrence_id=payload.occurrence_id,
        idempotency_key=idempotency_key,
        request_hash=request_hash,
        created_by_user_id=user.id,
        created_at=utc_now(),
    )
    try:
        async with session.begin_nested():
            session.add(operation)
            await session.flush()
    except IntegrityError:
        operation = await session.scalar(
            select(EntitlementOperation)
            .where(
                EntitlementOperation.tenant_id == tenant.id,
                EntitlementOperation.idempotency_key == idempotency_key,
            )
            .with_for_update()
        )
        if operation is None or operation.request_hash != request_hash:
            raise AppError(
                "IDEMPOTENCY_CONFLICT", "The idempotency key was already used.", 409
            ) from None
        assert operation is not None
        existing_movement = await session.scalar(
            select(EntitlementMovement)
            .where(
                EntitlementMovement.tenant_id == tenant.id,
                EntitlementMovement.operation_id == operation.id,
            )
            .order_by(EntitlementMovement.created_at.asc(), EntitlementMovement.id.asc())
        )
        if existing_movement is None:
            raise AppError(
                "ENTITLEMENT_OPERATION_INCOMPLETE",
                "The entitlement operation has no allocations.",
                409,
            ) from None
        return existing_movement
    assert operation is not None
    remaining = payload.quantity
    movements: list[EntitlementMovement] = []
    selected = balances if movement_type == "consume" else [(grant, payload.quantity)]
    for grant, balance in selected:
        quantity = min(remaining, balance) if movement_type == "consume" else remaining
        movement = EntitlementMovement(
            tenant_id=tenant.id,
            account_id=account.id,
            grant_id=None if grant is None else grant.id,
            operation_id=operation.id,
            reversal_of_movement_id=None if source_movement is None else source_movement.id,
            occurrence_id=payload.occurrence_id,
            movement_type=movement_type,
            quantity=quantity,
            reason=payload.reason,
            idempotency_key=f"{idempotency_key}:{len(movements)}",
            request_hash=request_hash,
            effective_at=utc_now(),
            created_by_user_id=user.id,
            created_at=utc_now(),
        )
        session.add(movement)
        movements.append(movement)
        remaining -= quantity
        if remaining == 0:
            break
    await session.flush()
    for movement in movements:
        session.add(
            AuditEvent(
                tenant_id=tenant.id,
                actor_user_id=user.id,
                action=f"finance.entitlement_{movement_type}",
                entity_type="entitlement_movement",
                entity_id=movement.id,
                reason=movement.reason,
                request_id=request_id,
                created_at=utc_now(),
            )
        )
    return movements[0]

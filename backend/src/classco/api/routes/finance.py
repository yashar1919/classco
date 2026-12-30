from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from classco.core.dependencies import get_current_identity, get_db_session
from classco.modules.finance.schemas import (
    AllocationCreate,
    AllocationResponse,
    ChargePostResponse,
    CustomerCreditAllocationCreate,
    CustomerCreditResponse,
    EntitlementConsumeCreate,
    EntitlementMovementResponse,
    ExternalRefundSettlementCreate,
    ExternalRefundSettlementResponse,
    PackagePurchaseCreate,
    PackagePurchaseResponse,
    PaymentCreate,
    PaymentResponse,
    RefundCreate,
    RefundResponse,
)
from classco.modules.finance.service import (
    allocate_customer_credit,
    allocate_payment,
    create_payment,
    get_customer_credit,
    move_entitlement,
    post_charge,
    purchase_package,
    refund_payment,
    report_external_refund_settlement,
)
from classco.modules.identity.models import Membership, Tenant, UserAccount
from classco.modules.scheduling.service import require_mutation_csrf

router = APIRouter(tags=["finance"])
Identity = tuple[UserAccount, Tenant, Membership]


@router.get("/customer-credit-accounts/{account_id}", response_model=CustomerCreditResponse)
async def get_customer_credit_route(
    account_id: UUID,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> CustomerCreditResponse:
    account, balance = await get_customer_credit(session, identity, account_id)
    return CustomerCreditResponse(
        id=account.id,
        tenant_id=account.tenant_id,
        student_id=account.student_id,
        balance_rial=balance,
    )


@router.post(
    "/customer-credit-accounts/{account_id}/allocations",
    response_model=AllocationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def allocate_customer_credit_route(
    account_id: UUID,
    payload: CustomerCreditAllocationCreate,
    request: Request,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> AllocationResponse:
    await require_mutation_csrf(request, session)
    allocation = await allocate_customer_credit(
        session, identity, account_id, payload, idempotency_key, request.state.request_id
    )
    await session.commit()
    return AllocationResponse.model_validate(allocation, from_attributes=True)


@router.post("/charges/{charge_id}/post", response_model=ChargePostResponse)
async def post_charge_route(
    charge_id: UUID,
    request: Request,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> ChargePostResponse:
    await require_mutation_csrf(request, session)
    charge, journal = await post_charge(
        session, identity, charge_id, idempotency_key, request.state.request_id
    )
    await session.commit()
    return ChargePostResponse(
        journal_id=journal.id,
        charge_id=charge.id,
        amount_rial=charge.amount_rial,
        status=journal.status,
    )


@router.post("/payments", response_model=PaymentResponse, status_code=status.HTTP_201_CREATED)
async def create_payment_route(
    payload: PaymentCreate,
    request: Request,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> PaymentResponse:
    await require_mutation_csrf(request, session)
    payment = await create_payment(
        session, identity, payload, idempotency_key, request.state.request_id
    )
    await session.commit()
    return PaymentResponse.model_validate(payment, from_attributes=True)


@router.post(
    "/payments/{payment_id}/allocations",
    response_model=AllocationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def allocate_payment_route(
    payment_id: UUID,
    payload: AllocationCreate,
    request: Request,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> AllocationResponse:
    await require_mutation_csrf(request, session)
    allocation = await allocate_payment(
        session, identity, payment_id, payload, idempotency_key, request.state.request_id
    )
    await session.commit()
    return AllocationResponse.model_validate(allocation, from_attributes=True)


@router.post(
    "/payments/{payment_id}/refunds",
    response_model=RefundResponse,
    status_code=status.HTTP_201_CREATED,
)
async def refund_payment_route(
    payment_id: UUID,
    payload: RefundCreate,
    request: Request,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> RefundResponse:
    await require_mutation_csrf(request, session)
    refund = await refund_payment(
        session, identity, payment_id, payload, idempotency_key, request.state.request_id
    )
    await session.commit()
    return RefundResponse.model_validate(refund, from_attributes=True)


@router.post(
    "/refunds/{refund_id}/external-settlement",
    response_model=ExternalRefundSettlementResponse,
    status_code=status.HTTP_201_CREATED,
)
async def report_external_settlement_route(
    refund_id: UUID,
    payload: ExternalRefundSettlementCreate,
    request: Request,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> ExternalRefundSettlementResponse:
    await require_mutation_csrf(request, session)
    settlement = await report_external_refund_settlement(
        session, identity, refund_id, payload, idempotency_key, request.state.request_id
    )
    await session.commit()
    return ExternalRefundSettlementResponse.model_validate(settlement, from_attributes=True)


@router.post(
    "/package-purchases",
    response_model=PackagePurchaseResponse,
    status_code=status.HTTP_201_CREATED,
)
async def purchase_package_route(
    payload: PackagePurchaseCreate,
    request: Request,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> PackagePurchaseResponse:
    await require_mutation_csrf(request, session)
    purchase = await purchase_package(
        session, identity, payload, idempotency_key, request.state.request_id
    )
    await session.commit()
    return PackagePurchaseResponse.model_validate(purchase, from_attributes=True)


@router.post(
    "/entitlement-accounts/{account_id}/consume",
    response_model=EntitlementMovementResponse,
    status_code=status.HTTP_201_CREATED,
)
async def consume_entitlement_route(
    account_id: UUID,
    payload: EntitlementConsumeCreate,
    request: Request,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> EntitlementMovementResponse:
    await require_mutation_csrf(request, session)
    movement = await move_entitlement(
        session, identity, account_id, payload, idempotency_key, "consume", request.state.request_id
    )
    await session.commit()
    return EntitlementMovementResponse.model_validate(movement, from_attributes=True)


@router.post(
    "/entitlement-accounts/{account_id}/restore",
    response_model=EntitlementMovementResponse,
    status_code=status.HTTP_201_CREATED,
)
async def restore_entitlement_route(
    account_id: UUID,
    payload: EntitlementConsumeCreate,
    request: Request,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> EntitlementMovementResponse:
    await require_mutation_csrf(request, session)
    movement = await move_entitlement(
        session, identity, account_id, payload, idempotency_key, "restore", request.state.request_id
    )
    await session.commit()
    return EntitlementMovementResponse.model_validate(movement, from_attributes=True)

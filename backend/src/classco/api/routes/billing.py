from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from classco.core.dependencies import get_current_identity, get_db_session
from classco.core.errors import AppError
from classco.modules.billing.schemas import (
    ChargeApproveRequest,
    ChargeResponse,
    ChargeSuggestionCreate,
    ChargeSuggestionResponse,
)
from classco.modules.billing.service import approve_suggestion, create_suggestion
from classco.modules.identity.models import Membership, Tenant, UserAccount
from classco.modules.scheduling.service import require_mutation_csrf

router = APIRouter(tags=["billing"])
Identity = tuple[UserAccount, Tenant, Membership]


def suggestion_response(suggestion: object) -> ChargeSuggestionResponse:
    return ChargeSuggestionResponse.model_validate(suggestion, from_attributes=True)


@router.post(
    "/charge-suggestions",
    response_model=ChargeSuggestionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_charge_suggestion_route(
    payload: ChargeSuggestionCreate,
    request: Request,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> ChargeSuggestionResponse:
    await require_mutation_csrf(request, session)
    suggestion = await create_suggestion(
        session, identity, payload, idempotency_key, request.state.request_id
    )
    await session.commit()
    return suggestion_response(suggestion)


@router.post("/charge-suggestions/{suggestion_id}/approve", response_model=ChargeResponse)
async def approve_charge_suggestion_route(
    suggestion_id: UUID,
    payload: ChargeApproveRequest,
    request: Request,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> ChargeResponse:
    await require_mutation_csrf(request, session)
    try:
        charge = await approve_suggestion(
            session,
            identity,
            suggestion_id,
            idempotency_key,
            payload.reason,
            request.state.request_id,
        )
    except AppError as exc:
        if exc.code == "CHARGE_SUGGESTION_STALE":
            await session.commit()
        raise
    await session.commit()
    return ChargeResponse.model_validate(charge, from_attributes=True)

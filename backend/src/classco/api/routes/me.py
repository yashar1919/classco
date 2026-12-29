from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from classco.core.dependencies import get_current_identity, get_db_session
from classco.core.errors import AppError
from classco.modules.identity.models import Membership, Tenant, TenantSettings, UserAccount
from classco.modules.identity.schemas import (
    AuthResponse,
    TenantResponse,
    TenantSettingsResponse,
    TenantSettingsUpdate,
    UserResponse,
)
from classco.modules.identity.service import (
    ensure_can_manage_tenant,
    get_session_for_request,
    update_tenant_settings,
    verify_csrf,
)

router = APIRouter(tags=["identity"])


@router.get("/me", response_model=AuthResponse)
async def current_user(
    identity: tuple[UserAccount, Tenant, Membership] = Depends(get_current_identity),
) -> AuthResponse:
    user, tenant, membership = identity
    return AuthResponse(
        user=UserResponse(
            id=user.id, email=user.email, email_verified=user.email_verified_at is not None
        ),
        tenant=TenantResponse(id=tenant.id, name=tenant.name, role=membership.role),
    )


@router.get("/tenants/{tenant_id}/settings", response_model=TenantSettingsResponse)
async def read_tenant_settings(
    tenant_id: UUID,
    identity: tuple[UserAccount, Tenant, Membership] = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> TenantSettings:
    _, tenant, _ = identity
    if tenant_id != tenant.id:
        raise AppError("RESOURCE_NOT_FOUND", "The requested resource was not found.", 404)
    settings = await session.get(TenantSettings, tenant_id)
    if settings is None:
        raise AppError("RESOURCE_NOT_FOUND", "The requested resource was not found.", 404)
    return settings


@router.patch("/tenants/{tenant_id}/settings", response_model=TenantSettingsResponse)
async def change_tenant_settings(
    tenant_id: UUID,
    payload: TenantSettingsUpdate,
    request: Request,
    identity: tuple[UserAccount, Tenant, Membership] = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> TenantSettings:
    _, tenant, membership = identity
    auth_session = await get_session_for_request(request, session)
    verify_csrf(request, request.headers.get("X-CSRF-Token"), auth_session)
    if tenant_id != tenant.id:
        raise AppError("RESOURCE_NOT_FOUND", "The requested resource was not found.", 404)
    ensure_can_manage_tenant(membership)
    settings = await update_tenant_settings(session, tenant_id, payload)
    await session.commit()
    return settings


@router.delete("/tenants/{tenant_id}/settings", status_code=status.HTTP_204_NO_CONTENT)
async def delete_tenant_settings(
    tenant_id: UUID,
    request: Request,
    response: Response,
    identity: tuple[UserAccount, Tenant, Membership] = Depends(get_current_identity),  # noqa: B008
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> Response:
    _, tenant, membership = identity
    auth_session = await get_session_for_request(request, session)
    verify_csrf(request, request.headers.get("X-CSRF-Token"), auth_session)
    if tenant_id != tenant.id:
        raise AppError("RESOURCE_NOT_FOUND", "The requested resource was not found.", 404)
    ensure_can_manage_tenant(membership)
    settings = await session.get(TenantSettings, tenant_id)
    if settings is None:
        raise AppError("RESOURCE_NOT_FOUND", "The requested resource was not found.", 404)
    await session.delete(settings)
    await session.commit()
    response.status_code = status.HTTP_204_NO_CONTENT
    return response

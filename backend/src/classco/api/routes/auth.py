from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from classco.core.config import Settings
from classco.core.dependencies import get_db_session
from classco.modules.identity.models import Membership, Tenant, UserAccount
from classco.modules.identity.schemas import (
    AuthResponse,
    LoginRequest,
    RegisterRequest,
    TenantResponse,
    UserResponse,
)
from classco.modules.identity.service import (
    authenticate,
    get_session_for_request,
    register,
    revoke_session,
    verify_csrf,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def set_auth_cookies(response: Response, token: str, csrf: str, settings: Settings) -> None:
    response.set_cookie(
        key="classco_session",
        value=token,
        max_age=settings.auth_session_ttl_seconds,
        path="/api/v1",
        domain=settings.auth_cookie_domain,
        secure=settings.secure_auth_cookies,
        httponly=True,
        samesite=settings.auth_cookie_samesite,
    )
    response.set_cookie(
        key="classco_csrf",
        value=csrf,
        max_age=settings.auth_session_ttl_seconds,
        path="/api/v1",
        domain=settings.auth_cookie_domain,
        secure=settings.secure_auth_cookies,
        httponly=False,
        samesite=settings.auth_cookie_samesite,
    )


def auth_response(user: UserAccount, tenant: Tenant, membership: Membership) -> AuthResponse:
    return AuthResponse(
        user=UserResponse(
            id=user.id, email=user.email, email_verified=user.email_verified_at is not None
        ),
        tenant=TenantResponse(id=tenant.id, name=tenant.name, role=membership.role),
    )


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def register_account(
    payload: RegisterRequest,
    response: Response,
    request: Request,
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> AuthResponse:
    settings: Settings = request.app.state.settings
    user, tenant, membership, token, csrf = await register(
        session, payload, settings, request.headers.get("user-agent")
    )
    await session.commit()
    set_auth_cookies(response, token, csrf, settings)
    return auth_response(user, tenant, membership)


@router.post("/login", response_model=AuthResponse)
async def login(
    payload: LoginRequest,
    response: Response,
    request: Request,
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> AuthResponse:
    settings: Settings = request.app.state.settings
    user, tenant, membership, token, csrf = await authenticate(
        session, payload, settings, request.headers.get("user-agent")
    )
    await session.commit()
    set_auth_cookies(response, token, csrf, settings)
    return auth_response(user, tenant, membership)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> Response:
    auth_session = await get_session_for_request(request, session)
    verify_csrf(request, request.headers.get("X-CSRF-Token"), auth_session)
    await revoke_session(request, session)
    await session.commit()
    response.delete_cookie(
        "classco_session", path="/api/v1", domain=request.app.state.settings.auth_cookie_domain
    )
    response.delete_cookie(
        "classco_csrf", path="/api/v1", domain=request.app.state.settings.auth_cookie_domain
    )
    response.status_code = status.HTTP_204_NO_CONTENT
    return response

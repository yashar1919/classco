from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from classco.core.config import Settings
from classco.core.errors import AppError
from classco.modules.identity.models import (
    AuthSession,
    Membership,
    TeacherProfile,
    Tenant,
    TenantSettings,
    UserAccount,
)
from classco.modules.identity.schemas import LoginRequest, RegisterRequest, TenantSettingsUpdate
from classco.modules.identity.security import (
    hash_password,
    hash_token,
    new_token,
    normalize_email,
    tokens_equal,
    verify_password,
)


async def register(
    session: AsyncSession,
    request: RegisterRequest,
    settings: Settings,
    user_agent: str | None = None,
) -> tuple[UserAccount, Tenant, Membership, str, str]:
    email = normalize_email(str(request.email))
    user = UserAccount(email=email, password_hash=hash_password(request.password))
    tenant = Tenant(name=request.tenant_name.strip())
    membership = Membership(user=user, tenant=tenant, role="owner")
    TeacherProfile(tenant=tenant, user=user, display_name=request.display_name.strip())
    TenantSettings(tenant=tenant, display_name=request.tenant_name.strip())
    session.add_all([user, tenant, membership])
    try:
        await session.flush()
    except IntegrityError as error:
        await session.rollback()
        raise AppError(
            "ACCOUNT_ALREADY_EXISTS", "An account with that email already exists.", 409
        ) from error
    token, csrf = await create_session(
        session, user, request_metadata=user_agent, settings=settings
    )
    return user, tenant, membership, token, csrf


async def authenticate(
    session: AsyncSession,
    request: LoginRequest,
    settings: Settings,
    user_agent: str | None = None,
) -> tuple[UserAccount, Tenant, Membership, str, str]:
    email = normalize_email(str(request.email))
    user = await session.scalar(select(UserAccount).where(UserAccount.email == email))
    if (
        user is None
        or not verify_password(request.password, user.password_hash)
        or user.status != "active"
    ):
        raise AppError("AUTH_INVALID", "The email or password is incorrect.", 401)
    membership = await session.scalar(
        select(Membership)
        .where(Membership.user_id == user.id, Membership.is_active.is_(True))
        .order_by(Membership.created_at)
    )
    if membership is None:
        raise AppError("AUTH_INVALID", "The email or password is incorrect.", 401)
    tenant = await session.get(Tenant, membership.tenant_id)
    if tenant is None:
        raise AppError("AUTH_INVALID", "The email or password is incorrect.", 401)
    token, csrf = await create_session(
        session, user, request_metadata=user_agent, settings=settings
    )
    return user, tenant, membership, token, csrf


async def create_session(
    session: AsyncSession,
    user: UserAccount,
    request_metadata: str | None,
    settings: Settings,
) -> tuple[str, str]:
    token = new_token()
    csrf = new_token()
    auth_session = AuthSession(
        user_id=user.id,
        token_hash=hash_token(token),
        csrf_token_hash=hash_token(csrf),
        expires_at=datetime.now(UTC) + timedelta(seconds=settings.auth_session_ttl_seconds),
        user_agent=request_metadata,
    )
    session.add(auth_session)
    await session.flush()
    return token, csrf


async def load_identity(
    request: Request, session: AsyncSession
) -> tuple[UserAccount, Tenant, Membership]:
    token = request.cookies.get("classco_session")
    if not token:
        raise AppError("AUTH_REQUIRED", "Authentication is required.", 401)
    auth_session = await session.scalar(
        select(AuthSession).where(
            AuthSession.token_hash == hash_token(token),
            AuthSession.revoked_at.is_(None),
            AuthSession.expires_at > datetime.now(UTC),
        )
    )
    if auth_session is None:
        raise AppError("AUTH_REQUIRED", "Authentication is required.", 401)
    user = await session.get(UserAccount, auth_session.user_id)
    membership = await session.scalar(
        select(Membership)
        .where(Membership.user_id == auth_session.user_id, Membership.is_active.is_(True))
        .order_by(Membership.created_at)
    )
    if user is None or user.status != "active" or membership is None:
        raise AppError("AUTH_REQUIRED", "Authentication is required.", 401)
    tenant = await session.get(Tenant, membership.tenant_id)
    if tenant is None:
        raise AppError("AUTH_REQUIRED", "Authentication is required.", 401)
    auth_session.last_seen_at = datetime.now(UTC)
    return user, tenant, membership


async def revoke_session(request: Request, session: AsyncSession) -> None:
    token = request.cookies.get("classco_session")
    if token:
        auth_session = await session.scalar(
            select(AuthSession).where(AuthSession.token_hash == hash_token(token))
        )
        if auth_session is not None:
            auth_session.revoked_at = datetime.now(UTC)


def verify_csrf(request: Request, csrf_token: str | None, auth_session: AuthSession | None) -> None:
    if auth_session is None or not csrf_token or not request.cookies.get("classco_csrf"):
        raise AppError("CSRF_TOKEN_INVALID", "The CSRF token is invalid.", 403)
    if not tokens_equal(csrf_token, request.cookies["classco_csrf"]) or not tokens_equal(
        hash_token(csrf_token), auth_session.csrf_token_hash
    ):
        raise AppError("CSRF_TOKEN_INVALID", "The CSRF token is invalid.", 403)


def ensure_can_manage_tenant(membership: Membership) -> None:
    if membership.role not in {"owner", "admin"}:
        raise AppError(
            "RESOURCE_FORBIDDEN", "You do not have permission to change this resource.", 403
        )


async def get_session_for_request(request: Request, session: AsyncSession) -> AuthSession | None:
    token = request.cookies.get("classco_session")
    if not token:
        return None
    return await session.scalar(
        select(AuthSession).where(
            AuthSession.token_hash == hash_token(token),
            AuthSession.revoked_at.is_(None),
            AuthSession.expires_at > datetime.now(UTC),
        )
    )


async def update_tenant_settings(
    session: AsyncSession, tenant_id: UUID, update: TenantSettingsUpdate
) -> TenantSettings:
    settings = await session.get(TenantSettings, tenant_id)
    if settings is None:
        raise AppError("RESOURCE_NOT_FOUND", "The requested resource was not found.", 404)
    for field in ("display_name", "timezone", "locale"):
        value = getattr(update, field)
        if value is not None:
            setattr(settings, field, value.strip())
    await session.flush()
    return settings

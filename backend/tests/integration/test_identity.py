from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from classco.modules.identity.models import AuthSession, UserAccount


@pytest.fixture
def identity_client(client: TestClient) -> TestClient:
    return client


def register(client: TestClient, suffix: str) -> dict:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"teacher-{suffix}@example.com",
            "password": "correct horse battery staple",
            "display_name": f"Teacher {suffix}",
            "tenant_name": f"Tenant {suffix}",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_registration_login_me_and_sensitive_data(identity_client: TestClient) -> None:
    result = register(identity_client, str(uuid4()))

    assert result["user"]["email_verified"] is False
    assert "password" not in result
    assert "password_hash" not in result
    assert identity_client.cookies.get("classco_session")
    assert identity_client.cookies.get("classco_csrf")

    session_cookie = identity_client.cookies.get("classco_session")
    csrf_cookie = identity_client.cookies.get("classco_csrf")
    assert session_cookie is not None
    assert csrf_cookie is not None
    identity_client.cookies.clear()

    login = identity_client.post(
        "/api/v1/auth/login",
        json={"email": result["user"]["email"], "password": "correct horse battery staple"},
    )
    assert login.status_code == 200
    assert identity_client.get("/api/v1/me").status_code == 200
    assert session_cookie != identity_client.cookies.get("classco_session")


def test_duplicate_and_invalid_login_are_safe(identity_client: TestClient) -> None:
    result = register(identity_client, str(uuid4()))
    duplicate = identity_client.post(
        "/api/v1/auth/register",
        json={
            "email": result["user"]["email"],
            "password": "another correct password",
            "display_name": "Duplicate",
            "tenant_name": "Duplicate",
        },
    )
    assert duplicate.status_code == 409
    assert "password_hash" not in duplicate.text

    identity_client.cookies.clear()
    invalid = identity_client.post(
        "/api/v1/auth/login",
        json={"email": result["user"]["email"], "password": "wrong password"},
    )
    assert invalid.status_code == 401
    assert invalid.json()["error"]["code"] == "AUTH_INVALID"


def test_logout_requires_csrf_and_revokes_session(identity_client: TestClient) -> None:
    register(identity_client, str(uuid4()))
    csrf = identity_client.cookies.get("classco_csrf")
    assert csrf is not None

    missing_csrf = identity_client.post("/api/v1/auth/logout")
    assert missing_csrf.status_code == 403
    assert missing_csrf.json()["error"]["code"] == "CSRF_TOKEN_INVALID"

    logout = identity_client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})
    assert logout.status_code == 204
    assert identity_client.get("/api/v1/me").status_code == 401


def test_invalid_and_expired_sessions_are_rejected(identity_client: TestClient) -> None:
    register(identity_client, str(uuid4()))
    csrf = identity_client.cookies.get("classco_csrf")
    assert csrf is not None
    identity_client.cookies.clear()
    identity_client.cookies.set("classco_session", "invalid-token", path="/api/v1")
    assert identity_client.get("/api/v1/me").status_code == 401


def test_disabled_accounts_cannot_use_existing_sessions(identity_client: TestClient) -> None:
    register(identity_client, str(uuid4()))
    session_factory: async_sessionmaker[AsyncSession] = identity_client.app.state.session_factory

    async def disable_account() -> None:
        async with session_factory() as session:
            await session.execute(text("UPDATE user_accounts SET status = 'disabled'"))
            await session.commit()

    assert identity_client.portal is not None
    identity_client.portal.call(disable_account)
    assert identity_client.get("/api/v1/me").status_code == 401
    identity_client.cookies.clear()

    register(identity_client, str(uuid4()))
    token = identity_client.cookies.get("classco_session")
    assert token is not None
    session_factory: async_sessionmaker[AsyncSession] = identity_client.app.state.session_factory

    async def expire() -> None:
        async with session_factory() as session:
            await session.execute(
                text("UPDATE auth_sessions SET expires_at = :expires_at"),
                {"expires_at": datetime.now(UTC) - timedelta(minutes=1)},
            )
            await session.commit()

    assert identity_client.portal is not None
    identity_client.portal.call(expire)
    assert identity_client.get("/api/v1/me").status_code == 401


def test_tenant_settings_are_isolated_and_csrf_protected(identity_client: TestClient) -> None:
    first = register(identity_client, str(uuid4()))
    first_tenant = first["tenant"]["id"]
    identity_client.cookies.clear()
    second = register(identity_client, str(uuid4()))
    second_tenant = second["tenant"]["id"]

    forbidden_read = identity_client.get(f"/api/v1/tenants/{first_tenant}/settings")
    assert forbidden_read.status_code == 404
    assert forbidden_read.json()["error"]["code"] == "RESOURCE_NOT_FOUND"

    forbidden_update = identity_client.patch(
        f"/api/v1/tenants/{first_tenant}/settings",
        json={"display_name": "stolen"},
        headers={"X-CSRF-Token": identity_client.cookies.get("classco_csrf")},
    )
    assert forbidden_update.status_code == 404

    forbidden_delete = identity_client.delete(
        f"/api/v1/tenants/{first_tenant}/settings",
        headers={"X-CSRF-Token": identity_client.cookies.get("classco_csrf")},
    )
    assert forbidden_delete.status_code == 404

    own_update = identity_client.patch(
        f"/api/v1/tenants/{second_tenant}/settings",
        json={"display_name": "updated"},
        headers={"X-CSRF-Token": identity_client.cookies.get("classco_csrf")},
    )
    assert own_update.status_code == 200
    assert own_update.json()["display_name"] == "updated"

    session_factory: async_sessionmaker[AsyncSession] = identity_client.app.state.session_factory

    async def inspect_storage() -> None:
        async with session_factory() as session:
            user = await session.scalar(
                select(UserAccount).where(UserAccount.email == second["user"]["email"])
            )
            assert user is not None
            assert user.password_hash != "correct horse battery staple"
            auth_session = await session.scalar(
                select(AuthSession)
                .where(AuthSession.user_id == user.id)
                .order_by(AuthSession.created_at.desc())
            )
            assert auth_session is not None
            assert auth_session.token_hash != identity_client.cookies.get("classco_session")

    assert identity_client.portal is not None
    identity_client.portal.call(inspect_storage)

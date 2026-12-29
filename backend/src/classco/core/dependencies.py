from collections.abc import AsyncIterator

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from classco.core.database import session_scope
from classco.modules.identity.models import Membership, Tenant, UserAccount
from classco.modules.identity.service import load_identity


async def get_db_session(request: Request) -> AsyncIterator[AsyncSession]:
    session_factory = request.app.state.session_factory
    async with session_scope(session_factory) as session:
        yield session


async def get_current_identity(
    request: Request,
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> tuple[UserAccount, Tenant, Membership]:
    return await load_identity(request, session)

"""FastAPI dependencies for tenant permissions."""

import asyncio
from collections.abc import Awaitable, Callable
from functools import partial
from typing import Annotated
from uuid import UUID

from fastapi import Depends
from sqlalchemy.orm import Session

from app.auth.browser_api import browser_api_user
from app.auth.dependencies import get_current_user
from app.db.models import User
from app.db.session import get_async_db_session
from app.tenancy.access import TenantContext, require_tenant
from app.tenancy.permissions import Permission

CurrentUser = Annotated[User, Depends(get_current_user)]
BrowserCurrentUser = Annotated[User, Depends(browser_api_user)]
DatabaseSession = Annotated[Session, Depends(get_async_db_session)]
TenantAuthorization = Callable[[], Awaitable[TenantContext]]

TENANT_ACCESS_RESPONSES = {
    401: {"description": "Authentication required"},
    403: {"description": "Insufficient tenant permissions"},
    404: {"description": "Tenant or resource is inaccessible or does not exist"},
}


def require_permission(
    permission: Permission, *, allow_inactive: bool = False, for_update: bool = False
) -> Callable[[UUID, User, Session], Awaitable[TenantAuthorization]]:
    async def authorize(
        tenant_id: UUID, user: CurrentUser, session: DatabaseSession
    ) -> TenantAuthorization:
        # Run the tenant check after FastAPI validates the full request.
        return partial(
            asyncio.to_thread,
            require_tenant,
            session,
            user.id,
            tenant_id,
            permission=permission,
            allow_inactive=allow_inactive,
            for_update=for_update,
        )

    return authorize


def require_browser_permission(
    permission: Permission, *, allow_inactive: bool = False, for_update: bool = False
) -> Callable[[UUID, User, Session], Awaitable[TenantAuthorization]]:
    """Apply existing tenant permissions with the approved browser session contract."""

    async def authorize(
        tenant_id: UUID, user: BrowserCurrentUser, session: DatabaseSession
    ) -> TenantAuthorization:
        return partial(
            asyncio.to_thread,
            require_tenant,
            session,
            user.id,
            tenant_id,
            permission=permission,
            allow_inactive=allow_inactive,
            for_update=for_update,
        )

    return authorize

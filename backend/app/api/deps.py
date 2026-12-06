from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AuthError
from app.core.security import TokenError, decode_access_token
from app.database.session import get_db
from app.models import User
from app.repositories.user_repository import UserRepository

_bearer = HTTPBearer(auto_error=False)

DB = Annotated[AsyncSession, Depends(get_db)]


async def get_current_user(db: DB, creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]) -> User:
    if creds is None or creds.scheme.lower() != "bearer":
        raise AuthError("Not authenticated")
    try:
        user_id = decode_access_token(creds.credentials)
    except TokenError as exc:
        raise AuthError(str(exc), code="invalid_token") from exc
    user = await UserRepository(db).get(user_id)
    if user is None or not user.is_active:
        raise AuthError("User not found or inactive", code="invalid_token")
    from app.integrations.llm import usage as usage_log

    usage_log.set_user(user.id)
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Request, Response, status
from pydantic import BaseModel, Field

from app.api.deps import DB, CurrentUser
from app.config import get_settings
from app.core.errors import AuthError
from app.core.security import verify_password
from app.middleware.rate_limit import rate_limiter
from app.schemas.auth import LoginRequest, RefreshRequest, RegisterRequest, TokenResponse, UserOut
from app.schemas.common import Message
from app.services.auth_service import AuthService, IssuedTokens

router = APIRouter(prefix="/auth", tags=["auth"])

# Strict limit only where credentials can be guessed. Refresh/logout/me use the general API limit:
# refresh runs on every page load and its tokens are 64 random bytes, so brute force is not a concern.
_strict = [Depends(rate_limiter("auth", "AUTH_RATE_LIMIT_PER_MINUTE", fail_closed_in_prod=True))]
_general = [Depends(rate_limiter("api"))]

REFRESH_COOKIE = "cp_refresh"


def _set_refresh_cookie(response: Response, token: str) -> None:
    s = get_settings()
    response.set_cookie(
        REFRESH_COOKIE,
        token,
        max_age=s.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        httponly=True,
        secure=s.is_production,
        samesite="strict" if s.is_production else "lax",
        path=f"{s.API_V1_PREFIX}/auth",
    )


def _token_response(response: Response, issued: IssuedTokens) -> TokenResponse:
    _set_refresh_cookie(response, issued.refresh_token)
    return TokenResponse(
        access_token=issued.access_token, expires_in=issued.expires_in, refresh_token=issued.refresh_token
    )


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED, dependencies=_strict)
async def register(body: RegisterRequest, db: DB) -> UserOut:
    user = await AuthService(db).register(body.email, body.password, body.full_name)
    return UserOut.model_validate(user)


@router.post("/login", response_model=TokenResponse, dependencies=_strict)
async def login(body: LoginRequest, request: Request, response: Response, db: DB) -> TokenResponse:
    svc = AuthService(db)
    user = await svc.authenticate(body.email, body.password)
    issued = await svc.issue(user, user_agent=request.headers.get("user-agent"))
    return _token_response(response, issued)


@router.post("/refresh", response_model=TokenResponse, dependencies=_general)
async def refresh(
    request: Request,
    response: Response,
    db: DB,
    body: RefreshRequest | None = None,
    cookie_token: Annotated[str | None, Cookie(alias=REFRESH_COOKIE)] = None,
) -> TokenResponse:
    raw = (body.refresh_token if body else None) or cookie_token
    if not raw:
        raise AuthError("Missing refresh token", code="invalid_refresh")
    issued = await AuthService(db).rotate(raw, user_agent=request.headers.get("user-agent"))
    return _token_response(response, issued)


@router.post("/logout", response_model=Message, dependencies=_general)
async def logout(
    response: Response,
    db: DB,
    body: RefreshRequest | None = None,
    cookie_token: Annotated[str | None, Cookie(alias=REFRESH_COOKIE)] = None,
) -> Message:
    await AuthService(db).logout((body.refresh_token if body else None) or cookie_token)
    s = get_settings()
    response.delete_cookie(REFRESH_COOKIE, path=f"{s.API_V1_PREFIX}/auth")
    return Message(message="Logged out")


class DeleteAccountRequest(BaseModel):
    password: str = Field(min_length=1, max_length=200)


@router.delete("/me", response_model=Message, dependencies=_strict)
async def delete_account(body: DeleteAccountRequest, response: Response, db: DB, user: CurrentUser) -> Message:
    """Delete your account and everything in it: resumes and their files, profile, matches, applications,
    interviews, documents, roadmaps, conversations (including the assistant's saved state), memories and
    usage records. Needs your password. This can't be undone."""
    if not verify_password(body.password, user.hashed_password):
        raise AuthError("That password isn't right.", code="invalid_password")
    await AuthService(db).delete_account(user)
    s = get_settings()
    response.delete_cookie(REFRESH_COOKIE, path=f"{s.API_V1_PREFIX}/auth")
    return Message(message="Your account and all its data were deleted.")


@router.get("/me", response_model=UserOut, dependencies=_general)
async def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)

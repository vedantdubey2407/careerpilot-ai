"""Authentication business logic.

Refresh tokens rotate on every use. Presenting an already-rotated (revoked) token is treated
as theft: the whole token family is revoked, forcing re-login on all devices in that family.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.errors import AuthError, ConflictError
from app.core.security import (
    create_access_token,
    hash_password,
    hash_token,
    new_refresh_token,
    password_needs_rehash,
    verify_password,
)
from app.models import RefreshToken, User
from app.repositories.user_repository import RefreshTokenRepository, UserRepository
from app.utils.logging import get_logger

log = get_logger(__name__)

# Constant-time-ish defence against user enumeration via timing.
_DUMMY_HASH = hash_password("dummy-password-for-timing-1")


class IssuedTokens:
    def __init__(self, access_token: str, expires_in: int, refresh_token: str):
        self.access_token = access_token
        self.expires_in = expires_in
        self.refresh_token = refresh_token


class AuthService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.users = UserRepository(db)
        self.tokens = RefreshTokenRepository(db)

    async def register(self, email: str, password: str, full_name: str | None) -> User:
        if await self.users.get_by_email(email):
            raise ConflictError("An account with this email already exists", code="email_taken")
        try:
            user = await self.users.create(email, hash_password(password), full_name)
            await self.db.commit()
        except IntegrityError as exc:
            await self.db.rollback()
            raise ConflictError("An account with this email already exists", code="email_taken") from exc
        return user

    async def delete_account(self, user: User) -> None:
        """Remove stored files and assistant state first (they live outside these tables), then the user row;
        every user-owned table cascades from it."""
        from sqlalchemy import select

        from app.agents.runtime import delete_thread
        from app.integrations.storage import get_storage
        from app.models import CareerDocument, Conversation, Resume

        storage = get_storage()
        keys = [
            *(await self.db.execute(select(Resume.storage_key).where(Resume.user_id == user.id))).scalars(),
            *(
                await self.db.execute(
                    select(CareerDocument.storage_key).where(
                        CareerDocument.user_id == user.id, CareerDocument.storage_key.is_not(None)
                    )
                )
            ).scalars(),
        ]
        for key in keys:
            try:
                await storage.delete(key)
            except Exception as exc:  # noqa: BLE001 - a missing file mustn't block deleting the account
                log.warning("account_delete.file_failed", error=type(exc).__name__)
        threads = (
            await self.db.execute(select(Conversation.thread_id).where(Conversation.user_id == user.id))
        ).scalars()
        for t in threads:
            try:
                await delete_thread(t)
            except Exception as exc:  # noqa: BLE001
                log.warning("account_delete.thread_failed", error=type(exc).__name__)
        await self.db.delete(user)
        await self.db.commit()
        log.info("account_deleted")

    async def authenticate(self, email: str, password: str) -> User:
        user = await self.users.get_by_email(email)
        if user is None:
            verify_password(password, _DUMMY_HASH)
            raise AuthError("Invalid email or password", code="invalid_credentials")
        if not verify_password(password, user.hashed_password) or not user.is_active:
            raise AuthError("Invalid email or password", code="invalid_credentials")
        if password_needs_rehash(user.hashed_password):
            user.hashed_password = hash_password(password)
        return user

    async def issue(
        self, user: User, family_id: uuid.UUID | None = None, user_agent: str | None = None
    ) -> IssuedTokens:
        s = get_settings()
        raw = new_refresh_token()
        await self.tokens.add(
            RefreshToken(
                user_id=user.id,
                token_hash=hash_token(raw),
                family_id=family_id or uuid.uuid4(),
                expires_at=datetime.now(UTC) + timedelta(days=s.REFRESH_TOKEN_EXPIRE_DAYS),
                user_agent=(user_agent or "")[:300] or None,
            )
        )
        access, expires_in = create_access_token(user.id)
        await self.db.commit()
        return IssuedTokens(access, expires_in, raw)

    async def rotate(self, raw_refresh: str, user_agent: str | None = None) -> IssuedTokens:
        now = datetime.now(UTC)
        record = await self.tokens.get_by_hash(hash_token(raw_refresh))
        if record is None:
            raise AuthError("Invalid refresh token", code="invalid_refresh")
        if record.revoked_at is not None:
            # Reuse of a rotated token => likely theft. Kill the family.
            await self.tokens.revoke_family(record.family_id, now)
            await self.db.commit()
            raise AuthError("Refresh token reuse detected; please sign in again", code="refresh_reuse")
        if record.expires_at <= now:
            raise AuthError("Refresh token expired", code="refresh_expired")
        user = await self.users.get(record.user_id)
        if user is None or not user.is_active:
            raise AuthError("Account unavailable", code="invalid_refresh")
        record.revoked_at = now
        return await self.issue(user, family_id=record.family_id, user_agent=user_agent)

    async def logout(self, raw_refresh: str | None) -> None:
        if not raw_refresh:
            return
        record = await self.tokens.get_by_hash(hash_token(raw_refresh))
        if record is not None:
            await self.tokens.revoke_family(record.family_id, datetime.now(UTC))
            await self.db.commit()

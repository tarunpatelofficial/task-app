from fastapi import HTTPException, status

from app.core import rate_limit
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    verify_password_async,
)
from app.models import User
from app.repositories.user import UserRepository
from app.schemas.auth import Token


def too_many_attempts(retry_after: int) -> HTTPException:
    return HTTPException(
        status.HTTP_429_TOO_MANY_REQUESTS,
        f"Too many failed attempts. Try again in {max(1, -(-retry_after // 60))} minute(s).",
        headers={"Retry-After": str(retry_after)},
    )


class AuthService:
    def __init__(self, repo: UserRepository):
        self.repo = repo

    @staticmethod
    def _tokens(user: User) -> Token:
        return Token(
            access_token=create_access_token(user.id, user.token_version),
            refresh_token=create_refresh_token(user.id, user.token_version),
        )

    async def login(self, username: str, password: str, client_ip: str = "unknown") -> Token:
        key = f"{client_ip}|{username.lower()}"
        # checked first: a blocked client costs no database query and no password hashing
        retry_after = rate_limit.login_limiter.retry_after(key)
        if retry_after:
            raise too_many_attempts(retry_after)
        user = await self.repo.get_by_username(username)
        # unknown usernames are counted too, so the limiter does not reveal which accounts exist
        if not user or not user.is_active or not await verify_password_async(password, user.hashed_password):
            rate_limit.login_limiter.record_failure(key)
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED,
                "Incorrect username or password",
                headers={"WWW-Authenticate": "Bearer"},
            )
        rate_limit.login_limiter.reset(key)
        return self._tokens(user)

    async def refresh(self, refresh_token: str) -> Token:
        claims = decode_token(refresh_token, "refresh")
        user = await self.repo.get(claims.user_id) if claims else None
        if not user or not user.is_active or user.token_version != claims.token_version:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid refresh token")
        return self._tokens(user)

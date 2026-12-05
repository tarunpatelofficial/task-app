from fastapi import HTTPException, status

from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    verify_password,
)
from app.repositories.user import UserRepository
from app.schemas.auth import Token


class AuthService:
    def __init__(self, repo: UserRepository):
        self.repo = repo

    @staticmethod
    def _tokens(user_id: int) -> Token:
        return Token(
            access_token=create_access_token(user_id),
            refresh_token=create_refresh_token(user_id),
        )

    async def login(self, username: str, password: str) -> Token:
        user = await self.repo.get_by_username(username)
        if not user or not user.is_active or not verify_password(password, user.hashed_password):
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED,
                "Incorrect username or password",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return self._tokens(user.id)

    async def refresh(self, refresh_token: str) -> Token:
        user_id = decode_token(refresh_token, "refresh")
        user = await self.repo.get(user_id) if user_id else None
        if not user or not user.is_active:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid refresh token")
        return self._tokens(user.id)

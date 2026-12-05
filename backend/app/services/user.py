from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError

from app.core import rate_limit
from app.core.security import hash_password_async, verify_password_async
from app.models import User
from app.realtime.manager import ConnectionManager
from app.repositories.user import UserRepository
from app.schemas.user import UserCreate, UserUpdate
from app.services.auth import too_many_attempts


TAKEN = "Username or email already taken"


class UserService:
    def __init__(self, repo: UserRepository, events: ConnectionManager):
        self.repo = repo
        self.events = events

    async def _ensure_unique(self, email: str | None, username: str | None, exclude_id: int | None = None):
        if email:
            existing = await self.repo.get_by_email(email.lower())
            if existing and existing.id != exclude_id:
                raise HTTPException(status.HTTP_409_CONFLICT, "Email already registered")
        if username:
            existing = await self.repo.get_by_username(username)
            if existing and existing.id != exclude_id:
                raise HTTPException(status.HTTP_409_CONFLICT, "Username already taken")

    async def create(self, data: UserCreate) -> User:
        await self._ensure_unique(data.email, data.username)
        user = User(
            email=data.email.lower(),
            username=data.username,
            hashed_password=await hash_password_async(data.password),
        )
        try:
            return await self.repo.add(user)
        except IntegrityError:  # two requests raced past the check above; the DB constraint caught it
            await self.repo.db.rollback()
            raise HTTPException(status.HTTP_409_CONFLICT, TAKEN)

    async def get_or_404(self, user_id: int) -> User:
        user = await self.repo.get(user_id)
        if not user:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
        return user

    async def _check_current_password(self, user: User, current_password: str | None) -> None:
        """Changing the password needs the old one, so a stolen token alone cannot lock the owner out.
        Wrong guesses are throttled per account, otherwise this endpoint would let a thief test passwords."""
        key = f"user:{user.id}"
        retry_after = rate_limit.password_change_limiter.retry_after(key)
        if retry_after:
            raise too_many_attempts(retry_after)
        if not current_password or not await verify_password_async(current_password, user.hashed_password):
            rate_limit.password_change_limiter.record_failure(key)
            # 400, not 401: the frontend answers a 401 by refreshing its token and retrying
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Current password is incorrect")
        rate_limit.password_change_limiter.reset(key)

    async def update(self, user: User, data: UserUpdate) -> User:
        if data.password:
            await self._check_current_password(user, data.current_password)
        await self._ensure_unique(data.email, data.username, exclude_id=user.id)
        if data.email:
            user.email = data.email.lower()
        if data.username:
            user.username = data.username
        if data.password:
            user.hashed_password = await hash_password_async(data.password)
            # atomic in SQL (UPDATE ... SET token_version = token_version + 1): every older token stops working
            user.token_version = User.token_version + 1
        try:
            saved = await self.repo.save(user)
        except IntegrityError:
            await self.repo.db.rollback()
            raise HTTPException(status.HTTP_409_CONFLICT, TAKEN)
        if data.password:
            # the old tokens are dead, so end the sockets they opened; the client reconnects with its new tokens
            await self.events.disconnect_user(saved.id)
        return saved

    async def delete(self, user: User) -> None:
        user_id = user.id
        await self.repo.delete(user)
        await self.events.disconnect_user(user_id)

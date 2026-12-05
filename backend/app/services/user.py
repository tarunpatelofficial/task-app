from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError

from app.core.security import hash_password
from app.models import User
from app.repositories.user import UserRepository
from app.schemas.user import UserCreate, UserUpdate


TAKEN = "Username or email already taken"


class UserService:
    def __init__(self, repo: UserRepository):
        self.repo = repo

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
            hashed_password=hash_password(data.password),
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

    async def update(self, user: User, data: UserUpdate) -> User:
        await self._ensure_unique(data.email, data.username, exclude_id=user.id)
        if data.email:
            user.email = data.email.lower()
        if data.username:
            user.username = data.username
        if data.password:
            user.hashed_password = hash_password(data.password)
        try:
            return await self.repo.save(user)
        except IntegrityError:
            await self.repo.db.rollback()
            raise HTTPException(status.HTTP_409_CONFLICT, TAKEN)

    async def delete(self, user: User) -> None:
        await self.repo.delete(user)

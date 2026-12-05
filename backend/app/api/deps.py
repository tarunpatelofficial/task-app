from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decode_token
from app.db.session import get_db
from app.models import User
from app.realtime.manager import ConnectionManager, get_manager
from app.repositories.task import TaskRepository
from app.repositories.user import UserRepository
from app.services.auth import AuthService
from app.services.task import TaskService
from app.services.user import UserService

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")

DbSession = Annotated[AsyncSession, Depends(get_db)]


def get_user_service(
    db: DbSession, events: Annotated[ConnectionManager, Depends(get_manager)]
) -> UserService:
    return UserService(UserRepository(db), events)


def get_auth_service(db: DbSession) -> AuthService:
    return AuthService(UserRepository(db))


def get_task_service(
    db: DbSession, events: Annotated[ConnectionManager, Depends(get_manager)]
) -> TaskService:
    return TaskService(TaskRepository(db), UserRepository(db), events)


async def get_current_user(
    token: Annotated[str, Depends(oauth2_scheme)], db: DbSession
) -> User:
    claims = decode_token(token, "access")
    user = await UserRepository(db).get(claims.user_id) if claims else None
    if not user or not user.is_active or user.token_version != claims.token_version:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
UserSvc = Annotated[UserService, Depends(get_user_service)]
AuthSvc = Annotated[AuthService, Depends(get_auth_service)]
TaskSvc = Annotated[TaskService, Depends(get_task_service)]

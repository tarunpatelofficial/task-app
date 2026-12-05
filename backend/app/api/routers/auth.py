from typing import Annotated

from fastapi import APIRouter, Depends, status
from fastapi.security import OAuth2PasswordRequestForm

from app.api.deps import AuthSvc, UserSvc
from app.schemas.auth import RefreshRequest, Token
from app.schemas.user import UserCreate, UserRead

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserRead, status_code=status.HTTP_201_CREATED)
async def register(data: UserCreate, svc: UserSvc):
    return await svc.create(data)


@router.post("/login", response_model=Token)
async def login(form: Annotated[OAuth2PasswordRequestForm, Depends()], svc: AuthSvc):
    return await svc.login(form.username, form.password)


@router.post("/refresh", response_model=Token)
async def refresh(body: RefreshRequest, svc: AuthSvc):
    return await svc.refresh(body.refresh_token)

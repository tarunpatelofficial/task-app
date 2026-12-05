from fastapi import APIRouter, HTTPException, Query, Response, status

from app.api.deps import CurrentUser, DbSession, UserSvc
from app.repositories.user import UserRepository
from app.schemas.user import UserPublic, UserRead, UserUpdate

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=list[UserPublic])
async def list_users(
    _: CurrentUser,
    db: DbSession,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
):
    return await UserRepository(db).list(skip, limit)


@router.get("/me", response_model=UserRead)
async def read_me(current: CurrentUser):
    return current


@router.get("/{user_id}", response_model=UserPublic)
async def read_user(user_id: int, _: CurrentUser, svc: UserSvc):
    return await svc.get_or_404(user_id)


@router.patch("/{user_id}", response_model=UserRead)
async def update_user(user_id: int, data: UserUpdate, current: CurrentUser, svc: UserSvc):
    if user_id != current.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You can only edit your own account")
    return await svc.update(current, data)


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(user_id: int, current: CurrentUser, svc: UserSvc):
    if user_id != current.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You can only delete your own account")
    await svc.delete(current)
    return Response(status_code=status.HTTP_204_NO_CONTENT)

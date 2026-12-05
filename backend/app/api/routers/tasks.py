from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status

from app.api.deps import CurrentUser, TaskSvc
from app.models import TaskStatus
from app.repositories.task import TaskFilters
from app.schemas.task import (
    AssigneeUpdate,
    SortField,
    SortOrder,
    TaskCreate,
    TaskPage,
    TaskRead,
    TaskUpdate,
)

router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.get("", response_model=TaskPage)
async def list_tasks(
    _: CurrentUser,
    svc: TaskSvc,
    assignee_id: int | None = None,
    creator_id: int | None = None,
    unassigned: bool = False,
    status_: Annotated[TaskStatus | None, Query(alias="status")] = None,
    due_before: datetime | None = None,
    due_after: datetime | None = None,
    overdue: bool = False,
    q: Annotated[str | None, Query(max_length=100)] = None,
    sort_by: SortField = "created_at",
    order: SortOrder = "desc",
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
):
    filters = TaskFilters(
        assignee_id=assignee_id,
        creator_id=creator_id,
        unassigned=unassigned,
        status=status_,
        due_before=due_before,
        due_after=due_after,
        overdue=overdue,
        q=q,
    )
    items, total = await svc.list(filters, sort_by, order, skip, limit)
    return TaskPage(items=items, total=total, skip=skip, limit=limit)


@router.post("", response_model=TaskRead, status_code=status.HTTP_201_CREATED)
async def create_task(data: TaskCreate, user: CurrentUser, svc: TaskSvc):
    return await svc.create(data, user)


@router.get("/{task_id}", response_model=TaskRead)
async def read_task(task_id: int, _: CurrentUser, svc: TaskSvc):
    return await svc.get_or_404(task_id)


@router.patch("/{task_id}", response_model=TaskRead)
async def update_task(task_id: int, data: TaskUpdate, user: CurrentUser, svc: TaskSvc):
    return await svc.update(task_id, data, user)


@router.put("/{task_id}/assignee", response_model=TaskRead)
async def assign_task(task_id: int, data: AssigneeUpdate, user: CurrentUser, svc: TaskSvc):
    return await svc.assign(task_id, data.assignee_id, user)


@router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_task(task_id: int, user: CurrentUser, svc: TaskSvc):
    await svc.delete(task_id, user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)

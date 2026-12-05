from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.models import TaskStatus


# Surrounding whitespace is stripped first, so "   " is rejected as empty and " hi " is stored as "hi".
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class UserBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str


class TaskCreate(BaseModel):
    title: Title
    description: str | None = Field(default=None, max_length=5000)
    status: TaskStatus = TaskStatus.TODO
    due_date: datetime | None = None
    assignee_id: int | None = None


class TaskUpdate(BaseModel):
    """PATCH semantics: only fields present in the request are changed.
    description, due_date and assignee_id may be set to null to clear them.

    `version` is optional. When sent (the edit form does), the update is rejected with 409 if the task
    has changed since the client loaded it, so two editors cannot silently overwrite each other."""

    version: int | None = None
    title: Title | None = None
    description: str | None = Field(default=None, max_length=5000)
    status: TaskStatus | None = None
    due_date: datetime | None = None
    assignee_id: int | None = None


class AssigneeUpdate(BaseModel):
    assignee_id: int | None = None


class TaskRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    version: int
    title: str
    description: str | None
    status: TaskStatus
    due_date: datetime | None
    created_at: datetime
    updated_at: datetime
    creator: UserBrief | None
    assignee: UserBrief | None


class TaskPage(BaseModel):
    items: list[TaskRead]
    total: int
    skip: int
    limit: int


SortField = Literal["created_at", "updated_at", "due_date", "title", "status"]
SortOrder = Literal["asc", "desc"]

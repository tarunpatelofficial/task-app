from datetime import datetime, timezone

from fastapi import HTTPException, status

from app.models import Task, TaskStatus, User
from app.repositories.task import StaleTaskError, TaskFilters, TaskRepository
from app.repositories.user import UserRepository
from app.realtime.manager import ConnectionManager
from app.schemas.task import TaskCreate, TaskRead, TaskUpdate


# Order used for the "assignees can only move a task forward" rule.
STATUS_ORDER = {TaskStatus.TODO: 0, TaskStatus.IN_PROGRESS: 1, TaskStatus.DONE: 2}


def role_of(task: Task, user: User) -> str:
    """The user's role on this task: creator, assignee, claimer or none.

    - creator:  made the task (keeps full rights even if also the assignee)
    - assignee: the task is assigned to them
    - claimer:  the task has no creator (account deleted) and no assignee; may claim it
    - none:     everyone else (read-only)
    """
    if user.id == task.creator_id:
        return "creator"
    if user.id == task.assignee_id:
        return "assignee"
    if task.creator_id is None and task.assignee_id is None:
        return "claimer"
    return "none"


STALE_MESSAGE = "This task was changed by someone else. Reload to see the latest version."


def _as_utc(value: datetime | None) -> datetime | None:
    # SQLite (tests) returns naive datetimes, PostgreSQL returns aware ones
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


class TaskService:
    def __init__(self, tasks: TaskRepository, users: UserRepository, events: ConnectionManager):
        self.tasks = tasks
        self.users = users
        self.events = events

    async def _publish(self, event_type: str, actor: User, task: Task) -> None:
        payload = TaskRead.model_validate(task).model_dump(mode="json")
        await self.events.broadcast({"type": event_type, "actor_id": actor.id, "task": payload})

    async def _validate_assignee(self, assignee_id: int | None) -> None:
        if assignee_id is None:
            return
        user = await self.users.get(assignee_id)
        if not user or not user.is_active:
            raise HTTPException(422, "Assignee does not exist")

    async def get_or_404(self, task_id: int) -> Task:
        task = await self.tasks.get(task_id)
        if not task:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Task not found")
        return task

    async def list(self, filters: TaskFilters, sort_by: str, order: str, skip: int, limit: int):
        return await self.tasks.list(filters, sort_by, order, skip, limit)

    async def create(self, data: TaskCreate, user: User) -> Task:
        await self._validate_assignee(data.assignee_id)
        task = Task(**data.model_dump(), creator_id=user.id)
        task = await self.tasks.add(task)
        await self._publish("task.created", user, task)
        return task

    async def update(self, task_id: int, data: TaskUpdate, user: User) -> Task:
        task = await self.get_or_404(task_id)
        role = role_of(task, user)

        changes = data.model_dump(exclude_unset=True)
        expected_version = changes.pop("version", None)  # a concurrency token, not a field to change
        # title and status can't be cleared
        for required in ("title", "status"):
            if required in changes and changes[required] is None:
                raise HTTPException(422, f"{required} cannot be null")

        # Only fields that actually differ are checked, so a client may resend a whole form.
        changes = {
            field: value
            for field, value in changes.items()
            if (_as_utc(value) if field == "due_date" else value)
            != (_as_utc(getattr(task, field)) if field == "due_date" else getattr(task, field))
        }

        if role == "none":
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the creator or assignee can edit this task")

        if role == "claimer":
            # an ownerless task can only be claimed (assigned to yourself), nothing else
            if set(changes) - {"assignee_id"} or ("assignee_id" in changes and changes["assignee_id"] != user.id):
                raise HTTPException(
                    status.HTTP_403_FORBIDDEN, "This task has no owner. You can only assign it to yourself"
                )

        if role == "assignee":
            if set(changes) - {"status"}:
                raise HTTPException(status.HTTP_403_FORBIDDEN, "Assignees can only change a task's status")
            if "status" in changes and STATUS_ORDER[changes["status"]] < STATUS_ORDER[task.status]:
                raise HTTPException(
                    status.HTTP_403_FORBIDDEN, "Only the creator can move a task back to an earlier status"
                )

        if not changes:
            return task  # nothing changed: no write, no event

        # Checked after the permission rules (an outsider gets 403, not 409) and only when there is
        # something to write (a stale form that changes nothing is harmless).
        if expected_version is not None and expected_version != task.version:
            raise HTTPException(status.HTTP_409_CONFLICT, STALE_MESSAGE)

        if "assignee_id" in changes:
            await self._validate_assignee(changes["assignee_id"])
        for field, value in changes.items():
            setattr(task, field, value)
        try:
            task = await self.tasks.save(task)
        except StaleTaskError:  # someone else wrote between our read and our commit
            raise HTTPException(status.HTTP_409_CONFLICT, STALE_MESSAGE) from None
        await self._publish("task.updated", user, task)
        return task

    async def assign(self, task_id: int, assignee_id: int | None, user: User) -> Task:
        return await self.update(task_id, TaskUpdate(assignee_id=assignee_id), user)

    async def delete(self, task_id: int, user: User) -> Task:
        task = await self.get_or_404(task_id)
        # creator may delete; if the creator account is gone, the assignee may
        allowed = user.id == task.creator_id or (task.creator_id is None and user.id == task.assignee_id)
        if not allowed:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the creator can delete this task")
        task_id = task.id
        try:
            await self.tasks.delete(task)
        except StaleTaskError:
            raise HTTPException(status.HTTP_409_CONFLICT, STALE_MESSAGE) from None
        await self.events.broadcast({"type": "task.deleted", "actor_id": user.id, "task_id": task_id})
        return task

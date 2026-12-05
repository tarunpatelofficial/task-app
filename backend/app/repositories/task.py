from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.orm.exc import StaleDataError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Task, TaskStatus


class StaleTaskError(Exception):
    """The task row was changed (or deleted) by someone else between our read and our write."""


def escape_like(term: str) -> str:
    """Make `%`, `_` and `\\` match literally inside a LIKE pattern (used with escape="\\")."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@dataclass
class TaskFilters:
    assignee_id: int | None = None
    creator_id: int | None = None
    unassigned: bool = False
    status: TaskStatus | None = None
    due_before: datetime | None = None
    due_after: datetime | None = None
    overdue: bool = False
    q: str | None = None

    def conditions(self) -> list:
        c = []
        if self.assignee_id is not None:
            c.append(Task.assignee_id == self.assignee_id)
        if self.unassigned:
            c.append(Task.assignee_id.is_(None))
        if self.creator_id is not None:
            c.append(Task.creator_id == self.creator_id)
        if self.status is not None:
            c.append(Task.status == self.status)
        if self.due_before is not None:
            c.append(Task.due_date <= self.due_before)
        if self.due_after is not None:
            c.append(Task.due_date >= self.due_after)
        if self.overdue:
            c.append(Task.due_date < datetime.now(timezone.utc))
            c.append(Task.status != TaskStatus.DONE)
        if self.q:
            like = f"%{escape_like(self.q)}%"
            c.append(or_(Task.title.ilike(like, escape="\\"), Task.description.ilike(like, escape="\\")))
        return c


class TaskRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get(self, task_id: int) -> Task | None:
        # populate_existing guarantees relationships reflect the latest DB state
        stmt = select(Task).where(Task.id == task_id).execution_options(populate_existing=True)
        return await self.db.scalar(stmt)

    async def list(
        self, filters: TaskFilters, sort_by: str, order: str, skip: int, limit: int
    ) -> tuple[list[Task], int]:
        conds = filters.conditions()
        total = await self.db.scalar(select(func.count()).select_from(Task).where(*conds)) or 0

        column = getattr(Task, sort_by)
        primary = column.asc().nulls_last() if order == "asc" else column.desc().nulls_last()
        stmt = select(Task).where(*conds).order_by(primary, Task.id.desc()).offset(skip).limit(limit)
        items = list(await self.db.scalars(stmt))
        return items, total

    async def add(self, task: Task) -> Task:
        self.db.add(task)
        await self.db.commit()
        return await self.get(task.id)  # type: ignore[return-value]

    async def _commit(self) -> None:
        # Tasks carry a version number (see models/task.py): SQLAlchemy writes
        # `UPDATE/DELETE ... WHERE id = ? AND version = ?` and raises StaleDataError if no row matched.
        try:
            await self.db.commit()
        except StaleDataError:
            await self.db.rollback()
            raise StaleTaskError from None

    async def save(self, task: Task) -> Task:
        await self._commit()
        return await self.get(task.id)  # type: ignore[return-value]

    async def delete(self, task: Task) -> None:
        await self.db.delete(task)
        await self._commit()

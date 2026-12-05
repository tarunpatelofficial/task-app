"""The database-level guard behind optimistic locking: two sessions, same row, second writer loses."""
import pytest
from sqlalchemy.orm.exc import StaleDataError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.db.base import Base
from app.models import Task


@pytest.fixture
async def sessions(tmp_path):
    # file-based SQLite + NullPool so two sessions really get two separate connections
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'v.db'}", poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)
    async with Session() as s:
        s.add(Task(title="t"))
        await s.commit()
    yield Session
    await engine.dispose()


async def test_second_concurrent_update_fails_instead_of_overwriting(sessions):
    async with sessions() as s1, sessions() as s2:
        t1, t2 = await s1.get(Task, 1), await s2.get(Task, 1)
        assert t1.version == t2.version == 1

        t1.title = "first"
        await s1.commit()

        t2.title = "second"
        with pytest.raises(StaleDataError):
            await s2.commit()

    async with sessions() as s:
        task = await s.get(Task, 1)
        assert (task.title, task.version) == ("first", 2)  # the loser did not overwrite the winner


async def test_delete_after_someone_else_changed_the_task_fails(sessions):
    async with sessions() as s1, sessions() as s2:
        t1, t2 = await s1.get(Task, 1), await s2.get(Task, 1)
        t1.title = "changed"
        await s1.commit()

        await s2.delete(t2)
        with pytest.raises(StaleDataError):
            await s2.commit()

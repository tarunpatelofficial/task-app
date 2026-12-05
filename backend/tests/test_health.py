import asyncio

from app import main as main_module
from app.db.session import get_db
from app.main import app


async def test_liveness_is_always_ok(client):
    r = await client.get("/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


async def test_readiness_ok_when_database_answers(client):
    r = await client.get("/health/ready")
    assert r.status_code == 200 and r.json() == {"status": "ok", "database": "up"}


async def test_readiness_is_503_when_database_is_down(client):
    class BrokenSession:
        async def execute(self, *args, **kwargs):
            raise ConnectionRefusedError("secret-host:5432 refused")

    async def broken():
        yield BrokenSession()

    app.dependency_overrides[get_db] = broken
    r = await client.get("/health/ready")
    assert r.status_code == 503
    assert r.json() == {"status": "unavailable", "database": "down"}
    assert "secret-host" not in r.text  # internal details are logged, not leaked
    assert (await client.get("/health")).status_code == 200  # liveness is unaffected


async def test_readiness_is_503_when_database_is_too_slow(client, monkeypatch):
    class SlowSession:
        async def execute(self, *args, **kwargs):
            await asyncio.sleep(5)

    async def slow():
        yield SlowSession()

    app.dependency_overrides[get_db] = slow
    monkeypatch.setattr(main_module, "READY_TIMEOUT_SECONDS", 0.05)
    r = await client.get("/health/ready")
    assert r.status_code == 503

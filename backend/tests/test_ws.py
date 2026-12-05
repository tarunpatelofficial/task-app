import asyncio

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session  # noqa: F401
from sqlalchemy.pool import NullPool
from starlette.websockets import WebSocketDisconnect

from app.api.routers import ws as ws_router
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.realtime.manager import ConnectionManager, manager

API = "/api/v1"


@pytest.fixture
def sync_client(tmp_path, monkeypatch):
    """Sync TestClient (shared event loop) on a file-based SQLite DB, so sockets and HTTP share state."""
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path/'ws.db'}", poolclass=NullPool)

    async def create():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(create())
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async def override_get_db():
        async with Session() as s:
            yield s

    app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr(ws_router, "SessionLocal", Session)
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
    assert manager.count == 0


def make_user(c, name):
    c.post(f"{API}/auth/register", json={"email": f"{name}@example.com", "username": name, "password": "Supersecret1!"})
    tokens = c.post(f"{API}/auth/login", data={"username": name, "password": "Supersecret1!"}).json()
    return tokens, {"Authorization": f"Bearer {tokens['access_token']}"}


def test_rejects_bad_token(sync_client):
    with sync_client.websocket_connect(f"{API}/ws") as ws:
        ws.send_json({"type": "auth", "token": "garbage"})
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_json()
        assert exc.value.code == 4401


def test_rejects_refresh_token_and_wrong_first_message(sync_client):
    tokens, _ = make_user(sync_client, "alice")
    with sync_client.websocket_connect(f"{API}/ws") as ws:
        ws.send_json({"type": "auth", "token": tokens["refresh_token"]})
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_json()
        assert exc.value.code == 4401
    with sync_client.websocket_connect(f"{API}/ws") as ws:
        ws.send_json({"type": "hello"})
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()


def test_ping_pong(sync_client):
    tokens, _ = make_user(sync_client, "alice")
    with sync_client.websocket_connect(f"{API}/ws") as ws:
        ws.send_json({"type": "auth", "token": tokens["access_token"]})
        assert ws.receive_json()["type"] == "auth.ok"
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}


def test_task_events_broadcast_to_other_clients(sync_client):
    a_tokens, a_h = make_user(sync_client, "alice")
    b_tokens, b_h = make_user(sync_client, "bob")
    bob_id = sync_client.get(f"{API}/users/me", headers=b_h).json()["id"]

    with sync_client.websocket_connect(f"{API}/ws") as ws:  # bob listens
        ws.send_json({"type": "auth", "token": b_tokens["access_token"]})
        assert ws.receive_json()["type"] == "auth.ok"

        # unauthenticated/failed requests must not emit events; then a real create does
        sync_client.post(f"{API}/tasks", json={"title": ""}, headers=a_h)
        r = sync_client.post(f"{API}/tasks", json={"title": "Ship it"}, headers=a_h)
        tid = r.json()["id"]
        ev = ws.receive_json()
        assert ev["type"] == "task.created" and ev["task"]["title"] == "Ship it"
        assert ev["actor_id"] != bob_id

        sync_client.put(f"{API}/tasks/{tid}/assignee", json={"assignee_id": bob_id}, headers=a_h)
        ev = ws.receive_json()
        assert ev["type"] == "task.updated" and ev["task"]["assignee"]["username"] == "bob"

        sync_client.patch(f"{API}/tasks/{tid}", json={"status": "done"}, headers=b_h)
        assert ws.receive_json()["task"]["status"] == "done"

        sync_client.delete(f"{API}/tasks/{tid}", headers=a_h)
        assert ws.receive_json() == {"type": "task.deleted", "actor_id": ev["actor_id"], "task_id": tid}


async def test_manager_drops_dead_connections_and_never_raises():
    class Good:
        def __init__(self): self.sent = []
        async def send_text(self, d): self.sent.append(d)

    class Dead:
        async def send_text(self, d): raise RuntimeError("closed")

    m = ConnectionManager()
    good, dead = Good(), Dead()
    m.add(good, 1)
    m.add(dead, 2)
    await m.broadcast({"type": "x"})
    assert good.sent == ['{"type": "x"}'] and m.count == 1

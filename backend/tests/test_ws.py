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


# ---------------------------------------------------------------- Package B: sockets die with the session
def user_id(c, headers):
    return c.get(f"{API}/users/me", headers=headers).json()["id"]


def assert_closed_by_server(sock):
    """The server closed this socket with 4401. The ping makes a regression fail fast: a socket that is still
    open answers with a pong, where waiting for a close that never comes would hang the test forever."""
    sock.send_json({"type": "ping"})
    with pytest.raises(WebSocketDisconnect) as exc:
        sock.receive_json()
    assert exc.value.code == 4401  # the client treats this as "re-authenticate" and reconnects


def open_socket(c, token):
    ws = c.websocket_connect(f"{API}/ws")
    sock = ws.__enter__()
    sock.send_json({"type": "auth", "token": token})
    return ws, sock


def test_password_change_closes_that_users_socket_but_not_others(sync_client):
    a_tokens, a_h = make_user(sync_client, "alice")
    b_tokens, _ = make_user(sync_client, "bob")
    a_ws, a_sock = open_socket(sync_client, a_tokens["access_token"])
    b_ws, b_sock = open_socket(sync_client, b_tokens["access_token"])
    try:
        assert a_sock.receive_json()["type"] == "auth.ok" and b_sock.receive_json()["type"] == "auth.ok"

        r = sync_client.patch(
            f"{API}/users/{user_id(sync_client, a_h)}",
            json={"password": "Better-pass9", "current_password": "Supersecret1!"},
            headers=a_h,
        )
        assert r.status_code == 200

        assert_closed_by_server(a_sock)
        b_sock.send_json({"type": "ping"})
        assert b_sock.receive_json() == {"type": "pong"}  # bob is untouched
    finally:
        a_ws.__exit__(None, None, None)
        b_ws.__exit__(None, None, None)


def test_old_token_cannot_open_a_socket_after_a_password_change(sync_client):
    old_tokens, old_h = make_user(sync_client, "alice")
    sync_client.patch(
        f"{API}/users/{user_id(sync_client, old_h)}",
        json={"password": "Better-pass9", "current_password": "Supersecret1!"},
        headers=old_h,
    )
    with sync_client.websocket_connect(f"{API}/ws") as ws:
        ws.send_json({"type": "auth", "token": old_tokens["access_token"]})
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_json()
        assert exc.value.code == 4401

    new_tokens = sync_client.post(f"{API}/auth/login", data={"username": "alice", "password": "Better-pass9"}).json()
    with sync_client.websocket_connect(f"{API}/ws") as ws:
        ws.send_json({"type": "auth", "token": new_tokens["access_token"]})
        assert ws.receive_json()["type"] == "auth.ok"


def test_account_deletion_closes_the_users_socket(sync_client):
    a_tokens, a_h = make_user(sync_client, "alice")
    b_tokens, b_h = make_user(sync_client, "bob")
    a_ws, a_sock = open_socket(sync_client, a_tokens["access_token"])
    b_ws, b_sock = open_socket(sync_client, b_tokens["access_token"])
    try:
        assert a_sock.receive_json()["type"] == "auth.ok" and b_sock.receive_json()["type"] == "auth.ok"
        assert sync_client.delete(f"{API}/users/{user_id(sync_client, a_h)}", headers=a_h).status_code == 204

        assert_closed_by_server(a_sock)

        # and the deleted user receives nothing any more: bob's own task event still reaches bob
        sync_client.post(f"{API}/tasks", json={"title": "after"}, headers=b_h)
        assert b_sock.receive_json()["type"] == "task.created"
    finally:
        a_ws.__exit__(None, None, None)
        b_ws.__exit__(None, None, None)


def test_changing_only_the_email_keeps_the_socket_open(sync_client):
    tokens, h = make_user(sync_client, "alice")
    ws, sock = open_socket(sync_client, tokens["access_token"])
    try:
        assert sock.receive_json()["type"] == "auth.ok"
        sync_client.patch(f"{API}/users/{user_id(sync_client, h)}", json={"email": "new@example.com"}, headers=h)
        sock.send_json({"type": "ping"})
        assert sock.receive_json() == {"type": "pong"}
    finally:
        ws.__exit__(None, None, None)


async def test_manager_disconnect_user_closes_only_that_users_sockets():
    class Sock:
        def __init__(self, fail=False):
            self.closed_with, self.fail = None, fail

        async def close(self, code):
            if self.fail:
                raise RuntimeError("already closed")
            self.closed_with = code

    m = ConnectionManager()
    mine1, mine2, broken, other = Sock(), Sock(), Sock(fail=True), Sock()
    m.add(mine1, 1)
    m.add(mine2, 1)
    m.add(broken, 1)
    m.add(other, 2)
    assert await m.disconnect_user(1) == 3  # a socket that fails to close does not stop the others
    assert mine1.closed_with == 4401 and mine2.closed_with == 4401 and other.closed_with is None
    assert m.count == 1
    assert await m.disconnect_user(99) == 0

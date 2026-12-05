"""Package B: current password, token revocation, login throttling, hashing off the event loop."""
import asyncio
import threading
import time
from datetime import datetime, timedelta, timezone

import jwt
from httpx import ASGITransport, AsyncClient

from app.core import security
from app.core.config import settings
from app.core.rate_limit import FailureLimiter
from app.main import app
from app.services import auth as auth_service
from tests.test_auth import USER, auth, register_and_login

API = "/api/v1"
OLD = USER["password"]  # Supersecret1!
NEW = "Better-pass9"


async def me(client, tokens):
    return (await client.get(f"{API}/users/me", headers=auth(tokens))).json()


async def change_password(client, tokens, uid, current, new=NEW):
    return await client.patch(
        f"{API}/users/{uid}", json={"password": new, "current_password": current}, headers=auth(tokens)
    )


async def login(client, username="alice", password=OLD):
    return await client.post(f"{API}/auth/login", data={"username": username, "password": password})


# ---------------------------------------------------------------- 7. current password required
async def test_new_password_without_current_password_is_rejected(client):
    tokens = await register_and_login(client)
    uid = (await me(client, tokens))["id"]
    r = await client.patch(f"{API}/users/{uid}", json={"password": NEW}, headers=auth(tokens))
    assert r.status_code == 422
    assert "current password" in r.text.lower()
    assert (await login(client)).status_code == 200  # nothing changed


async def test_wrong_current_password_is_rejected_and_changes_nothing(client):
    tokens = await register_and_login(client)
    uid = (await me(client, tokens))["id"]
    r = await change_password(client, tokens, uid, current="Wrong-pass1!")
    assert r.status_code == 400 and r.json()["detail"] == "Current password is incorrect"
    assert (await login(client)).status_code == 200
    assert (await login(client, password=NEW)).status_code == 401


async def test_correct_current_password_changes_the_password(client):
    tokens = await register_and_login(client)
    uid = (await me(client, tokens))["id"]
    r = await change_password(client, tokens, uid, current=OLD)
    assert r.status_code == 200
    assert "password" not in r.text  # neither the new password, the hash nor the current password is echoed back
    assert (await login(client, password=NEW)).status_code == 200
    assert (await login(client, password=OLD)).status_code == 401


async def test_email_and_username_changes_do_not_need_the_current_password(client):
    tokens = await register_and_login(client)
    uid = (await me(client, tokens))["id"]
    r = await client.patch(f"{API}/users/{uid}", json={"username": "alice2"}, headers=auth(tokens))
    assert r.status_code == 200 and r.json()["username"] == "alice2"


async def test_current_password_is_not_needed_when_no_new_password_is_sent(client):
    tokens = await register_and_login(client)
    uid = (await me(client, tokens))["id"]
    r = await client.patch(f"{API}/users/{uid}", json={"current_password": OLD, "email": "a2@example.com"}, headers=auth(tokens))
    assert r.status_code == 200 and (await login(client)).status_code == 200


async def test_guessing_the_current_password_is_throttled(client):
    """A thief with a stolen token must not be able to guess the password through the change endpoint."""
    tokens = await register_and_login(client)
    uid = (await me(client, tokens))["id"]
    for _ in range(5):
        assert (await change_password(client, tokens, uid, current="Wrong-pass1!")).status_code == 400
    r = await change_password(client, tokens, uid, current="Wrong-pass1!")
    assert r.status_code == 429 and int(r.headers["Retry-After"]) > 0
    r = await change_password(client, tokens, uid, current=OLD)  # even the right one waits while blocked
    assert r.status_code == 429
    assert (await login(client, password=NEW)).status_code == 401  # and nothing was changed


# ---------------------------------------------------------------- 8. tokens die with the old password
async def test_tokens_carry_the_users_token_version(client):
    tokens = await register_and_login(client)
    uid = (await me(client, tokens))["id"]
    key, alg = settings.secret_key, [settings.algorithm]
    assert jwt.decode(tokens["access_token"], key, algorithms=alg)["tv"] == 0
    assert jwt.decode(tokens["refresh_token"], key, algorithms=alg)["tv"] == 0
    await change_password(client, tokens, uid, current=OLD)
    fresh = (await login(client, password=NEW)).json()
    assert jwt.decode(fresh["access_token"], key, algorithms=alg)["tv"] == 1
    assert jwt.decode(fresh["refresh_token"], key, algorithms=alg)["tv"] == 1


async def test_old_access_and_refresh_tokens_stop_working_after_a_password_change(client):
    old = await register_and_login(client)
    uid = (await me(client, old))["id"]
    assert (await change_password(client, old, uid, current=OLD)).status_code == 200

    assert (await client.get(f"{API}/users/me", headers=auth(old))).status_code == 401
    r = await client.post(f"{API}/auth/refresh", json={"refresh_token": old["refresh_token"]})
    assert r.status_code == 401

    new = (await login(client, password=NEW)).json()  # the silent re-login the frontend performs
    assert (await client.get(f"{API}/users/me", headers=auth(new))).status_code == 200
    r = await client.post(f"{API}/auth/refresh", json={"refresh_token": new["refresh_token"]})
    assert r.status_code == 200
    assert (await client.get(f"{API}/users/me", headers=auth(r.json()))).status_code == 200


async def test_a_refresh_after_the_change_cannot_resurrect_old_tokens(client):
    old = await register_and_login(client)
    uid = (await me(client, old))["id"]
    await change_password(client, old, uid, current=OLD)
    # a thief holding the old refresh token tries again and again
    for _ in range(3):
        assert (await client.post(f"{API}/auth/refresh", json={"refresh_token": old["refresh_token"]})).status_code == 401


async def test_password_change_does_not_affect_other_users_tokens(client):
    a = await register_and_login(client)
    bob = {"email": "bob@example.com", "username": "bob", "password": "Supersecret2!"}
    b = await register_and_login(client, bob)
    await change_password(client, a, (await me(client, a))["id"], current=OLD)
    assert (await client.get(f"{API}/users/me", headers=auth(b))).status_code == 200


async def test_changing_email_or_username_keeps_tokens_valid(client):
    tokens = await register_and_login(client)
    uid = (await me(client, tokens))["id"]
    await client.patch(f"{API}/users/{uid}", json={"username": "alice2", "email": "a2@example.com"}, headers=auth(tokens))
    assert (await client.get(f"{API}/users/me", headers=auth(tokens))).status_code == 200


def _token(user_id, token_type, **extra):
    now = datetime.now(timezone.utc)
    payload = {"sub": str(user_id), "type": token_type, "iat": now, "exp": now + timedelta(minutes=5), **extra}
    return jwt.encode(payload, settings.secret_key, algorithm=settings.algorithm)


async def test_tokens_from_before_this_feature_work_until_the_first_password_change(client):
    """Tokens issued before the `tv` claim existed count as version 0: the upgrade does not log anyone out."""
    tokens = await register_and_login(client)
    uid = (await me(client, tokens))["id"]
    legacy = {"access_token": _token(uid, "access"), "refresh_token": _token(uid, "refresh")}
    assert (await client.get(f"{API}/users/me", headers=auth(legacy))).status_code == 200
    assert (await client.post(f"{API}/auth/refresh", json={"refresh_token": legacy["refresh_token"]})).status_code == 200
    await change_password(client, tokens, uid, current=OLD)
    assert (await client.get(f"{API}/users/me", headers=auth(legacy))).status_code == 401
    assert (await client.post(f"{API}/auth/refresh", json={"refresh_token": legacy["refresh_token"]})).status_code == 401


async def test_a_correctly_signed_token_with_the_wrong_version_is_rejected(client):
    tokens = await register_and_login(client)
    uid = (await me(client, tokens))["id"]
    for wrong in (1, 5, -1):
        forged = {"access_token": _token(uid, "access", tv=wrong)}
        assert (await client.get(f"{API}/users/me", headers=auth(forged))).status_code == 401
    garbage = {"access_token": _token(uid, "access", tv="not-a-number")}
    assert (await client.get(f"{API}/users/me", headers=auth(garbage))).status_code == 401


# ---------------------------------------------------------------- 9. login throttling
class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_limiter_blocks_after_max_failures_and_frees_after_the_window():
    clock = FakeClock()
    lim = FailureLimiter(max_failures=5, window_seconds=900, clock=clock)
    for _ in range(4):
        lim.record_failure("k")
    assert lim.retry_after("k") == 0  # 4 failures: still allowed
    lim.record_failure("k")
    assert lim.retry_after("k") == 900  # 5th failure: blocked for the whole window
    clock.now += 600
    assert lim.retry_after("k") == 300
    clock.now += 300
    assert lim.retry_after("k") == 0  # window over


def test_limiter_window_slides():
    clock = FakeClock()
    lim = FailureLimiter(max_failures=3, window_seconds=100, clock=clock)
    lim.record_failure("k")  # t=0
    clock.now += 60
    lim.record_failure("k")  # t=60
    lim.record_failure("k")  # t=60 -> blocked
    assert lim.retry_after("k") == 40  # the failure at t=0 leaves the window at t=100, which frees one slot
    clock.now += 40
    assert lim.retry_after("k") == 0


def test_limiter_keys_are_independent_and_reset_clears():
    lim = FailureLimiter(max_failures=2, window_seconds=100, clock=FakeClock())
    lim.record_failure("a")
    lim.record_failure("a")
    assert lim.retry_after("a") > 0 and lim.retry_after("b") == 0
    lim.reset("a")
    assert lim.retry_after("a") == 0


def test_limiter_memory_is_bounded():
    clock = FakeClock()
    lim = FailureLimiter(max_failures=5, window_seconds=100, max_keys=3, clock=clock)
    for k in ("a", "b", "c"):
        lim.record_failure(k)
    clock.now += 101  # all three have expired: they are forgotten first
    lim.record_failure("d")
    assert set(lim._failures) == {"d"}
    for k in ("e", "f", "g", "h"):  # nothing expired: the oldest keys are dropped, the table never exceeds the cap
        lim.record_failure(k)
        assert len(lim._failures) <= 3


async def test_five_wrong_logins_then_429_with_retry_after(client):
    await register_and_login(client)
    for _ in range(5):
        assert (await login(client, password="nope")).status_code == 401
    r = await login(client, password="nope")
    assert r.status_code == 429
    assert 0 < int(r.headers["Retry-After"]) <= 900
    assert "Too many failed attempts" in r.json()["detail"]


async def test_correct_password_is_refused_while_blocked_and_costs_no_hashing(client, monkeypatch):
    await register_and_login(client)
    for _ in range(5):
        await login(client, password="nope")
    calls = []
    real = auth_service.verify_password_async

    async def counting(*args, **kwargs):
        calls.append(1)
        return await real(*args, **kwargs)

    monkeypatch.setattr(auth_service, "verify_password_async", counting)
    assert (await login(client)).status_code == 429  # the right password, still refused
    assert calls == []  # refused before any password hashing happened


async def test_other_usernames_and_other_ips_are_not_affected(client):
    await register_and_login(client)
    bob = {"email": "bob@example.com", "username": "bob", "password": "Supersecret2!"}
    await register_and_login(client, bob)
    for _ in range(6):
        await login(client, password="nope")
    assert (await login(client, "bob", "Supersecret2!")).status_code == 200  # another username
    transport = ASGITransport(app=app, client=("10.9.8.7", 5000))
    async with AsyncClient(transport=transport, base_url="http://test") as elsewhere:
        assert (await login(elsewhere)).status_code == 200  # same username from another address
    assert (await login(client)).status_code == 429  # the blocked pair stays blocked


async def test_success_resets_the_counter(client):
    await register_and_login(client)
    for _ in range(4):
        await login(client, password="nope")
    assert (await login(client)).status_code == 200
    for _ in range(4):
        assert (await login(client, password="nope")).status_code == 401  # a fresh count of 4, not 8
    assert (await login(client)).status_code == 200


async def test_unknown_usernames_are_throttled_too(client):
    for _ in range(5):
        assert (await login(client, "ghost", "x")).status_code == 401
    assert (await login(client, "ghost", "x")).status_code == 429  # same answer shape as for a real account


async def test_username_capitalisation_cannot_dodge_the_limit(client):
    await register_and_login(client)
    for name in ("alice", "Alice", "ALICE", "aLiCe", "alice"):
        assert (await login(client, name, "nope")).status_code == 401
    assert (await login(client, "ALICE", "nope")).status_code == 429


async def test_block_ends_when_the_window_has_passed(client, monkeypatch):
    from app.core import rate_limit

    clock = FakeClock()
    monkeypatch.setattr(rate_limit.login_limiter, "_clock", clock)
    await register_and_login(client)
    for _ in range(5):
        await login(client, password="nope")
    assert (await login(client)).status_code == 429
    clock.now += 15 * 60 + 1
    assert (await login(client)).status_code == 200


# ---------------------------------------------------------------- 10. hashing off the event loop
class FakeHasher:
    """Records which thread runs the work and how many run at once."""

    def __init__(self, delay=0.0):
        self.delay, self.threads, self.running, self.peak = delay, [], 0, 0
        self._lock = threading.Lock()

    def _work(self):
        with self._lock:
            self.running += 1
            self.peak = max(self.peak, self.running)
        self.threads.append(threading.current_thread())
        time.sleep(self.delay)
        with self._lock:
            self.running -= 1

    def hash(self, password):
        self._work()
        return "hashed"

    def verify(self, hashed, password):
        self._work()
        return True


async def test_async_hashing_round_trip():
    hashed = await security.hash_password_async("Supersecret1!")
    assert hashed.startswith("$argon2")
    assert await security.verify_password_async("Supersecret1!", hashed) is True
    assert await security.verify_password_async("wrong", hashed) is False


async def test_hashing_runs_in_a_worker_thread_not_on_the_event_loop(monkeypatch):
    fake = FakeHasher()
    monkeypatch.setattr(security, "_hasher", fake)
    await security.hash_password_async("x")
    await security.verify_password_async("x", "h")
    assert len(fake.threads) == 2
    for t in fake.threads:
        assert t is not threading.main_thread() and t.name.startswith("argon2")


async def test_event_loop_stays_responsive_while_hashing(monkeypatch):
    """A heartbeat runs on the event loop while three slow hashes are in progress. If hashing blocked the loop,
    the heartbeat would stall for the length of a hash (here 0.4 s); with worker threads its gaps stay small."""
    monkeypatch.setattr(security, "_hasher", FakeHasher(delay=0.4))
    gaps = []

    async def heartbeat():
        last = time.perf_counter()
        for _ in range(20):
            await asyncio.sleep(0.01)
            now = time.perf_counter()
            gaps.append(now - last)
            last = now

    beat = asyncio.create_task(heartbeat())
    await asyncio.gather(*(security.hash_password_async("x") for _ in range(3)))
    await beat
    assert len(gaps) == 20 and max(gaps) < 0.2


async def test_hash_concurrency_is_bounded(monkeypatch):
    fake = FakeHasher(delay=0.05)
    monkeypatch.setattr(security, "_hasher", fake)
    await asyncio.gather(*(security.hash_password_async("x") for _ in range(12)))
    assert 1 < fake.peak <= 4  # runs in parallel, but never more than the pool size (bounds memory use)

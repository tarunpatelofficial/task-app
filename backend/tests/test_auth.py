USER = {"email": "alice@example.com", "username": "alice", "password": "Supersecret1!"}


async def register_and_login(client, user=USER):
    r = await client.post("/api/v1/auth/register", json=user)
    assert r.status_code == 201, r.text
    r = await client.post(
        "/api/v1/auth/login", data={"username": user["username"], "password": user["password"]}
    )
    assert r.status_code == 200, r.text
    return r.json()


def auth(tokens):
    return {"Authorization": f"Bearer {tokens['access_token']}"}


async def test_register_hides_password(client):
    r = await client.post("/api/v1/auth/register", json=USER)
    assert r.status_code == 201
    assert "password" not in r.text and "hashed_password" not in r.text


async def test_duplicate_username_and_email(client):
    await client.post("/api/v1/auth/register", json=USER)
    r = await client.post("/api/v1/auth/register", json={**USER, "email": "other@example.com"})
    assert r.status_code == 409
    r = await client.post("/api/v1/auth/register", json={**USER, "username": "other"})
    assert r.status_code == 409


async def test_login_wrong_password(client):
    await client.post("/api/v1/auth/register", json=USER)
    r = await client.post("/api/v1/auth/login", data={"username": "alice", "password": "nope"})
    assert r.status_code == 401


async def test_me_requires_token(client):
    assert (await client.get("/api/v1/users/me")).status_code == 401


async def test_me_with_token(client):
    tokens = await register_and_login(client)
    r = await client.get("/api/v1/users/me", headers=auth(tokens))
    assert r.status_code == 200 and r.json()["username"] == "alice"


async def test_refresh_flow(client):
    tokens = await register_and_login(client)
    r = await client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert r.status_code == 200
    # access token must not work as a refresh token, and vice versa
    r = await client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["access_token"]})
    assert r.status_code == 401
    r = await client.get(
        "/api/v1/users/me", headers={"Authorization": f"Bearer {tokens['refresh_token']}"}
    )
    assert r.status_code == 401


async def test_update_and_delete_own_account_only(client):
    a = await register_and_login(client)
    bob = {"email": "bob@example.com", "username": "bob", "password": "Supersecret2!"}
    b = await register_and_login(client, bob)
    bob_id = (await client.get("/api/v1/users/me", headers=auth(b))).json()["id"]
    alice_id = (await client.get("/api/v1/users/me", headers=auth(a))).json()["id"]

    assert (await client.patch(f"/api/v1/users/{bob_id}", json={"username": "x1x"}, headers=auth(a))).status_code == 403
    assert (await client.delete(f"/api/v1/users/{bob_id}", headers=auth(a))).status_code == 403

    r = await client.patch(f"/api/v1/users/{alice_id}", json={"username": "alice2"}, headers=auth(a))
    assert r.status_code == 200 and r.json()["username"] == "alice2"

    assert (await client.delete(f"/api/v1/users/{alice_id}", headers=auth(a))).status_code == 204
    assert (await client.get("/api/v1/users/me", headers=auth(a))).status_code == 401


async def test_list_users(client):
    tokens = await register_and_login(client)
    r = await client.get("/api/v1/users", headers=auth(tokens))
    assert r.status_code == 200 and len(r.json()) == 1


async def test_password_rules_on_register(client):
    base = {"email": "weak@example.com", "username": "weak"}
    for bad in ["Sh0rt!", "alllowercase1!", "ALLUPPERCASE1!", "NoSpecialChar1", "Has Space1 only"]:
        r = await client.post("/api/v1/auth/register", json={**base, "password": bad})
        assert r.status_code == 422, bad
    r = await client.post("/api/v1/auth/register", json={**base, "password": "Good-Pass1"})
    assert r.status_code == 201


async def test_password_rules_on_change(client):
    tokens = await register_and_login(client)
    uid = (await client.get("/api/v1/users/me", headers=auth(tokens))).json()["id"]
    cur = USER["password"]
    r = await client.patch(
        f"/api/v1/users/{uid}", json={"password": "weakpassword", "current_password": cur}, headers=auth(tokens)
    )
    assert r.status_code == 422
    r = await client.patch(
        f"/api/v1/users/{uid}", json={"password": "Better-pass9", "current_password": cur}, headers=auth(tokens)
    )
    assert r.status_code == 200
    r = await client.post("/api/v1/auth/login", data={"username": "alice", "password": "Better-pass9"})
    assert r.status_code == 200


async def test_login_does_not_enforce_password_rules(client):
    # login never validates strength (older accounts must keep working): a wrong password is a plain 401
    await register_and_login(client)
    r = await client.post("/api/v1/auth/login", data={"username": "alice", "password": "wrong"})
    assert r.status_code == 401  # a wrong password is a normal 401, not a 422


async def test_username_is_case_insensitive_on_register(client):
    await register_and_login(client)  # alice
    for variant in ["Alice", "ALICE", "aLiCe"]:
        r = await client.post(
            "/api/v1/auth/register",
            json={"email": f"x{variant}@example.com", "username": variant, "password": "Supersecret1!"},
        )
        assert r.status_code == 409, variant
        assert r.json()["detail"] == "Username already taken"


async def test_login_username_is_case_insensitive(client):
    await register_and_login(client)
    r = await client.post("/api/v1/auth/login", data={"username": "ALICE", "password": "Supersecret1!"})
    assert r.status_code == 200


async def test_user_can_change_only_the_case_of_own_username(client):
    tokens = await register_and_login(client)
    uid = (await client.get("/api/v1/users/me", headers=auth(tokens))).json()["id"]
    r = await client.patch(f"/api/v1/users/{uid}", json={"username": "Alice"}, headers=auth(tokens))
    assert r.status_code == 200 and r.json()["username"] == "Alice"


async def test_cannot_rename_to_another_users_name_in_other_case(client):
    await register_and_login(client)  # alice
    r = await client.post(
        "/api/v1/auth/register", json={"email": "bob@example.com", "username": "bob", "password": "Supersecret2!"}
    )
    bob = r.json()["id"]
    bob_tokens = (await client.post("/api/v1/auth/login", data={"username": "bob", "password": "Supersecret2!"})).json()
    r = await client.patch(f"/api/v1/users/{bob}", json={"username": "ALICE"}, headers=auth(bob_tokens))
    assert r.status_code == 409


async def test_race_past_the_check_gives_409_not_500(client, monkeypatch):
    """If two requests pass the pre-check at once, the database constraint must still produce a clean 409."""
    from app.services.user import UserService

    async def no_check(self, *args, **kwargs):  # simulate losing the race
        return None

    await register_and_login(client)  # alice
    monkeypatch.setattr(UserService, "_ensure_unique", no_check)
    r = await client.post(
        "/api/v1/auth/register", json={"email": "other@example.com", "username": "Alice", "password": "Supersecret1!"}
    )
    assert r.status_code == 409
    r = await client.post(
        "/api/v1/auth/register", json={"email": "alice@example.com", "username": "newname", "password": "Supersecret1!"}
    )
    assert r.status_code == 409


# ---------------------------------------------------------------- Package C: emails stay private
async def test_user_list_and_lookup_expose_only_id_and_username(client):
    a = await register_and_login(client)
    bob = {"email": "bob@example.com", "username": "bob", "password": "Supersecret2!"}
    await register_and_login(client, bob)

    r = await client.get("/api/v1/users", headers=auth(a))
    assert r.status_code == 200 and len(r.json()) == 2
    for item in r.json():
        assert set(item) == {"id", "username"}
    assert "@" not in r.text  # no email anywhere in the list

    bob_id = next(u["id"] for u in r.json() if u["username"] == "bob")
    r = await client.get(f"/api/v1/users/{bob_id}", headers=auth(a))
    assert r.status_code == 200 and set(r.json()) == {"id", "username"}


async def test_me_still_returns_your_own_email(client):
    a = await register_and_login(client)
    r = await client.get("/api/v1/users/me", headers=auth(a))
    assert r.json()["email"] == "alice@example.com"
    assert {"id", "username", "email", "is_active", "created_at"} <= set(r.json())


async def test_register_and_update_still_return_your_own_email(client):
    r = await client.post("/api/v1/auth/register", json=USER)
    assert r.status_code == 201 and r.json()["email"] == "alice@example.com"
    tokens = (await client.post("/api/v1/auth/login", data={"username": "alice", "password": USER["password"]})).json()
    me = (await client.get("/api/v1/users/me", headers=auth(tokens))).json()
    r = await client.patch(f"/api/v1/users/{me['id']}", json={"email": "new@example.com"}, headers=auth(tokens))
    assert r.status_code == 200 and r.json()["email"] == "new@example.com"

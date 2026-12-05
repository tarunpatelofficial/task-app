from tests.test_auth import auth, register_and_login

BOB = {"email": "bob@example.com", "username": "bob", "password": "Supersecret2!"}
T = "/api/v1/tasks"


async def setup_two(client):
    a = await register_and_login(client)
    b = await register_and_login(client, BOB)
    ida = (await client.get("/api/v1/users/me", headers=auth(a))).json()["id"]
    idb = (await client.get("/api/v1/users/me", headers=auth(b))).json()["id"]
    return a, b, ida, idb


async def test_requires_auth(client):
    assert (await client.get(T)).status_code == 401
    assert (await client.post(T, json={"title": "x"})).status_code == 401


async def test_create_and_read(client):
    a, _, ida, _ = await setup_two(client)
    r = await client.post(
        T,
        json={"title": "Write docs", "description": "d", "due_date": "2030-01-01T00:00:00Z"},
        headers=auth(a),
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "todo" and body["creator"]["id"] == ida and body["assignee"] is None
    r = await client.get(f"{T}/{body['id']}", headers=auth(a))
    assert r.status_code == 200 and r.json()["title"] == "Write docs"
    assert (await client.get(f"{T}/999", headers=auth(a))).status_code == 404


async def test_validation(client):
    a, *_ = await setup_two(client)
    assert (await client.post(T, json={"title": ""}, headers=auth(a))).status_code == 422
    assert (await client.post(T, json={"title": "x", "status": "bogus"}, headers=auth(a))).status_code == 422
    assert (await client.post(T, json={"title": "x", "assignee_id": 999}, headers=auth(a))).status_code == 422


async def test_assign_and_clear(client):
    a, b, ida, idb = await setup_two(client)
    tid = (await client.post(T, json={"title": "t"}, headers=auth(a))).json()["id"]

    r = await client.put(f"{T}/{tid}/assignee", json={"assignee_id": idb}, headers=auth(a))
    assert r.status_code == 200 and r.json()["assignee"]["username"] == "bob"

    # assignee can now edit; status change works
    r = await client.patch(f"{T}/{tid}", json={"status": "in_progress"}, headers=auth(b))
    assert r.status_code == 200 and r.json()["status"] == "in_progress"

    r = await client.put(f"{T}/{tid}/assignee", json={"assignee_id": None}, headers=auth(a))
    assert r.status_code == 200 and r.json()["assignee"] is None


async def test_patch_only_changes_sent_fields_and_can_clear(client):
    a, *_ = await setup_two(client)
    tid = (
        await client.post(
            T, json={"title": "t", "description": "keep", "due_date": "2030-01-01T00:00:00Z"}, headers=auth(a)
        )
    ).json()["id"]
    r = await client.patch(f"{T}/{tid}", json={"title": "new"}, headers=auth(a))
    assert r.json()["description"] == "keep" and r.json()["due_date"] is not None
    r = await client.patch(f"{T}/{tid}", json={"due_date": None}, headers=auth(a))
    assert r.json()["due_date"] is None and r.json()["title"] == "new"
    assert (await client.patch(f"{T}/{tid}", json={"title": None}, headers=auth(a))).status_code == 422


async def test_permissions(client):
    a, b, _, idb = await setup_two(client)
    tid = (await client.post(T, json={"title": "t"}, headers=auth(a))).json()["id"]
    # unrelated user: can read, cannot edit or delete
    assert (await client.get(f"{T}/{tid}", headers=auth(b))).status_code == 200
    assert (await client.patch(f"{T}/{tid}", json={"title": "hack"}, headers=auth(b))).status_code == 403
    assert (await client.delete(f"{T}/{tid}", headers=auth(b))).status_code == 403
    # assignee can change status but still can't delete
    await client.put(f"{T}/{tid}/assignee", json={"assignee_id": idb}, headers=auth(a))
    assert (await client.patch(f"{T}/{tid}", json={"status": "in_progress"}, headers=auth(b))).status_code == 200
    assert (await client.delete(f"{T}/{tid}", headers=auth(b))).status_code == 403
    # creator deletes
    assert (await client.delete(f"{T}/{tid}", headers=auth(a))).status_code == 204
    assert (await client.get(f"{T}/{tid}", headers=auth(a))).status_code == 404


async def test_filters_sort_pagination(client):
    a, b, ida, idb = await setup_two(client)
    mk = lambda **kw: client.post(T, json=kw, headers=auth(a))
    await mk(title="alpha", status="todo", assignee_id=ida, due_date="2020-01-01T00:00:00Z")
    await mk(title="beta", status="done", assignee_id=idb, due_date="2020-01-02T00:00:00Z")
    await mk(title="gamma", status="in_progress", assignee_id=idb, due_date="2031-01-01T00:00:00Z")
    await mk(title="delta Search-me", status="todo", description="hello")

    async def titles(**params):
        r = await client.get(T, params=params, headers=auth(a))
        assert r.status_code == 200, r.text
        return [t["title"] for t in r.json()["items"]], r.json()["total"]

    assert (await titles(assignee_id=idb))[1] == 2
    assert (await titles(status="todo"))[1] == 2
    assert (await titles(assignee_id=idb, status="done"))[0] == ["beta"]
    assert (await titles(unassigned="true"))[0] == ["delta Search-me"]
    assert (await titles(q="search-ME"))[0] == ["delta Search-me"]
    assert (await titles(creator_id=ida))[1] == 4
    # overdue = past due and not done -> only alpha
    assert (await titles(overdue="true"))[0] == ["alpha"]
    assert (await titles(due_before="2020-06-01T00:00:00Z"))[1] == 2

    assert (await titles(sort_by="title", order="asc"))[0] == ["alpha", "beta", "delta Search-me", "gamma"]
    # due_date asc puts nulls last
    assert (await titles(sort_by="due_date", order="asc"))[0][-1] == "delta Search-me"

    page, total = await titles(sort_by="title", order="asc", skip=1, limit=2)
    assert page == ["beta", "delta Search-me"] and total == 4
    assert (await client.get(T, params={"limit": 1000}, headers=auth(a))).status_code == 422
    assert (await client.get(T, params={"sort_by": "password"}, headers=auth(a))).status_code == 422


async def test_deleting_user_unassigns_tasks(client):
    a, b, _, idb = await setup_two(client)
    tid = (await client.post(T, json={"title": "t", "assignee_id": idb}, headers=auth(a))).json()["id"]
    assert (await client.delete(f"/api/v1/users/{idb}", headers=auth(b))).status_code == 204
    r = await client.get(f"{T}/{tid}", headers=auth(a))
    assert r.status_code == 200 and r.json()["assignee"] is None


async def make_task(client, creator, **kw):
    r = await client.post(T, json={"title": "t", **kw}, headers=auth(creator))
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def test_assignee_can_only_change_status(client):
    a, b, _, idb = await setup_two(client)
    tid = await make_task(client, a, assignee_id=idb, description="d")
    for patch in ({"title": "x"}, {"description": "x"}, {"due_date": "2030-01-01T00:00:00Z"}, {"assignee_id": None}):
        r = await client.patch(f"{T}/{tid}", json=patch, headers=auth(b))
        assert r.status_code == 403, patch
        assert "Assignees can only change" in r.json()["detail"]
    assert (await client.put(f"{T}/{tid}/assignee", json={"assignee_id": None}, headers=auth(b))).status_code == 403
    assert (await client.delete(f"{T}/{tid}", headers=auth(b))).status_code == 403
    r = await client.patch(f"{T}/{tid}", json={"status": "in_progress"}, headers=auth(b))
    assert r.status_code == 200


async def test_assignee_resending_unchanged_fields_is_ok(client):
    a, b, _, idb = await setup_two(client)
    tid = await make_task(client, a, assignee_id=idb, description="d", due_date="2030-01-01T00:00:00Z")
    body = (await client.get(f"{T}/{tid}", headers=auth(b))).json()
    r = await client.patch(
        f"{T}/{tid}",
        json={"title": body["title"], "description": "d", "due_date": "2030-01-01T00:00:00Z",
              "assignee_id": idb, "status": "done"},
        headers=auth(b),
    )
    assert r.status_code == 200 and r.json()["status"] == "done"


async def test_assignee_status_moves_forward_only(client):
    a, b, _, idb = await setup_two(client)
    tid = await make_task(client, a, assignee_id=idb)
    # skipping ahead is allowed
    assert (await client.patch(f"{T}/{tid}", json={"status": "done"}, headers=auth(b))).status_code == 200
    # going back is not
    r = await client.patch(f"{T}/{tid}", json={"status": "in_progress"}, headers=auth(b))
    assert r.status_code == 403 and "earlier status" in r.json()["detail"]
    r = await client.patch(f"{T}/{tid}", json={"status": "todo"}, headers=auth(b))
    assert r.status_code == 403


async def test_creator_can_reopen_done_task(client):
    a, b, _, idb = await setup_two(client)
    tid = await make_task(client, a, assignee_id=idb)
    await client.patch(f"{T}/{tid}", json={"status": "done"}, headers=auth(b))
    r = await client.patch(f"{T}/{tid}", json={"status": "todo"}, headers=auth(a))
    assert r.status_code == 200 and r.json()["status"] == "todo"


async def test_creator_who_is_also_assignee_keeps_full_rights(client):
    a, _, ida, _ = await setup_two(client)
    tid = await make_task(client, a, assignee_id=ida)
    r = await client.patch(f"{T}/{tid}", json={"title": "renamed", "status": "done"}, headers=auth(a))
    assert r.status_code == 200
    r = await client.patch(f"{T}/{tid}", json={"status": "todo"}, headers=auth(a))
    assert r.status_code == 200
    assert (await client.delete(f"{T}/{tid}", headers=auth(a))).status_code == 204


async def test_outsider_is_read_only(client):
    a, b, ida, idb = await setup_two(client)
    c = await register_and_login(client, {"email": "carol@example.com", "username": "carol", "password": "Supersecret3!"})
    tid = await make_task(client, a, assignee_id=idb)
    assert (await client.get(f"{T}/{tid}", headers=auth(c))).status_code == 200
    assert (await client.patch(f"{T}/{tid}", json={"status": "done"}, headers=auth(c))).status_code == 403
    assert (await client.put(f"{T}/{tid}/assignee", json={"assignee_id": 3}, headers=auth(c))).status_code == 403
    assert (await client.delete(f"{T}/{tid}", headers=auth(c))).status_code == 403


async def orphan_task(client, creator, creator_id, **kw):
    """A task whose creator has deleted their account."""
    tid = await make_task(client, creator, **kw)
    assert (await client.delete(f"/api/v1/users/{creator_id}", headers=auth(creator))).status_code == 204
    return tid


async def test_orphan_unassigned_task_can_be_claimed(client):
    a, b, ida, idb = await setup_two(client)
    tid = await orphan_task(client, a, ida)
    r = await client.get(f"{T}/{tid}", headers=auth(b))
    assert r.json()["creator"] is None and r.json()["assignee"] is None
    r = await client.put(f"{T}/{tid}/assignee", json={"assignee_id": idb}, headers=auth(b))
    assert r.status_code == 200 and r.json()["assignee"]["id"] == idb


async def test_claimer_can_only_assign_to_self(client):
    a, b, ida, idb = await setup_two(client)
    c_tokens = await register_and_login(client, {"email": "carol@example.com", "username": "carol", "password": "Supersecret3!"})
    idc = (await client.get("/api/v1/users/me", headers=auth(c_tokens))).json()["id"]
    tid = await orphan_task(client, a, ida)
    # not for somebody else, and nothing besides claiming
    r = await client.put(f"{T}/{tid}/assignee", json={"assignee_id": idc}, headers=auth(b))
    assert r.status_code == 403 and "no owner" in r.json()["detail"]
    assert (await client.patch(f"{T}/{tid}", json={"title": "x"}, headers=auth(b))).status_code == 403
    assert (await client.patch(f"{T}/{tid}", json={"status": "done"}, headers=auth(b))).status_code == 403
    assert (await client.delete(f"{T}/{tid}", headers=auth(b))).status_code == 403
    # claim, after which nobody else can claim it
    assert (await client.put(f"{T}/{tid}/assignee", json={"assignee_id": idb}, headers=auth(b))).status_code == 200
    r = await client.put(f"{T}/{tid}/assignee", json={"assignee_id": idc}, headers=auth(c_tokens))
    assert r.status_code == 403


async def test_orphan_assigned_task_rules(client):
    a, b, ida, idb = await setup_two(client)
    tid = await orphan_task(client, a, ida, assignee_id=idb)
    # assignee keeps forward-only status rights; no creator remains, so no reopening
    assert (await client.patch(f"{T}/{tid}", json={"status": "done"}, headers=auth(b))).status_code == 200
    assert (await client.patch(f"{T}/{tid}", json={"status": "todo"}, headers=auth(b))).status_code == 403
    assert (await client.patch(f"{T}/{tid}", json={"title": "x"}, headers=auth(b))).status_code == 403
    # ...and may delete the orphan
    assert (await client.delete(f"{T}/{tid}", headers=auth(b))).status_code == 204


async def test_unassigned_task_with_creator_cannot_be_claimed(client):
    a, b, _, idb = await setup_two(client)
    tid = await make_task(client, a)  # creator still exists, nobody assigned
    r = await client.put(f"{T}/{tid}/assignee", json={"assignee_id": idb}, headers=auth(b))
    assert r.status_code == 403 and "Only the creator or assignee" in r.json()["detail"]


async def test_outsider_cannot_touch_orphan_with_assignee(client):
    a, b, ida, idb = await setup_two(client)
    c = await register_and_login(client, {"email": "carol@example.com", "username": "carol", "password": "Supersecret3!"})
    idc = (await client.get("/api/v1/users/me", headers=auth(c))).json()["id"]
    tid = await orphan_task(client, a, ida, assignee_id=idb)
    assert (await client.put(f"{T}/{tid}/assignee", json={"assignee_id": idc}, headers=auth(c))).status_code == 403
    assert (await client.delete(f"{T}/{tid}", headers=auth(c))).status_code == 403


async def test_creator_can_reassign_and_assignee_loses_rights(client):
    a, b, _, idb = await setup_two(client)
    tid = await make_task(client, a, assignee_id=idb)
    assert (await client.put(f"{T}/{tid}/assignee", json={"assignee_id": None}, headers=auth(a))).status_code == 200
    assert (await client.patch(f"{T}/{tid}", json={"status": "done"}, headers=auth(b))).status_code == 403


async def test_title_is_trimmed_and_blank_rejected(client):
    a, _, _, _ = await setup_two(client)
    for bad in ["", "   ", "\t\n "]:
        r = await client.post(T, json={"title": bad}, headers=auth(a))
        assert r.status_code == 422, repr(bad)
    r = await client.post(T, json={"title": "  hello  "}, headers=auth(a))
    assert r.status_code == 201 and r.json()["title"] == "hello"
    tid = r.json()["id"]
    assert (await client.patch(f"{T}/{tid}", json={"title": "    "}, headers=auth(a))).status_code == 422
    r = await client.patch(f"{T}/{tid}", json={"title": "  renamed "}, headers=auth(a))
    assert r.status_code == 200 and r.json()["title"] == "renamed"
    assert (await client.patch(f"{T}/{tid}", json={"title": None}, headers=auth(a))).status_code == 422


# ---------------------------------------------------------------- Package C: search is literal
async def test_search_treats_percent_underscore_and_backslash_literally(client):
    a, *_ = await setup_two(client)
    for title in ["100% done", "snake_case name", "plain title", "back\\slash", "Zzz 50 percent"]:
        assert (await client.post(T, json={"title": title}, headers=auth(a))).status_code == 201

    async def found(q):
        r = await client.get(T, params={"q": q}, headers=auth(a))
        assert r.status_code == 200, r.text
        return sorted(t["title"] for t in r.json()["items"])

    assert await found("%") == ["100% done"]  # used to match every task
    assert await found("_") == ["snake_case name"]  # used to match every task with at least one character
    assert await found("\\") == ["back\\slash"]
    assert await found("100%") == ["100% done"]
    assert await found("e_c") == ["snake_case name"]
    # ordinary searches are unchanged: case-insensitive substring
    assert await found("PLAIN") == ["plain title"]
    assert await found("nothing like this") == []


async def test_search_also_escapes_wildcards_in_descriptions(client):
    a, *_ = await setup_two(client)
    await client.post(T, json={"title": "a", "description": "ratio 50%"}, headers=auth(a))
    await client.post(T, json={"title": "b", "description": "no symbols"}, headers=auth(a))
    r = await client.get(T, params={"q": "50%"}, headers=auth(a))
    assert [t["title"] for t in r.json()["items"]] == ["a"]
    r = await client.get(T, params={"q": "%"}, headers=auth(a))
    assert [t["title"] for t in r.json()["items"]] == ["a"]


# ---------------------------------------------------------------- Package C: versions / lost updates
async def test_version_starts_at_one_and_increments_on_every_change(client):
    a, b, _, idb = await setup_two(client)
    r = await client.post(T, json={"title": "t"}, headers=auth(a))
    tid = r.json()["id"]
    assert r.json()["version"] == 1

    r = await client.patch(f"{T}/{tid}", json={"title": "t2"}, headers=auth(a))
    assert r.json()["version"] == 2
    r = await client.put(f"{T}/{tid}/assignee", json={"assignee_id": idb}, headers=auth(a))
    assert r.json()["version"] == 3
    r = await client.patch(f"{T}/{tid}", json={"status": "done"}, headers=auth(b))
    assert r.json()["version"] == 4
    # a request that changes nothing does not bump the version
    r = await client.patch(f"{T}/{tid}", json={"status": "done"}, headers=auth(b))
    assert r.json()["version"] == 4

    assert (await client.get(f"{T}/{tid}", headers=auth(a))).json()["version"] == 4
    listed = (await client.get(T, headers=auth(a))).json()["items"]
    assert listed[0]["version"] == 4


async def test_stale_version_is_rejected_with_409_and_changes_nothing(client):
    a, *_ = await setup_two(client)
    tid = (await client.post(T, json={"title": "orig"}, headers=auth(a))).json()["id"]

    r = await client.patch(f"{T}/{tid}", json={"title": "A", "version": 1}, headers=auth(a))
    assert r.status_code == 200 and r.json()["version"] == 2

    r = await client.patch(f"{T}/{tid}", json={"title": "B", "version": 1}, headers=auth(a))
    assert r.status_code == 409 and "changed by someone else" in r.json()["detail"]
    assert (await client.get(f"{T}/{tid}", headers=auth(a))).json()["title"] == "A"  # B was not written

    r = await client.patch(f"{T}/{tid}", json={"title": "B", "version": 2}, headers=auth(a))
    assert r.status_code == 200 and r.json()["title"] == "B" and r.json()["version"] == 3


async def test_version_is_optional_so_inline_changes_still_work(client):
    a, *_ = await setup_two(client)
    tid = (await client.post(T, json={"title": "t"}, headers=auth(a))).json()["id"]
    await client.patch(f"{T}/{tid}", json={"title": "x"}, headers=auth(a))
    r = await client.patch(f"{T}/{tid}", json={"status": "in_progress"}, headers=auth(a))  # no version sent
    assert r.status_code == 200 and r.json()["version"] == 3


async def test_editor_with_old_copy_conflicts_after_assignee_moves_status(client):
    """The scenario from the audit: creator has the edit form open while the assignee changes status."""
    a, b, _, idb = await setup_two(client)
    tid = (await client.post(T, json={"title": "t", "assignee_id": idb}, headers=auth(a))).json()["id"]
    loaded_version = (await client.get(f"{T}/{tid}", headers=auth(a))).json()["version"]

    assert (await client.patch(f"{T}/{tid}", json={"status": "in_progress"}, headers=auth(b))).status_code == 200

    r = await client.patch(
        f"{T}/{tid}", json={"title": "creator edit", "version": loaded_version}, headers=auth(a)
    )
    assert r.status_code == 409
    task = (await client.get(f"{T}/{tid}", headers=auth(a))).json()
    assert task["title"] == "t" and task["status"] == "in_progress"  # nobody's change was lost


async def test_permissions_are_checked_before_version(client):
    a, b, *_ = await setup_two(client)
    tid = (await client.post(T, json={"title": "t"}, headers=auth(a))).json()["id"]
    r = await client.patch(f"{T}/{tid}", json={"title": "x", "version": 999}, headers=auth(b))
    assert r.status_code == 403  # an outsider learns nothing about versions


async def test_stale_form_that_changes_nothing_is_not_a_conflict(client):
    a, *_ = await setup_two(client)
    tid = (await client.post(T, json={"title": "t"}, headers=auth(a))).json()["id"]
    await client.patch(f"{T}/{tid}", json={"title": "A"}, headers=auth(a))  # now version 2
    r = await client.patch(f"{T}/{tid}", json={"title": "A", "version": 1}, headers=auth(a))
    assert r.status_code == 200 and r.json()["version"] == 2


async def test_write_race_inside_the_database_becomes_409(client, monkeypatch):
    """If another request commits between our read and our write, the repository raises
    StaleTaskError and the API answers 409 (never 500)."""
    from app.repositories.task import StaleTaskError, TaskRepository

    a, *_ = await setup_two(client)
    tid = (await client.post(T, json={"title": "t"}, headers=auth(a))).json()["id"]

    async def lost_race(self, task):
        raise StaleTaskError()

    monkeypatch.setattr(TaskRepository, "save", lost_race)
    monkeypatch.setattr(TaskRepository, "delete", lost_race)
    r = await client.patch(f"{T}/{tid}", json={"title": "x"}, headers=auth(a))
    assert r.status_code == 409
    r = await client.delete(f"{T}/{tid}", headers=auth(a))
    assert r.status_code == 409

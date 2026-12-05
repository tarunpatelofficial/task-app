# Task Management Application with Real-time Updates

A collaborative task manager. Users register and log in, create tasks, assign them to teammates, filter and search
them, and see every change appear live in other users' browsers without refreshing the page.

- **Backend:** Python, **FastAPI**, **SQLAlchemy 2 (async)**, **PostgreSQL**, Alembic migrations, JWT authentication
- **Frontend:** **React 18 + TypeScript + Vite**, TanStack Query, React Router, React Hook Form + Zod, Axios
- **Real time:** authenticated **WebSocket**; every task change is pushed to all connected clients

## Quick start

You need Docker (for PostgreSQL), Python 3.12 and Node 18 or newer.

**1. Database** (from the project root)

    docker compose up -d db

**2. Backend** (new terminal, from the project root)

    cd backend
    python -m venv .venv
    . .venv/bin/activate            # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    cp .env.example .env            # Windows: copy .env.example .env
    alembic upgrade head            # creates the tables
    python -m uvicorn app.main:app --reload

The API is now at <http://localhost:8000> and its interactive docs at <http://localhost:8000/docs>.

> The migrations are already committed in `backend/alembic/versions/`, so `alembic upgrade head` is all you need to set
> up. Generate a new migration only after you change a model
> (`alembic revision --autogenerate -m "describe the change"`, then `alembic upgrade head`).
>
> On Windows, `python -m uvicorn ...` avoids an "Access is denied" error that the `uvicorn.exe` launcher can cause.

In development the server only logs a warning about the placeholder `SECRET_KEY`. For anything real, put a strong secret
in `backend/.env` (`SECRET_KEY=<output of: openssl rand -hex 32>`) and set `ENVIRONMENT=production`: in production the
server **refuses to start** with a placeholder or short key.

**3. Frontend** (another terminal, from the project root)

    cd frontend
    npm install
    npm run dev                     # http://localhost:5173

Vite proxies `/api` (including the WebSocket) to port 8000 during development, so there are no CORS problems.
Open <http://localhost:5173>, register an account and start creating tasks. Open a second browser (or a private window),
register a second user, and watch changes appear live.

**Everything in Docker (API + database):**

    cp backend/.env.example backend/.env      # Windows: copy backend\.env.example backend\.env
    docker compose up --build

The API container runs as an unprivileged user and applies migrations on start. The frontend is started separately with
`npm run dev`.

**Production build of the frontend:** `npm run build`, serve `frontend/dist`, and set `VITE_API_URL` for the frontend
and `CORS_ORIGINS` for the backend.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `password authentication failed for user "taskuser"` on `alembic upgrade head` | Another PostgreSQL (for example a local Windows install) is already listening on port 5432 and answers instead of the Docker database. Either stop that service, or change the host port: in `docker-compose.yml` use `ports: ["5433:5432"]` for `db`, set `DATABASE_URL=postgresql+asyncpg://taskuser:taskpass@localhost:5433/taskdb` in `backend/.env`, then run `docker compose down -v` and `docker compose up -d db` |
| `'vite' is not recognized` | Dependencies are not installed. Run `npm install` inside the `frontend` folder first |
| `SECRET_KEY is not safe` warning | Expected in development with the example key; it is only a warning. Set a real key in `backend/.env` (see above) |
| `Access is denied` when starting uvicorn on Windows | Start it with `python -m uvicorn app.main:app --reload` |
| Frontend shows "Offline" in the header | The backend is not running or not reachable on port 8000. Start it; the page reconnects by itself |

## Running the tests

    cd backend && pytest            # 100+ tests; uses in-memory SQLite, no database needed
    cd frontend && npm run build    # type-checks the whole frontend, then builds it

## Looking at the database

    docker compose exec db psql -U taskuser -d taskdb

Useful commands: `\dt` (list tables), `SELECT id, username, email FROM users;`,
`SELECT id, title, status, creator_id, assignee_id FROM tasks;`. A GUI such as DBeaver also works:
host `localhost`, port `5432`, database `taskdb`, user `taskuser`, password `taskpass`.

## What it does

| Area | Details |
|---|---|
| Accounts | Register, log in (JWT access + refresh tokens), edit or delete your own account; changing the password needs the current one and signs out every other session |
| Tasks | Create, view, edit, delete; title, description, status (To do / In progress / Done), due date |
| Assignment | Assign or unassign a task to any user, from the card or the edit form |
| Finding tasks | UI: search, status, assignee ("me" / unassigned / a user), overdue-only, sorting, pagination. API: also creator and due-date range |
| Live updates | Create, update and delete events reach every open browser instantly; auto-reconnect with backoff |
| Robustness | Edit-conflict detection (no silent overwrites), friendly offline message, cross-tab logout, automatic token refresh, error screen instead of a blank page |

### How this maps to the brief

| Requirement | Where |
|---|---|
| RESTful API with FastAPI | `backend/app/api/routers/` |
| Relational database and ORM | PostgreSQL + SQLAlchemy 2, Alembic migrations |
| User authentication | Username/password, JWT access + refresh tokens, Argon2 hashing |
| Task and user CRUD, assignment, fetching by user/status/other criteria | API overview below |
| Frontend choice | React + TypeScript + Vite |
| State management | TanStack Query (server state), React context (auth) |
| Registration, login, task display and editing, assignment | `frontend/src/pages`, `frontend/src/components` |
| Real-time updates | WebSocket, see *Real-time protocol* |

### API overview (all under `/api/v1`)

| Method and path | Purpose |
|---|---|
| `POST /auth/register`, `POST /auth/login`, `POST /auth/refresh` | Create account, get tokens, renew tokens |
| `GET /users`, `GET /users/{id}` | Other users: **`id` and `username` only** (emails are private) |
| `GET /users/me` | Your own account, including your email |
| `PATCH /users/{id}`, `DELETE /users/{id}` | Edit or delete **your own** account. Setting a new `password` requires `current_password` |
| `GET /tasks` | List with filters `assignee_id`, `creator_id`, `unassigned`, `status`, `due_before`, `due_after`, `overdue`, `q`, `sort_by`, `order`, `skip`, `limit` |
| `POST /tasks`, `GET /tasks/{id}`, `PATCH /tasks/{id}`, `DELETE /tasks/{id}` | Task CRUD. `PATCH` accepts an optional `version` (see *Concurrent edits*) |
| `PUT /tasks/{id}/assignee` | Assign (`{"assignee_id": 3}`) or unassign (`null`) |
| `WS /ws` | Real-time events (protocol below) |
| `GET /health` | Liveness: the process is up (outside `/api/v1`) |
| `GET /health/ready` | Readiness: also checks the database with `SELECT 1`; **503** if it is down or slow (3 s limit) |

Full request and response schemas are in the interactive docs at `/docs`.

## Rules

### Usernames and passwords

- **Username:** 3 to 50 characters (letters, digits, `.`, `_`, `-`). Uniqueness ignores case: `Alice` and `alice` are the
  same username, enforced by a database index as well as the service. Login also ignores case.
- **Password:** 8 to 128 characters with at least one uppercase letter, one lowercase letter and one special character.
  Checked on registration and on password change (the frontend shows the same rule). Passwords are hashed with Argon2.
- **Task title:** surrounding whitespace is removed; a blank title is rejected.
- **Search (`q`)** is a case-insensitive substring match on title and description. `%`, `_` and `\` are matched
  literally, not as wildcards.

### Who can do what on a task

Each user has one of four roles on each task:

| Role | Who | What they can do |
|---|---|---|
| **Creator** | Created the task | Everything: edit title, description and due date; change status in any direction (can reopen a Done task); assign, reassign or unassign; delete |
| **Assignee** | The task is assigned to them (and they are not the creator) | Change the **status only**, and only **forward** (To do → In progress → Done; skipping ahead is fine, going back is not) |
| **Claimer** | The task has no creator (account deleted) **and** no assignee | **Claim** it, i.e. assign it to themselves, and nothing else |
| **Anyone else** | Everyone else | Read-only |

Details:

- Everyone logged in can view and list all tasks; editing is limited by the roles above.
- A creator who is also the assignee keeps full creator rights.
- If the creator's account is gone but the task is assigned, the assignee keeps status-only (forward) rights and may
  delete the task. Once an orphaned task is claimed, nobody else can claim it.
- Re-sending unchanged fields is harmless; only actual changes are checked.
- Deleting a user keeps their tasks (shown as "created by deleted user"); tasks assigned to them become unassigned.

The rules live in `backend/app/services/task.py` (`role_of`, `update`, `assign`, `delete`) and are mirrored for display
in `frontend/src/permissions.ts`. The server is the one that enforces them.

### Security

- **Passwords:** hashed with Argon2, in a bounded 4-thread pool so a burst of logins cannot freeze the event loop.
- **Changing the password needs the current password** (`current_password`; 422 if missing, **400** if wrong; 400 on purpose,
  because a 401 would make the frontend try to refresh its token). Wrong guesses are throttled per account.
- **Tokens are revoked after a password change:** every token carries the user's `token_version` (`tv`); the change adds 1,
  so older access and refresh tokens are rejected (401), and the user's open WebSockets are closed with code 4401.
  The Account page signs in again with the new password, so the current session carries on.
- **Login throttling:** 5 failed logins per IP + username (case-insensitive) in 15 minutes give **429** with `Retry-After`.
  Checked before any hashing; unknown usernames count too; success resets the counter.
- **Token types:** an access token cannot be used as a refresh token and vice versa; forged, expired and `alg=none` tokens
  are rejected.
- **Privacy:** other users are exposed as id and username only; emails are visible only to their owner.
- **Deleting an account** also closes that user's open sockets.
- **Production guard:** with `ENVIRONMENT=production` the server refuses to start with a weak `SECRET_KEY`.

### Concurrent edits

Every task has a `version` that starts at 1 and goes up by one on each change. The edit form sends the version it
loaded; if the task changed in the meantime the server answers **409** and the form offers two choices: *Load their
version* (replace the form with the latest task) or *Keep my edits* (save over theirs). Nothing is lost silently.

- A save whose version matches succeeds; a stale form that would change nothing is not treated as a conflict.
- Permissions are checked first, so someone without edit rights gets 403, not 409.
- Inline changes (status and assignee dropdowns) do not send a version. The database still guards the write itself:
  SQLAlchemy writes `UPDATE ... WHERE id = ? AND version = ?`, so two truly simultaneous writers cannot both win; the loser
  gets 409. This is covered by tests that force a write race (`backend/tests/test_versioning.py` and `test_ws.py`).

## Real-time protocol (WebSocket)

Connect to `ws://localhost:8000/api/v1/ws`, then send within 5 seconds:

    {"type": "auth", "token": "<access token>"}

The server replies `{"type": "auth.ok", "user_id": 1}` or closes with code `4401`. Send `{"type": "ping"}`
periodically; the server answers `{"type": "pong"}`. The token travels in the first message rather than the URL so it
stays out of server and proxy logs.

Events pushed to every connected client:

    {"type": "task.created", "actor_id": 1, "task": {...}}
    {"type": "task.updated", "actor_id": 1, "task": {...}}
    {"type": "task.deleted", "actor_id": 1, "task_id": 7}

On any event the frontend invalidates its task queries, so every list refetches with its own filters, sort and page
(always consistent with the server; no manual cache merging).

## Architecture and design decisions

- **Layers:** routers (HTTP) → services (business rules) → repositories (database queries). Rules live in one place and
  are easy to test.
- **PostgreSQL + Alembic** rather than SQLite with `create_all`: it is what would be deployed, and schema changes are
  versioned. Tests use in-memory SQLite so they need no database.
- **Async SQLAlchemy + asyncpg**, matching FastAPI's async model.
- **WebSocket over SSE:** bidirectional (ping), and a simple authentication handshake.
- **Refetch on event instead of patching the cache:** simplest way to stay correct under server-side filtering, sorting
  and pagination. The trade-off is extra requests when many users are active.
- **TanStack Query** for server state (caching, pagination, optimistic status changes with rollback); React context
  only for authentication.
- **Axios interceptors:** attach the token; on a 401, refresh once (single flight) and retry.
- **`ON DELETE SET NULL`** for task creator and assignee: deleting an account never destroys other people's work.
- **Past due dates are allowed** on purpose (logging finished work, imports); the overdue flag makes them visible.

## Roadmap

Planned next steps if this were taken towards production:

- **Auth:** httpOnly-cookie refresh tokens with rotation, revocation on logout, throttling on registration, and Redis
  for the rate limiter so it works across several workers.
- **Real time at scale:** Redis pub/sub inside `app/realtime/manager.py` (callers do not change); events for user
  changes (new, renamed or deleted users) alongside the task events; in-app notifications when a task is assigned to you.
- **Search and lists:** a user search box instead of loading the first 100 users; PostgreSQL full-text or trigram
  indexes for search on large data sets.
- **Quality:** frontend tests (Vitest and Testing Library), a CI workflow running the backend tests, the frontend build and
  the migrations against PostgreSQL, linting, and an accessibility pass on the modal (focus trap, ARIA).
- **Features:** task comments and an admin role.

## Project structure

    backend/
      app/
        api/routers/      HTTP endpoints (auth, users, tasks, ws)     api/deps.py   dependency wiring, current user
        services/         business rules (task permissions, auth, users)
        repositories/     database queries
        models/ schemas/  SQLAlchemy models, Pydantic request/response models
        realtime/         WebSocket connection manager
        core/ db/         settings and security helpers, database session
      alembic/versions/   committed migrations
      tests/              pytest suite (auth, security, config, tasks and permissions, versioning, health, WebSocket)
    frontend/src/
      api/                Axios client (token refresh, error messages) and endpoint functions
      auth/               authentication context (login state, cross-tab sync)
      components/         TaskCard, TaskFormModal, Header, ErrorBoundary
      hooks/              TanStack Query hooks, WebSocket hook
      pages/              Login, Register, Tasks, Profile (Account)
      permissions.ts      what the UI offers each role   validation.ts   shared password rule
    docker-compose.yml    PostgreSQL + API
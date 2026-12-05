import asyncio
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routers import auth, tasks, users, ws
from app.core.config import settings
from app.db.session import get_db

log = logging.getLogger(__name__)
READY_TIMEOUT_SECONDS = 3

app = FastAPI(title="Task Manager API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

api = APIRouter(prefix="/api/v1")
api.include_router(auth.router)
api.include_router(users.router)
api.include_router(tasks.router)
api.include_router(ws.router)
app.include_router(api)


@app.get("/health", tags=["meta"])
async def health():
    """Liveness: the process is up. Does not touch the database."""
    return {"status": "ok"}


@app.get("/health/ready", tags=["meta"])
async def ready(db: Annotated[AsyncSession, Depends(get_db)]):
    """Readiness: the process can reach the database. 503 if it cannot (or is too slow to answer)."""
    try:
        await asyncio.wait_for(db.execute(text("SELECT 1")), timeout=READY_TIMEOUT_SECONDS)
    except Exception:
        log.exception("readiness check failed")
        return JSONResponse(status_code=503, content={"status": "unavailable", "database": "down"})
    return {"status": "ok", "database": "up"}

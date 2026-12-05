import asyncio

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect

from app.core.security import decode_token
from app.db.session import SessionLocal
from app.realtime.manager import ConnectionManager, get_manager
from app.repositories.user import UserRepository

router = APIRouter(tags=["realtime"])

AUTH_TIMEOUT_SECONDS = 5
WS_UNAUTHORIZED = 4401


async def _authenticate(ws: WebSocket) -> int | None:
    """First message must be {"type": "auth", "token": "<access token>"}.
    The token travels in the message body, not the URL, so it stays out of server/proxy logs."""
    try:
        msg = await asyncio.wait_for(ws.receive_json(), timeout=AUTH_TIMEOUT_SECONDS)
        if msg.get("type") != "auth":
            return None
        claims = decode_token(msg.get("token", ""), "access")
    except WebSocketDisconnect:
        raise
    except Exception:  # timeout, bad JSON, wrong shape
        return None
    if claims is None:
        return None
    # short-lived session: don't hold a pool connection for the life of the socket
    async with SessionLocal() as db:
        user = await UserRepository(db).get(claims.user_id)
    if not user or not user.is_active or user.token_version != claims.token_version:
        return None
    return user.id


@router.websocket("/ws")
async def websocket_endpoint(ws: WebSocket, manager: ConnectionManager = Depends(get_manager)):
    await ws.accept()
    try:
        user_id = await _authenticate(ws)
        if user_id is None:
            await ws.close(code=WS_UNAUTHORIZED)
            return
        manager.add(ws, user_id)
        await ws.send_json({"type": "auth.ok", "user_id": user_id})
        while True:
            msg = await ws.receive_json()
            if isinstance(msg, dict) and msg.get("type") == "ping":
                await ws.send_json({"type": "pong"})
    except WebSocketDisconnect:
        pass
    except Exception:
        # malformed frames etc.: close quietly
        try:
            await ws.close(code=1003)
        except Exception:
            pass
    finally:
        manager.remove(ws)

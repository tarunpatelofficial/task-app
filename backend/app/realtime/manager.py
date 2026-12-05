import asyncio
import json
import logging

from fastapi import WebSocket

log = logging.getLogger(__name__)


class ConnectionManager:
    """In-memory broadcast hub for authenticated WebSocket clients.

    Single-process only. To scale to several servers, keep this interface and
    publish through Redis pub/sub inside `broadcast` (each server then relays
    to its own local connections).
    """

    def __init__(self) -> None:
        self._conns: dict[WebSocket, int] = {}

    def add(self, ws: WebSocket, user_id: int) -> None:
        self._conns[ws] = user_id

    def remove(self, ws: WebSocket) -> None:
        self._conns.pop(ws, None)

    @property
    def count(self) -> int:
        return len(self._conns)

    async def _send(self, ws: WebSocket, data: str) -> None:
        try:
            await ws.send_text(data)
        except Exception:  # client went away; drop it
            self.remove(ws)

    async def broadcast(self, event: dict) -> None:
        """Never raises: a failing client must not break the HTTP request that triggered the event."""
        try:
            data = json.dumps(event)
            await asyncio.gather(*(self._send(ws, data) for ws in list(self._conns)))
        except Exception:
            log.exception("broadcast failed")


manager = ConnectionManager()


def get_manager() -> ConnectionManager:
    return manager

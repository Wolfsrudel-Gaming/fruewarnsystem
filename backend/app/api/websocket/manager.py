import asyncio
import logging
from typing import Optional

from fastapi import WebSocket
import orjson

logger = logging.getLogger(__name__)


class ConnectionManager:
    def __init__(self):
        self.active_connections: list[WebSocket] = []
        # Welches Geraet steckt hinter welcher Verbindung — damit ein
        # Widerruf auch eine schon offene Verbindung trennt, statt dass das
        # gesperrte Geraet bis zum naechsten Verbindungsaufbau weiter mithoert.
        self._zugang: dict = {}
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket):
        """Annehmen UND aufnehmen. Nur noch fuer Altaufrufe; der WebSocket-
        Endpunkt nimmt erst an, meldet an und nimmt dann auf."""
        await websocket.accept()
        await self.aufnehmen(websocket)

    async def aufnehmen(self, websocket: WebSocket, zugang=None):
        """In die Verteilerliste — erst ab hier gehen Lagemeldungen raus."""
        async with self._lock:
            self.active_connections.append(websocket)
            self._zugang[id(websocket)] = zugang
        logger.info(f"WebSocket client connected. Total: {len(self.active_connections)}")

    def zugang_setzen(self, websocket: WebSocket, zugang):
        self._zugang[id(websocket)] = zugang

    async def trenne_geraet(self, geraet_id: int) -> int:
        """Alle offenen Verbindungen eines widerrufenen Geraets schliessen."""
        betroffen = []
        async with self._lock:
            for ws in list(self.active_connections):
                z = self._zugang.get(id(ws))
                if z is not None and getattr(z, "geraet_id", None) == geraet_id:
                    betroffen.append(ws)
                    self.active_connections.remove(ws)
                    self._zugang.pop(id(ws), None)
        for ws in betroffen:
            try:
                await ws.close(code=4401)
            except Exception:
                pass
        return len(betroffen)

    async def disconnect(self, websocket: WebSocket):
        async with self._lock:
            if websocket in self.active_connections:
                self.active_connections.remove(websocket)
            self._zugang.pop(id(websocket), None)
        logger.info(f"WebSocket client disconnected. Total: {len(self.active_connections)}")

    async def broadcast(self, message: dict):
        data = orjson.dumps(message).decode()
        disconnected = []
        async with self._lock:
            for connection in self.active_connections:
                try:
                    await connection.send_text(data)
                except Exception:
                    disconnected.append(connection)
            for conn in disconnected:
                self.active_connections.remove(conn)
                self._zugang.pop(id(conn), None)

    async def send_personal(self, websocket: WebSocket, message: dict):
        try:
            data = orjson.dumps(message).decode()
            await websocket.send_text(data)
        except Exception:
            await self.disconnect(websocket)

    @property
    def client_count(self) -> int:
        return len(self.active_connections)


ws_manager = ConnectionManager()

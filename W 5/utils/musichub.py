"""Zyn Music - Stage 5: live-update hub for the dashboard WebSockets.

The pool/manager emit events (bot status, sessions, tracks, queues, settings). The hub fans them out to connected
dashboard clients as SMALL notifications; clients then re-read their normal REST view (so authorization lives in
exactly one place). Scoping:
  * scope "pool"  (bot owner)   : every event, with guild id + bot id.
  * scope "guild" (server admin): only events of THEIR guild; anything about other servers or the shared pool
    arrives as an anonymous "bots_changed" (so availability stays right) and never carries ids, titles or errors.
Never contains tokens (the emitted payloads do not have any). A client that cannot keep up is dropped.
"""
from __future__ import annotations

import asyncio
import logging
import time

log = logging.getLogger("bot.music")

SESSION_EVENTS = {"session_started", "session_ended", "track_started", "queue_updated", "playback_paused", "playback_stopped"}
BOT_EVENTS = {"bot_added", "bot_updated", "bot_removed", "bot_status", "health_changed"}
QUEUE_LIMIT = 100


class Client:
    def __init__(self, ws, scope: str, guild_id: int | None, user_id: int):
        self.ws, self.scope, self.guild_id, self.user_id = ws, scope, guild_id, user_id
        self.queue: asyncio.Queue = asyncio.Queue(maxsize=QUEUE_LIMIT)
        self.task: asyncio.Task | None = None
        self.dropped = False


class MusicHub:
    MAX_TOTAL = 200
    MAX_PER_USER = 4

    def __init__(self, pool):
        self.pool = pool
        self.clients: set[Client] = set()
        self.seq = 0
        pool.subscribe(self._on_event)

    # -- connections ---------------------------------------------------------
    def can_accept(self, user_id: int) -> str | None:
        if len(self.clients) >= self.MAX_TOTAL:
            return "Too many live connections right now."
        if sum(1 for c in self.clients if c.user_id == user_id) >= self.MAX_PER_USER:
            return "Too many live connections open for your account."
        return None

    def add(self, ws, scope: str, guild_id: int | None, user_id: int) -> Client:
        c = Client(ws, scope, guild_id, user_id)
        self.clients.add(c)
        c.task = asyncio.get_running_loop().create_task(self._writer(c))
        return c

    def remove(self, c: Client) -> None:
        self.clients.discard(c)
        if c.task and c.task is not asyncio.current_task():
            c.task.cancel()

    async def close_all(self) -> None:
        for c in list(self.clients):
            self.remove(c)
            try:
                await c.ws.close()
            except Exception:
                pass

    async def _writer(self, c: Client) -> None:
        try:
            while True:
                msg = await c.queue.get()
                await c.ws.send_json(msg)
        except asyncio.CancelledError:
            raise
        except Exception:                 # socket died: forget the client
            self.clients.discard(c)

    # -- fan-out -------------------------------------------------------------
    @staticmethod
    def shape(event: str, payload: dict) -> tuple[dict, str | None, bool]:
        """-> (pool message, guild id it belongs to or None, is it a bot-pool-wide event)."""
        base = {"type": "event", "event": event}
        if event in SESSION_EVENTS:
            gid = str(payload.get("guild_id", ""))
            cur = ((payload.get("queue") or {}).get("current") or {}).get("title")
            return {**base, "guild_id": gid, "bot_id": str(payload.get("bot_id", "")), **({"track": cur} if cur else {})}, gid, False
        if event == "settings_changed":
            return {**base, "guild_id": str(payload.get("guild_id", ""))}, str(payload.get("guild_id", "")), False
        if event in BOT_EVENTS:
            return {**base, "bot_id": str(payload.get("id", "")), **({"status": payload["status"]} if "status" in payload else {})}, None, True
        return {}, None, False

    def _on_event(self, event: str, payload: dict) -> None:
        if not self.clients:
            return
        msg, gid, _pool_wide = self.shape(event, payload)
        if not msg:
            return
        self.seq += 1
        msg = {**msg, "seq": self.seq, "ts": int(time.time())}
        generic = {"type": "event", "event": "bots_changed", "seq": self.seq, "ts": msg["ts"]}
        for c in list(self.clients):
            if c.scope == "pool":
                out = msg
            elif gid is not None and event == "settings_changed":
                out = msg if str(c.guild_id) == gid else None            # other servers' settings are not our business
            elif gid is not None and str(c.guild_id) == gid:
                out = msg                                               # their own server: full (small) notification
            else:
                out = generic                                           # availability may have changed; no details
            if out is None:
                continue
            try:
                c.queue.put_nowait(out)
            except asyncio.QueueFull:
                c.dropped = True
                log.warning("dropping a slow live-dashboard client")
                self.remove(c)
                asyncio.get_running_loop().create_task(self._close(c))

    @staticmethod
    async def _close(c: Client) -> None:
        try:
            await c.ws.close(code=1013)    # "try again later": the client reconnects and resyncs
        except Exception:
            pass

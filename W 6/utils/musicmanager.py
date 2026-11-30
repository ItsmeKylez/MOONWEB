"""Zyn Music - Stage 2: session manager (bot assignment, queues, playback control).

Discord-free: talks to an `AudioBackend`. Every public control method takes the guild id and refuses to touch a
session that belongs to another guild (multi-server isolation).
Idle modes (24/7, autoplay, idle timeout) are Stage 3: here a session whose queue ran dry just stays open until
/music stop (or the bot goes offline / loses voice).
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from dataclasses import dataclass, field

from utils.musicbackend import AudioBackend, BackendError
from utils.musicpool import MusicPool
from utils.musicqueue import MusicQueue, Track

log = logging.getLogger("bot.music")
ADVANCE_EVENTS = {"finished", "loadFailed"}   # backend track-end reasons that move to the next track


@dataclass
class Session:
    id: int
    guild_id: int
    channel_id: int
    bot_id: int
    started_by: int
    volume: int
    queue: MusicQueue = field(default_factory=MusicQueue)
    playing: bool = False
    paused: bool = False
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    last_track: Track | None = None
    history: deque = field(default_factory=lambda: deque(maxlen=20))   # recent uris (autoplay avoids repeats)
    idle_task: asyncio.Task | None = None
    idle_reason: str = ""          # "idle" (nothing playing) | "alone" (no humans in the channel) | ""
    alone: bool = False
    last_error: str = ""          # most recent track failure (shown on the dashboard feed)


class MusicManager:
    def __init__(self, pool: MusicPool, backend: AudioBackend):
        self.pool, self.backend = pool, backend
        self.sessions: dict[int, Session] = {}
        self._alloc = asyncio.Lock()
        self._last_used: dict[int, float] = {}
        backend.on_track_end = self.on_track_end
        backend.on_voice_lost = self.on_voice_lost
        backend.on_track_error = self.on_track_error
        backend.on_channel_empty = self.on_channel_empty
        self.gate = None                  # set by HealthMonitor: () -> refusal message | None
        self.timer_scale = 1.0            # tests shrink this; production keeps real seconds
        self._bg: set[asyncio.Task] = set()
        pool.subscribe(self._on_pool_event)

    # -- lookup / isolation --------------------------------------------------
    async def recover(self) -> int:
        """After a restart nothing is really connected: close sessions left 'active' in the DB."""
        n = await self.pool.db.fetchval("SELECT COUNT(*) FROM music_sessions WHERE status='active'", default=0)
        await self.pool.db.execute(
            "UPDATE music_sessions SET status='ended', ended_at=? WHERE status='active'", (int(time.time()),))
        return n

    def find(self, guild_id: int, channel_id: int) -> Session | None:
        return next((s for s in self.sessions.values()
                     if s.guild_id == guild_id and s.channel_id == channel_id), None)

    def for_guild(self, guild_id: int) -> list[Session]:
        return [s for s in self.sessions.values() if s.guild_id == guild_id]

    def get(self, session_id: int, guild_id: int) -> tuple[Session | None, str | None]:
        s = self.sessions.get(session_id)
        if s is None:
            return None, "That music session does not exist."
        if s.guild_id != guild_id:
            return None, "That music session belongs to another server."
        return s, None

    # -- assignment ----------------------------------------------------------
    async def acquire(self, guild_id: int, channel_id: int, requested_by: int = 0,
                      bot_id: int | None = None) -> tuple[Session | None, str | None]:
        """Existing session of this voice channel, or claim + connect a free music bot (auto or manual)."""
        async with self._alloc:
            existing = self.find(guild_id, channel_id)
            if existing:
                return existing, None
            refusal = self.gate() if self.gate else None
            if refusal:
                return None, refusal
            bots = await self.pool.list_bots()
            if not bots:
                return None, "No music bots are configured yet."
            if bot_id:  # manual assignment (the caller already checked admin rights)
                b = next((x for x in bots if x["id"] == bot_id), None)
                if not b:
                    return None, "That music bot does not exist."
                err = {"disabled": "That music bot is disabled.", "offline": "That music bot is offline.",
                       "occupied": "That music bot is busy in another voice channel."}.get(b["availability"])
                if err:
                    return None, err
                if not self.backend.usable(b["id"]):
                    return None, "That music bot's audio server is unavailable right now."
                if not self.backend.in_guild(b["id"], guild_id):
                    return None, f"{b['name']} is not in this server. Invite: {self.pool.invite_url(b['discord_id'])}"
                candidates = [b]
            else:
                if not any(x["enabled"] for x in bots):
                    return None, "All music bots are disabled."
                online = [x for x in bots if x["enabled"] and x["status"] == "online"]
                if not online:
                    return None, "All music bots are offline."
                free = [x for x in online if x["availability"] == "available" and self.backend.usable(x["id"])]
                if not free:
                    return None, f"All {len(online)} online music bot(s) are busy right now."
                candidates = [x for x in free if self.backend.in_guild(x["id"], guild_id)]
                if not candidates:
                    links = ", ".join(f"{x['name']}: {self.pool.invite_url(x['discord_id'])}" for x in free[:3])
                    return None, f"No free music bot is in this server. Invite one: {links}"
                pref = (await self.pool.get_settings(guild_id))["preferred_bot_id"]
                candidates.sort(key=lambda x: (x["id"] != pref, self._last_used.get(x["id"], 0), x["id"]))
            cap = await self.pool.capacity()
            if cap["active_sessions"] >= cap["max_active"]:
                return None, f"Music capacity reached ({cap['max_active']} sessions at once). Try again later."

            volume = (await self.pool.get_settings(guild_id))["default_volume"]
            last_err = "unknown error"
            for b in candidates:
                try:
                    sid = await self.pool.db.execute(
                        "INSERT INTO music_sessions (guild_id, voice_channel_id, bot_id, requested_by, started_at)"
                        " VALUES (?,?,?,?,?)", (guild_id, channel_id, b["id"], requested_by, int(time.time())))
                except Exception:       # unique index: someone else claimed this bot / channel first
                    continue
                try:
                    await self.backend.connect(b["id"], guild_id, channel_id)
                except BackendError as exc:
                    last_err = str(exc)
                    await self._end_row(sid)
                    await self.pool.record_event(b["id"], "error", f"connect failed: {last_err}", guild_id)
                    continue
                s = Session(sid, guild_id, channel_id, b["id"], requested_by, volume)
                self.sessions[sid] = s
                self._last_used[b["id"]] = time.time()
                if (await self.pool.get_settings(guild_id))["always_on"]:      # 24/7: rejoin this channel after restarts
                    await self.pool.db.set("music_config", guild_id, always_channel_id=channel_id)
                await self.pool.record_event(b["id"], "session_started", f"channel {channel_id}", guild_id)
                self.pool._emit("session_started", self.public(s))
                return s, None
            return None, f"Could not connect a music bot: {last_err}"

    # -- playback ------------------------------------------------------------
    async def play(self, guild_id: int, channel_id: int, user_id: int, query: str,
                   bot_id: int | None = None) -> tuple[dict | None, str | None]:
        query = (query or "").strip()
        if not query or len(query) > 300:
            return None, "Give me a song name or link (max 300 characters)."
        refusal = self.gate() if self.gate else None
        if refusal:
            return None, refusal
        existing = self.find(guild_id, channel_id)
        if bot_id and existing and existing.bot_id != bot_id:
            return None, "This voice channel already has a different music bot."
        try:
            tracks = await self.backend.search(query, user_id)
        except BackendError as exc:
            return None, str(exc)
        if not tracks:
            return None, "Nothing found for that search."
        session, err = await self.acquire(guild_id, channel_id, user_id, bot_id)
        if err:
            return None, err
        async with session.lock:
            added, dropped = session.queue.add(tracks)
            started = False
            if session.queue.current is None and not session.playing:
                started = await self._advance(session)
            failed = not started and not session.playing
        if failed:
            if existing is None:   # we just claimed this bot for nothing: give it back
                await self.end_session(session.id, guild_id, "nothing playable")
            else:
                await self._settle(session)
            return None, "I could not play that track."
        self.pool._emit("queue_updated", self.public(session))
        return {"session_id": session.id, "bot_id": session.bot_id, "added": added, "dropped": dropped,
                "started": started, "first": tracks[0].public()}, None

    async def _advance(self, session: Session) -> bool:
        """Start the next track. Caller holds session.lock."""
        for _ in range(5):
            track = session.queue.next()
            if track is None:
                session.playing = False
                self.pool._emit("playback_stopped", self.public(session))
                return False
            try:
                await self.backend.play(session.bot_id, session.guild_id, track, session.volume)
            except BackendError as exc:
                await self.pool.record_event(session.bot_id, "error", f"play failed: {exc}", session.guild_id)
                session.queue.current = None
                continue
            session.playing, session.paused = True, False
            session.last_track = track
            session.history.append(track.uri)
            self._disarm(session)
            self.pool._emit("track_started", self.public(session))
            return True
        session.playing = False
        return False

    async def skip(self, session_id: int, guild_id: int) -> tuple[bool, str | None]:
        s, err = self.get(session_id, guild_id)
        if err:
            return False, err
        async with s.lock:
            if s.queue.current is None:
                return False, "Nothing is playing."
            s.queue.loop = "off" if s.queue.loop == "track" else s.queue.loop
            if not await self._advance(s):
                await self.backend.stop(s.bot_id, s.guild_id)
        await self._settle(s)
        self.pool._emit("queue_updated", self.public(s))
        return True, None

    async def pause(self, session_id: int, guild_id: int, paused: bool) -> tuple[bool, str | None]:
        s, err = self.get(session_id, guild_id)
        if err:
            return False, err
        if s.queue.current is None:
            return False, "Nothing is playing."
        await self.backend.pause(s.bot_id, s.guild_id, paused)
        s.paused = paused
        self.pool._emit("track_started" if not paused else "playback_paused", self.public(s))
        return True, None

    async def set_volume(self, session_id: int, guild_id: int, volume: int) -> tuple[bool, str | None]:
        s, err = self.get(session_id, guild_id)
        if err:
            return False, err
        if isinstance(volume, bool) or not isinstance(volume, int) or not 0 <= volume <= 100:
            return False, "Volume must be a whole number from 0 to 100."
        await self.backend.set_volume(s.bot_id, s.guild_id, volume)
        s.volume = volume
        self.pool._emit("queue_updated", self.public(s))
        return True, None

    async def stop(self, session_id: int, guild_id: int) -> tuple[bool, str | None]:
        """Stop playback and clear the queue. Leaves the voice channel unless the server is in a 24/7 mode."""
        s, err = self.get(session_id, guild_id)
        if err:
            return False, err
        stay = bool((await self.pool.get_settings(guild_id))["always_on"])
        if not stay:
            await self.end_session(session_id, guild_id, "stopped by user")
            return True, None
        async with s.lock:
            s.queue.clear(); s.queue.current = None; s.playing = s.paused = False
            await self.backend.stop(s.bot_id, s.guild_id)
        self.pool._emit("playback_stopped", self.public(s))
        await self._on_idle(s, allow_autoplay=False)     # an explicit stop must not trigger autoplay
        return True, None

    async def end_session(self, session_id: int, guild_id: int | None = None, reason: str = "") -> str | None:
        """Release the bot. With guild_id given, only that guild's session may be ended."""
        s = self.sessions.get(session_id)
        if s is None:
            return "That music session does not exist."
        if guild_id is not None and s.guild_id != guild_id:
            return "That music session belongs to another server."
        self.sessions.pop(session_id, None)
        self._disarm(s)
        for call in (self.backend.stop, self.backend.disconnect):
            try:
                await call(s.bot_id, s.guild_id)
            except Exception:
                pass
        await self._end_row(session_id)
        await self.pool.record_event(s.bot_id, "session_ended", reason, s.guild_id)
        self.pool._emit("session_ended", {"id": session_id, "guild_id": str(s.guild_id), "bot_id": s.bot_id,
                                          "reason": reason})
        return None

    async def _end_row(self, sid: int) -> None:
        await self.pool.db.execute(
            "UPDATE music_sessions SET status='ended', ended_at=? WHERE id=? AND status='active'",
            (int(time.time()), sid))

    # -- backend callbacks ---------------------------------------------------
    def _by_bot(self, bot_id: int, guild_id: int) -> Session | None:
        return next((s for s in self.sessions.values() if s.bot_id == bot_id and s.guild_id == guild_id), None)

    async def on_track_end(self, bot_id: int, guild_id: int, reason: str) -> None:
        s = self._by_bot(bot_id, guild_id)
        if s is None or reason not in ADVANCE_EVENTS:   # 'stopped' / 'replaced' come from our own calls
            return
        async with s.lock:
            await self._advance(s)
        await self._settle(s)
        self.pool._emit("queue_updated", self.public(s))

    async def on_track_error(self, bot_id: int, guild_id: int, reason: str) -> None:
        """A track failed to stream (the backend then reports 'loadFailed' and on_track_end skips ahead)."""
        s = self._by_bot(bot_id, guild_id)
        if s is not None:
            s.last_error = reason[:200]
        await self.pool.record_event(bot_id, "error", f"track failed: {reason}", guild_id)

    async def on_voice_lost(self, bot_id: int, guild_id: int) -> None:
        s = self._by_bot(bot_id, guild_id)
        if s:
            await self.end_session(s.id, None, "voice connection lost")

    async def end_all(self, reason: str) -> int:
        n = 0
        for s in list(self.sessions.values()):
            if await self.end_session(s.id, None, reason) is None:
                n += 1
        return n

    async def handle_bot_offline(self, bot_id: int, error: str | None = None) -> None:
        for s in [x for x in self.sessions.values() if x.bot_id == bot_id]:
            await self.end_session(s.id, None, "music bot went offline")
        await self.pool.set_status(bot_id, "error" if error else "offline", error)


    # -- idle behaviour (Stage 3) ----------------------------------------------
    # A always: stay.  B always+autoplay: stay, queue a related track when the queue runs dry.
    # C timeout: leave idle_timeout s after playback ends.  D automatic: like C, and also leave idle_timeout s after
    # the last human left the voice channel (even mid-song).  Settings are read live, so changes apply at once.
    def _spawn(self, coro) -> None:
        async def safe():
            try:
                await coro
            except Exception:
                log.exception("music background task failed")
        t = asyncio.get_running_loop().create_task(safe())
        self._bg.add(t)
        t.add_done_callback(self._bg.discard)

    def _on_pool_event(self, event: str, payload: dict) -> None:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return
        if event == "settings_changed":
            self._spawn(self.refresh_guild(int(payload["guild_id"])))
        elif event == "bot_status" and payload.get("status") == "online":
            self._spawn(self.restore_247())

    @staticmethod
    def _is_idle(s: Session) -> bool:
        return not s.playing and s.queue.current is None and not len(s.queue)

    def _disarm(self, s: Session) -> None:
        t, s.idle_task, s.idle_reason = s.idle_task, None, ""
        if t and t is not asyncio.current_task():
            t.cancel()

    def _arm(self, s: Session, reason: str, seconds: int) -> None:
        self._disarm(s)
        s.idle_reason = reason
        s.idle_task = asyncio.get_running_loop().create_task(self._timer(s.id, reason, seconds))

    async def _timer(self, sid: int, reason: str, seconds: int) -> None:
        await asyncio.sleep(seconds * self.timer_scale)
        s = self.sessions.get(sid)
        if s is None:
            return
        cfg = await self.pool.get_settings(s.guild_id)
        if cfg["always_on"]:
            return
        if reason == "idle" and not self._is_idle(s):
            return
        if reason == "alone" and not (s.alone and cfg["idle_mode"] == "automatic"):
            return
        await self.end_session(sid, None, "idle timeout" if reason == "idle" else "alone in voice channel")

    async def _settle(self, s: Session) -> None:
        """After an advance (call it OUTSIDE s.lock): if nothing is playing, apply the idle policy."""
        if s.id in self.sessions and self._is_idle(s):
            await self._on_idle(s)

    async def _on_idle(self, s: Session, allow_autoplay: bool = True) -> None:
        cfg = await self.pool.get_settings(s.guild_id)
        mode = cfg["idle_mode"]
        if mode == "always_autoplay" and allow_autoplay and s.last_track and await self._autoplay(s):
            return
        if mode in ("always", "always_autoplay"):
            self._disarm(s)
            self.pool._emit("queue_updated", self.public(s))
            return
        self._arm(s, "idle", cfg["idle_timeout"])
        self.pool._emit("queue_updated", self.public(s))

    async def _autoplay(self, s: Session) -> bool:
        try:
            track = await self.backend.recommend(s.last_track, set(s.history))
        except BackendError as exc:
            await self.pool.record_event(s.bot_id, "error", f"autoplay failed: {exc}", s.guild_id)
            return False
        if track is None:
            return False
        track.requester_id = 0
        async with s.lock:
            if s.playing or s.queue.current is not None or len(s.queue):
                return True                      # someone queued something while we searched
            s.queue.add([track])
            started = await self._advance(s)
        if started:
            await self.pool.record_event(s.bot_id, "autoplay", track.title, s.guild_id)
            self.pool._emit("queue_updated", self.public(s))
        return started

    async def on_channel_empty(self, bot_id: int, guild_id: int, empty: bool) -> None:
        s = self._by_bot(bot_id, guild_id)
        if s is None:
            return
        s.alone = empty
        cfg = await self.pool.get_settings(guild_id)
        if empty and cfg["idle_mode"] == "automatic" and s.idle_task is None:
            self._arm(s, "alone", cfg["idle_timeout"])
        elif not empty and s.idle_reason == "alone":
            self._disarm(s)
            if self._is_idle(s):
                await self._on_idle(s, allow_autoplay=False)

    async def refresh_guild(self, guild_id: int) -> None:
        """Apply the server's current idle settings to its live sessions (called when settings change)."""
        cfg = await self.pool.get_settings(guild_id)
        sessions = self.for_guild(guild_id)
        if cfg["always_on"] and sessions and not cfg["always_channel_id"]:
            home = max(sessions, key=lambda x: x.id)
            await self.pool.db.set("music_config", guild_id, always_channel_id=home.channel_id)
        for s in sessions:
            if self._is_idle(s):
                await self._on_idle(s)
            elif s.idle_reason == "alone" and cfg["idle_mode"] != "automatic":
                self._disarm(s)
            elif cfg["idle_mode"] == "automatic" and s.alone and s.idle_task is None:
                self._arm(s, "alone", cfg["idle_timeout"])

    async def restore_247(self) -> int:
        """Rejoin the home voice channel of every 24/7 server (after a restart or when a bot comes back online)."""
        rows = await self.pool.db.fetchall(
            "SELECT guild_id, always_channel_id FROM music_config WHERE always_on=1 AND always_channel_id>0")
        n = 0
        for r in rows:
            if self.find(r["guild_id"], r["always_channel_id"]):
                continue
            s, _err = await self.acquire(r["guild_id"], r["always_channel_id"], 0)
            if s:
                n += 1
        return n

    # -- views ---------------------------------------------------------------
    def public(self, s: Session) -> dict:
        return {"id": s.id, "guild_id": str(s.guild_id), "voice_channel_id": str(s.channel_id), "bot_id": s.bot_id,
                "playing": s.playing, "paused": s.paused, "idle": s.idle_reason or None, "volume": s.volume, "queue": s.queue.snapshot()}

    def snapshot(self) -> list[dict]:
        return [self.public(s) for s in self.sessions.values()]

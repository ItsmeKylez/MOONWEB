"""Zyn Music - Stage 2: runs one discord.py client per pooled music bot + the Lavalink audio backend.

NOT TESTED against live Discord / Lavalink (needs real tokens, a Lavalink v4 server and `wavelink` 3.x).
The manager (utils/musicmanager.py) only sees the `AudioBackend` interface, so everything Discord-specific is here.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import time

import discord

from utils.musicbackend import AudioBackend, BackendError, explain_load_failure
from utils.musicqueue import Track

try:
    import wavelink
except ImportError:  # optional until music is switched on
    wavelink = None

log = logging.getLogger("bot.music")


def summarize_stats(name: str, ok: bool, latency_ms: int | None, data: dict | None, error: str | None = None) -> dict:
    """Lavalink v4 /v4/stats JSON -> the small dict the dashboard shows."""
    d = data or {}
    mem, cpu = d.get("memory") or {}, d.get("cpu") or {}
    alloc = mem.get("allocated") or 0
    return {"name": name, "ok": bool(ok), "latency_ms": latency_ms, "players": d.get("players"),
            "playing": d.get("playingPlayers"),
            "cpu_pct": round((cpu.get("systemLoad") or 0) * 100) if cpu else None,
            "mem_pct": round(mem.get("used", 0) / alloc * 100) if alloc else None, "error": error}


class MusicRunner(AudioBackend):
    def __init__(self, pool, nodes: list[tuple[str, str]]):
        """nodes: [(lavalink uri, password), ...]. Several nodes spread the music bots over several audio servers."""
        self.pool, self.nodes_cfg = pool, list(nodes)
        self.assign: dict[int, int] = {}          # bot_id -> index in nodes_cfg
        self._node_ok: dict[int, bool] = {}       # last health result per node index
        self._closing = False
        self.manager = None                      # set by the cog
        self.clients: dict[int, discord.Client] = {}
        self.tasks: dict[int, asyncio.Task] = {}
        self.nodes: dict[int, object] = {}
        pool.subscribe(self._on_pool_event)

    # -- lifecycle -----------------------------------------------------------
    @property
    def available(self) -> bool:
        return wavelink is not None and bool(self.nodes_cfg)

    def _pick_node(self) -> int:
        """Least-loaded audio node (fewest bots assigned among the running ones)."""
        load = {i: 0 for i in range(len(self.nodes_cfg))}
        for bot_id, idx in self.assign.items():
            if bot_id in self.clients and idx in load:
                load[idx] += 1
        return min(load, key=lambda i: (load[i], i))

    async def start_all(self) -> None:
        await self.fill_capacity()

    async def fill_capacity(self, exclude: frozenset = frozenset()) -> int:
        """Start enabled bots (lowest id first) until the host limit is reached; the rest wait offline."""
        started = 0
        if self._closing:
            return 0
        bots = [b for b in await self.pool.list_bots() if b["enabled"] and b["id"] not in self.clients and b["id"] not in exclude]
        for b in bots:
            if len(self.clients) >= self.pool.max_active:
                break
            await self.start(b["id"]); started += 1
        waiting = [b for b in await self.pool.list_bots() if b["enabled"] and b["id"] not in self.clients]
        if waiting:
            log.warning("%d enabled music bot(s) are waiting: MUSIC_MAX_ACTIVE_BOTS=%d is reached", len(waiting), self.pool.max_active)
        return started

    async def start(self, bot_id: int) -> None:
        if bot_id in self.clients or not self.available:
            return
        if len(self.clients) >= self.pool.max_active:     # never run more bots than this host is configured for
            await self.pool.record_event(bot_id, "capacity", f"not started: host limit of {self.pool.max_active} running bots reached")
            return
        try:
            token = await self.pool.get_token(bot_id)
        except Exception as exc:
            await self.pool.set_status(bot_id, "error", f"cannot read token: {exc}")
            return
        await self._launch(bot_id, token)

    async def _launch(self, bot_id: int, token: str) -> None:
        self.assign[bot_id] = self._pick_node()
        client = discord.Client(intents=discord.Intents(guilds=True, voice_states=True))
        self.clients[bot_id] = client
        await self.pool.set_status(bot_id, "connecting")

        @client.event
        async def on_ready():
            if bot_id not in self.nodes:
                uri, pw = self.nodes_cfg[self.assign.get(bot_id, 0)]
                node = wavelink.Node(identifier=f"zyn-{bot_id}", uri=uri, password=pw, client=client)
                self.nodes[bot_id] = node
                await wavelink.Pool.connect(nodes=[node], client=client)
            await self.pool.set_status(bot_id, "online")

        @client.event
        async def on_resumed():
            await self.pool.set_status(bot_id, "online")

        @client.event
        async def on_wavelink_track_end(payload):
            if self.on_track_end:
                await self.on_track_end(bot_id, payload.player.guild.id, str(payload.reason))

        @client.event
        async def on_wavelink_track_exception(payload):
            exc = getattr(payload, "exception", None) or {}
            raw = f"{exc.get('message', '')} {exc.get('cause', '')}" if isinstance(exc, dict) else str(exc)
            reason = explain_load_failure(raw)
            title = getattr(getattr(payload, "track", None), "title", "?")
            log.warning("track failed on bot %s: %s (%s)", bot_id, reason, title)   # one line, not the whole stack trace
            if self.on_track_error:
                await self.on_track_error(bot_id, payload.player.guild.id, f"{title}: {reason}")

        @client.event
        async def on_voice_state_update(member, before, after):
            if client.user and member.id == client.user.id:
                if before.channel and not after.channel and self.on_voice_lost:
                    await self.on_voice_lost(bot_id, member.guild.id)
                return
            vc = member.guild.voice_client
            ch = getattr(vc, "channel", None)
            if ch is not None and self.on_channel_empty and ch in (before.channel, after.channel):
                # voice_states works without the members intent; other pooled music bots do not count as listeners
                mine = {c.user.id for c in self.clients.values() if c.user}
                humans = sum(1 for uid in ch.voice_states if uid not in mine)
                await self.on_channel_empty(bot_id, member.guild.id, humans == 0)

        self.tasks[bot_id] = asyncio.create_task(self._run(bot_id, client, token))

    async def _run(self, bot_id: int, client: discord.Client, token: str) -> None:
        try:
            await client.start(token)
        except discord.LoginFailure:
            await self._dead(bot_id, "Invalid token (reset it in the Developer Portal and update it)")
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            await self._dead(bot_id, f"{type(exc).__name__}: {exc}")

    async def _dead(self, bot_id: int, error: str | None) -> None:
        self.clients.pop(bot_id, None); self.nodes.pop(bot_id, None); self.tasks.pop(bot_id, None); self.assign.pop(bot_id, None)
        if self.manager:
            await self.manager.handle_bot_offline(bot_id, error)

    async def shutdown_bot(self, bot_id: int) -> None:
        client, task = self.clients.pop(bot_id, None), self.tasks.pop(bot_id, None)
        self.nodes.pop(bot_id, None); self.assign.pop(bot_id, None)
        if self.manager:
            await self.manager.handle_bot_offline(bot_id)
        if client:
            try:
                await client.close()
            except Exception:
                pass
        if task:
            task.cancel()
        if client:                                     # a slot was freed: let a waiting bot take it
            await self.fill_capacity(frozenset({bot_id}))

    async def shutdown(self) -> None:
        self._closing = True
        for bot_id in list(self.clients):
            await self.shutdown_bot(bot_id)

    def _on_pool_event(self, event: str, payload: dict) -> None:
        """Add / enable / disable / remove in the dashboard or commands start or stop the matching client."""
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        if event == "bot_removed":
            loop.create_task(self.shutdown_bot(payload["id"]))
        elif event in ("bot_added", "bot_updated"):
            bot_id = payload["id"]
            if payload.get("enabled"):
                loop.create_task(self.start(bot_id))
            else:
                loop.create_task(self.shutdown_bot(bot_id))

    # -- AudioBackend --------------------------------------------------------
    def _client(self, bot_id: int) -> discord.Client:
        c = self.clients.get(bot_id)
        if c is None:
            raise BackendError("That music bot is not running.")
        return c

    def _player(self, bot_id: int, guild_id: int):
        g = self._client(bot_id).get_guild(guild_id)
        p = g.voice_client if g else None
        if p is None:
            raise BackendError("The music bot is not connected to voice.")
        return p

    def in_guild(self, bot_id: int, guild_id: int) -> bool:
        c = self.clients.get(bot_id)
        return bool(c and c.get_guild(guild_id))

    async def _find(self, query: str, is_url: bool):
        """Search helper. YouTube currently refuses playback from datacenter IPs ("requires login"), so by default
        plain-text searches go to SoundCloud, and a YouTube link is resolved to its title and replayed from SoundCloud.
        Set MUSIC_SEARCH_SOURCE=youtube (and MUSIC_YOUTUBE_PLAYBACK=1) once YouTube playback works again."""
        sc = wavelink.TrackSource.SoundCloud
        if os.getenv("MUSIC_YOUTUBE_PLAYBACK", "0") == "1":
            if is_url or os.getenv("MUSIC_SEARCH_SOURCE", "soundcloud").lower() != "soundcloud":
                return await wavelink.Playable.search(query)
            return await wavelink.Playable.search(query, source=sc)
        if not is_url:
            return await wavelink.Playable.search(query, source=sc)
        if re.search(r"(?:youtube\.com|youtu\.be)/", query):
            info = await wavelink.Playable.search(query)          # metadata still loads; only streaming is blocked
            first = (list(info)[0] if info else None)
            if first is None:
                return []
            res = await wavelink.Playable.search(f"{first.author or ''} {first.title}".strip(), source=sc)
            return [res[0]] if res else []                       # a link means one track, not a result list
        return await wavelink.Playable.search(query)

    async def search(self, query: str, requester_id: int = 0) -> list[Track]:
        if wavelink is None:
            raise BackendError("Music is not available (wavelink is not installed).")
        if not self.nodes:
            raise BackendError("No music bot is online yet. Add a music bot token in the dashboard (Music page) and enable it.")
        is_url = query.startswith(("http://", "https://"))
        try:
            found = await self._find(query, is_url)
        except Exception as exc:
            log.warning("music search failed (%s): %r", type(exc).__name__, exc)
            reason = explain_load_failure(str(exc))
            if type(exc).__name__ == "LavalinkLoadException":
                raise BackendError(f"Search failed: {reason}. Try again in a moment or paste a SoundCloud link.") from exc
            raise BackendError("The audio server could not search right now.") from exc
        if not found:
            return []
        items = list(found) if (isinstance(found, wavelink.Playlist) or is_url) else [found[0]]
        return [Track(title=t.title, uri=t.uri or "", length_ms=t.length, requester_id=requester_id,
                      encoded=t, author=t.author or "") for t in items]

    async def connect(self, bot_id: int, guild_id: int, channel_id: int) -> None:
        client = self._client(bot_id)
        guild = client.get_guild(guild_id)
        channel = guild.get_channel(channel_id) if guild else None
        node = self.nodes.get(bot_id)
        if channel is None or node is None:
            raise BackendError("The music bot cannot see that voice channel.")
        perms = channel.permissions_for(guild.me)
        if not (perms.connect and perms.speak):
            raise BackendError(f"{client.user} needs Connect and Speak in that voice channel.")
        try:
            await channel.connect(cls=lambda c, ch: wavelink.Player(c, ch, nodes=[node]), self_deaf=True)
        except Exception as exc:
            log.warning("voice connect failed (%s): %r", type(exc).__name__, exc)
            raise BackendError(f"Could not join the voice channel ({type(exc).__name__}).") from exc

    async def play(self, bot_id: int, guild_id: int, track: Track, volume: int) -> None:
        try:
            await self._player(bot_id, guild_id).play(track.encoded, volume=volume)
        except BackendError:
            raise
        except Exception as exc:
            log.warning("playback failed (%s): %r", type(exc).__name__, exc)
            raise BackendError(f"Playback failed ({type(exc).__name__}).") from exc

    async def stop(self, bot_id: int, guild_id: int) -> None:       # AudioBackend.stop
        await self._player(bot_id, guild_id).stop()

    async def pause(self, bot_id: int, guild_id: int, paused: bool) -> None:
        await self._player(bot_id, guild_id).pause(paused)

    async def set_volume(self, bot_id: int, guild_id: int, volume: int) -> None:
        await self._player(bot_id, guild_id).set_volume(volume)

    async def disconnect(self, bot_id: int, guild_id: int) -> None:
        await self._player(bot_id, guild_id).disconnect()

    async def recommend(self, track: Track, exclude: set[str]) -> Track | None:
        """Autoplay: a related track that was not played recently (YouTube mix when possible, else a search)."""
        if wavelink is None:
            return None
        import re
        m = re.search(r"(?:v=|youtu\.be/)([\w-]{11})", track.uri or "")
        queries = ([f"https://www.youtube.com/watch?v={m.group(1)}&list=RD{m.group(1)}"] if m else []) + \
                  [f"{track.author} {track.title}".strip()]
        for q in queries:
            try:
                found = await wavelink.Playable.search(q)
            except Exception:
                continue
            for t in (list(found) if found else []):
                if t.uri and t.uri not in exclude and t.title != track.title:
                    return Track(title=t.title, uri=t.uri, length_ms=t.length, encoded=t, author=t.author or "")
        return None

    # -- health (Stage 6) ----------------------------------------------------------
    async def node_health(self) -> list[dict]:
        """Ask every Lavalink node for /v4/stats (independent of any bot being online)."""
        import aiohttp
        out = []
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=5)) as http:
            for i, (uri, pw) in enumerate(self.nodes_cfg):
                name = f"node {i + 1}" if len(self.nodes_cfg) > 1 else "audio server"
                t0 = time.monotonic()
                try:
                    async with http.get(uri.rstrip("/") + "/v4/stats", headers={"Authorization": pw}) as r:
                        if r.status != 200:
                            out.append(summarize_stats(name, False, None, None, f"HTTP {r.status}"))
                        else:
                            out.append(summarize_stats(name, True, int((time.monotonic() - t0) * 1000), await r.json()))
                except Exception as exc:
                    out.append(summarize_stats(name, False, None, None, type(exc).__name__))
                self._node_ok[i] = out[-1]["ok"]
        return out

    def usable(self, bot_id: int) -> bool:
        return self._node_ok.get(self.assign.get(bot_id, 0), True)

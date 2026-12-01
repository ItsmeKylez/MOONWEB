"""Zyn Music - Stage 2: audio backend interface.

The manager only talks to `AudioBackend`. `LavalinkBackend` (utils/musiclavalink.py) is the real one;
tests use a fake. Everything is keyed by (bot_id, guild_id): one voice connection per bot per guild.
"""
from __future__ import annotations

import os
from typing import Awaitable, Callable

from utils.musicqueue import Track


def lavalink_nodes() -> list[tuple[str, str]]:
    """LAVALINK_NODES="uri|password,uri|password" (several audio servers) or the single LAVALINK_URI + LAVALINK_PASSWORD."""
    raw = os.getenv("LAVALINK_NODES", "").strip()
    if raw:
        out = []
        for part in raw.split(","):
            uri, _, pw = part.strip().partition("|")
            if uri:
                out.append((uri.strip(), pw.strip() or "youshallnotpass"))
        return out
    uri = os.getenv("LAVALINK_URI", "").strip()
    return [(uri, os.getenv("LAVALINK_PASSWORD", "youshallnotpass"))] if uri else []


class BackendError(Exception):
    """Connect / play failed; the message is safe to show to users."""


def explain_load_failure(text: str) -> str:
    """Turn a raw Lavalink/YouTube error into one short, user-safe sentence (the raw text can be a 40-line stack trace)."""
    t = (text or "").lower()
    if "requires login" in t or "sign in" in t or "not a bot" in t:
        return "YouTube is blocking this server right now (login required)"
    if "all clients failed" in t:
        return "YouTube refused every client for this track"
    if "unavailable" in t or "private" in t:
        return "that track is unavailable or private"
    if "age" in t and "restrict" in t:
        return "that track is age-restricted"
    if "something went wrong while looking up" in t:
        return "the audio server could not load that source"
    return "the audio server could not play that track"


class AudioBackend:
    # set by the manager:
    on_track_error: Callable[[int, int, str], Awaitable[None]] | None = None  # (bot_id, guild_id, short reason)
    on_track_end: Callable[[int, int, str], Awaitable[None]] | None = None   # (bot_id, guild_id, reason)
    on_voice_lost: Callable[[int, int], Awaitable[None]] | None = None       # (bot_id, guild_id)
    on_channel_empty: Callable[[int, int, bool], Awaitable[None]] | None = None  # (bot_id, guild_id, no humans left?)

    async def search(self, query: str, requester_id: int = 0) -> list[Track]: raise NotImplementedError
    def in_guild(self, bot_id: int, guild_id: int) -> bool: raise NotImplementedError
    async def connect(self, bot_id: int, guild_id: int, channel_id: int) -> None: raise NotImplementedError
    async def play(self, bot_id: int, guild_id: int, track: Track, volume: int) -> None: raise NotImplementedError
    async def stop(self, bot_id: int, guild_id: int) -> None: raise NotImplementedError
    async def pause(self, bot_id: int, guild_id: int, paused: bool) -> None: raise NotImplementedError
    async def set_volume(self, bot_id: int, guild_id: int, volume: int) -> None: raise NotImplementedError
    async def disconnect(self, bot_id: int, guild_id: int) -> None: raise NotImplementedError
    async def recommend(self, track: Track, exclude: set[str]) -> Track | None: raise NotImplementedError   # autoplay
    async def node_health(self) -> list[dict] | None:
        """One dict per audio node: {name, ok, latency_ms, players, cpu_pct, mem_pct, error}. None = cannot tell."""
        return None
    def usable(self, bot_id: int) -> bool:
        """False when the audio node this bot depends on is known to be unhealthy."""
        return True

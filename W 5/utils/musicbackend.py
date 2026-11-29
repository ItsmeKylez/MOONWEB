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


class AudioBackend:
    # set by the manager:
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

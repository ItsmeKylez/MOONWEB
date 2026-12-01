"""Extended event tracking (Stage 4B / Feature 01).

Adds events that cogs/logs.py does not cover. Each one is sent to an
ALREADY existing log category (messages / members / server / voice / moderation /
security), so it respects the channels the admin already configured; if the
category has no channel, nothing is sent. Each event can be enabled or
disabled per server with /events. The comparison logic lives here as
pure functions so it can be tested without Discord.
"""

from __future__ import annotations

import logging
import time

import discord

import config
from . import embeds, helpers

log = logging.getLogger("bot.eventtrack")

# key -> (description, log category, enabled by default)
EVENTS: dict[str, tuple[str, str, bool]] = {
    "thread_update":   ("Threads renamed, archived, locked or with slowmode changed", "canales", True),
    "thread_member":   ("Members joining or leaving a thread (high volume)", "servidor", False),
    "stage":           ("Stage started, edited or ended", "voz", True),
    "scheduled_event": ("Scheduled events created, edited or deleted", "ajustes_servidor", True),
    "automod_rule":    ("AutoMod rules created, edited or deleted", "ajustes_servidor", True),
    "automod_action":  ("Actions taken by Discord's AutoMod", "automod", True),
    "reaction_clear":  ("Reactions bulk-removed from a message", "mensajes", True),
    "pins":            ("A channel's pins updated", "mensajes", True),
    "voice_server":    ("Server mute / deafen applied by a moderator in voice", "voz", True),
    "voice_stream":    ("Screen share or camera in voice (high volume)", "voz", False),
    "boost":           ("Members starting or stopping boosting the server", "miembros", True),
}


async def is_enabled(bot, guild_id: int, key: str) -> bool:
    if key not in EVENTS:
        return False
    row = await bot.db.fetchone(
        "SELECT enabled FROM event_toggles WHERE guild_id=? AND event=?", (guild_id, key))
    return bool(row["enabled"]) if row else EVENTS[key][2]


async def set_enabled(bot, guild_id: int, key: str, enabled: bool) -> bool:
    """False if the key doesn't exist. Stores only if it differs from the default."""
    if key not in EVENTS:
        return False
    if enabled == EVENTS[key][2]:
        await bot.db.execute("DELETE FROM event_toggles WHERE guild_id=? AND event=?",
                             (guild_id, key))
    else:
        await bot.db.execute(
            "INSERT OR REPLACE INTO event_toggles (guild_id, event, enabled) VALUES (?,?,?)",
            (guild_id, key, int(enabled)))
    return True


async def status(bot, guild_id: int) -> dict[str, bool]:
    rows = await bot.db.fetchall("SELECT event, enabled FROM event_toggles WHERE guild_id=?", (guild_id,))
    over = {r["event"]: bool(r["enabled"]) for r in rows}
    return {k: over.get(k, v[2]) for k, v in EVENTS.items()}


class Deduper:
    """Avoids processing the same event twice (gateway redeliveries)."""

    def __init__(self, ttl: float = 5.0, max_size: int = 2000):
        self.ttl, self.max_size = ttl, max_size
        self._seen: dict[tuple, float] = {}

    def seen(self, key: tuple, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        if len(self._seen) > self.max_size:
            self._seen = {k: t for k, t in self._seen.items() if now - t < self.ttl}
        last = self._seen.get(key)
        self._seen[key] = now
        return last is not None and now - last < self.ttl


async def emit(bot, guild: discord.Guild, key: str, embed: discord.Embed,
               channel=None, member=None) -> bool:
    """Sends the embed if the event is active and not ignored. True if it was attempted."""
    if guild is None or not await is_enabled(bot, guild.id, key):
        return False
    if (channel is not None or member is not None) and \
            await helpers.is_ignored(bot, guild.id, channel, member):
        return False
    await helpers.send_log(bot, guild, EVENTS[key][1], embed)
    return True


# --- pure comparisons -------------------------------------------------------
def _show(v) -> str:
    if v is None or v == "":
        return "*none*"
    if isinstance(v, bool):
        return "si" if v else "no"
    return helpers.truncate(str(v), 300)


def diff_attrs(before, after, attrs: dict[str, str]) -> list[tuple[str, str, str]]:
    """[(label, before, after)] of the attributes that changed."""
    out = []
    for attr, label in attrs.items():
        b, a = getattr(before, attr, None), getattr(after, attr, None)
        if b != a:
            out.append((label, _show(b), _show(a)))
    return out


THREAD_ATTRS = {"name": "Nombre", "archived": "Archivado", "locked": "Bloqueado",
                "slowmode_delay": "Slowmode (s)", "auto_archive_duration": "Auto-archive (min)"}
EVENT_ATTRS = {"name": "Nombre", "description": "Descripcion", "start_time": "Inicio",
               "end_time": "Fin", "status": "Estado", "location": "Lugar"}


def voice_server_changes(before, after) -> list[str]:
    out = []
    if before.mute != after.mute:
        out.append("server muted" if after.mute else "no longer server muted")
    if before.deaf != after.deaf:
        out.append("server deafened" if after.deaf else "no longer server deafened")
    return out


def voice_stream_changes(before, after) -> list[str]:
    out = []
    if before.self_stream != after.self_stream:
        out.append("started screen sharing" if after.self_stream else "stopped screen sharing")
    if before.self_video != after.self_video:
        out.append("turned the camera on" if after.self_video else "turned the camera off")
    return out


def change_embed(title: str, color: int, changes: list[tuple[str, str, str]]) -> discord.Embed:
    embed = embeds.base(title, color=color)
    for label, b, a in changes[:10]:
        embed.add_field(name=label, value=f"{b} → {a}", inline=False)
    return embed

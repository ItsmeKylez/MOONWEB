"""Lockdown with saved permission snapshots (Moderation V2, Phase 7b).

The old `Moderacion.apply_lockdown` set @everyone's `send_messages` to False on lock and to
neutral (None) on unlock. That lost whatever the channel had BEFORE the lock: a read-only
channel (explicit deny) became writable, an explicit allow became neutral.

This module remembers @everyone's `send_messages` value per channel in `lockdown_snapshots`
the moment it locks the channel, and puts exactly that value back on unlock.

 * A channel whose @everyone send_messages is ALREADY denied is not touched and not recorded
   (nothing to lock, nothing to restore).
 * On unlock a channel is only restored if it is still denied. If somebody changed it by hand
   during the lockdown, their change wins and the snapshot is dropped.
 * A channel deleted during the lockdown just drops its snapshot.
 * A Discord error keeps the snapshot, so a second Unlock retries just that channel.
 * Pure helpers + duck-typed channels (no discord import) so the logic is testable with fakes.
"""
from __future__ import annotations

import asyncio
import logging
import time

log = logging.getLogger("bot.lockdown")

SOURCES = ("command", "dashboard", "antiraid", "panic")
_locks: dict[int, asyncio.Lock] = {}          # one lock/unlock at a time per server


def guild_lock(guild_id: int) -> asyncio.Lock:
    lk = _locks.get(guild_id)
    if lk is None:
        lk = _locks[guild_id] = asyncio.Lock()
    return lk


def prior_of(value) -> str:
    """send_messages tri-state -> stored word."""
    return "allow" if value is True else "deny" if value is False else "neutral"


def value_of(prior: str):
    return True if prior == "allow" else False if prior == "deny" else None


def _is_empty(overwrite) -> bool:
    fn = getattr(overwrite, "is_empty", None)
    return bool(fn()) if callable(fn) else False


def _http_error():
    try:
        import discord
        return discord.HTTPException
    except Exception:            # pragma: no cover - discord always importable in the bot
        return Exception


async def snapshots(db, guild_id: int) -> list[dict]:
    rows = await db.fetchall(
        "SELECT channel_id, prior, locked_at, locked_by, source, reason FROM lockdown_snapshots "
        "WHERE guild_id=? ORDER BY locked_at, channel_id", (guild_id,))
    return [dict(r) for r in rows]


async def status(db, guild_id: int) -> dict:
    rows = await snapshots(db, guild_id)
    first = rows[0] if rows else None
    return {"active": bool(rows), "locked_count": len(rows),
            "since": first["locked_at"] if first else None, "by": first["locked_by"] if first else None,
            "source": first["source"] if first else None, "reason": first["reason"] if first else None,
            "channels": rows}


async def lock(db, guild, channels, *, actor_id: int | None, source: str, reason: str) -> dict:
    """Deny @everyone send_messages on `channels`, saving what each had first."""
    HTTP = _http_error()
    default = guild.default_role
    out = {"locked": 0, "already_denied": 0, "already_locked": 0, "no_permission": 0, "failed": 0}
    async with guild_lock(guild.id):
        have = {r["channel_id"] for r in await snapshots(db, guild.id)}
        for channel in channels:
            if channel.id in have:
                out["already_locked"] += 1
                continue
            if not channel.permissions_for(guild.me).manage_roles:
                out["no_permission"] += 1
                continue
            overwrite = channel.overwrites_for(default)
            prior = prior_of(overwrite.send_messages)
            if prior == "deny":
                out["already_denied"] += 1
                continue
            await db.execute(
                "INSERT OR IGNORE INTO lockdown_snapshots (guild_id, channel_id, prior, locked_at, locked_by, source, reason) "
                "VALUES (?,?,?,?,?,?,?)",
                (guild.id, channel.id, prior, int(time.time()), actor_id, source, (reason or "")[:200]))
            overwrite.send_messages = False
            try:
                await channel.set_permissions(default, overwrite=overwrite, reason=(reason or "lockdown")[:400])
                out["locked"] += 1
            except HTTP:
                await db.execute("DELETE FROM lockdown_snapshots WHERE guild_id=? AND channel_id=?", (guild.id, channel.id))
                out["failed"] += 1
    return out


async def unlock(db, guild, *, channel_ids=None, reason: str, legacy_reset: bool = False) -> dict:
    """Put @everyone send_messages back to the saved value. `channel_ids` limits it to some channels.

    `legacy_reset` (only for a person typing `/lockdown off`): when there are NO snapshots at all
    (a lockdown made before this version), fall back to the old behaviour - reset every denied
    text channel to neutral - because the previous values are unknown. Automatic callers never
    pass it, so an unlock timer can't wipe read-only channels."""
    HTTP = _http_error()
    default = guild.default_role
    out = {"restored": 0, "left_alone": 0, "gone": 0, "failed": 0, "no_permission": 0, "legacy": 0}
    async with guild_lock(guild.id):
        rows = await snapshots(db, guild.id)
        if channel_ids is not None:
            wanted = set(channel_ids)
            rows = [r for r in rows if r["channel_id"] in wanted]
        elif not rows and legacy_reset:
            for channel in guild.text_channels:
                if not channel.permissions_for(guild.me).manage_roles:
                    continue
                overwrite = channel.overwrites_for(default)
                if overwrite.send_messages is not False:
                    continue
                overwrite.send_messages = None
                try:
                    await channel.set_permissions(default, overwrite=None if _is_empty(overwrite) else overwrite, reason=(reason or "unlock")[:400])
                    out["legacy"] += 1
                except HTTP:
                    out["failed"] += 1
            return out
        for r in rows:
            channel = guild.get_channel(r["channel_id"])
            if channel is None:
                await _drop(db, guild.id, r["channel_id"])
                out["gone"] += 1
                continue
            overwrite = channel.overwrites_for(default)
            if overwrite.send_messages is not False:          # changed by hand during the lockdown: leave it
                await _drop(db, guild.id, r["channel_id"])
                out["left_alone"] += 1
                continue
            if not channel.permissions_for(guild.me).manage_roles:
                out["no_permission"] += 1                      # keep the snapshot: retry after fixing permissions
                continue
            overwrite.send_messages = value_of(r["prior"])
            try:
                await channel.set_permissions(default, overwrite=None if _is_empty(overwrite) else overwrite, reason=(reason or "unlock")[:400])
            except HTTP:
                out["failed"] += 1
                continue
            await _drop(db, guild.id, r["channel_id"])
            out["restored"] += 1
    return out


async def _drop(db, guild_id: int, channel_id: int) -> None:
    await db.execute("DELETE FROM lockdown_snapshots WHERE guild_id=? AND channel_id=?", (guild_id, channel_id))


def changed_count(res: dict) -> int:
    """The number the old apply_lockdown returned: channels actually changed."""
    return res.get("locked", 0) + res.get("restored", 0) + res.get("legacy", 0)


# ---------------------------------------------------------------- new-member restriction settings
MIN_MINUTES, MAX_MINUTES = 1, 1440


def validate_newmember(body: dict) -> tuple[bool, int]:
    if set(body) - {"enabled", "minutes"} or "enabled" not in body or not isinstance(body["enabled"], bool):
        raise ValueError('Send {"enabled": true or false, "minutes": 1-1440}.')
    m = body.get("minutes", 10)
    if isinstance(m, bool) or not isinstance(m, int) or not (MIN_MINUTES <= m <= MAX_MINUTES):
        raise ValueError(f"Minutes must be a whole number from {MIN_MINUTES} to {MAX_MINUTES}.")
    return body["enabled"], m


async def get_newmember(db, guild_id: int) -> dict:
    row = await db.fetchone("SELECT enabled, minutes, updated_by, updated_at FROM newmember_restriction WHERE guild_id=?", (guild_id,))
    if not row:
        return {"enabled": False, "minutes": 10, "updated_by": None, "updated_at": None}
    return {"enabled": bool(row["enabled"]), "minutes": row["minutes"], "updated_by": row["updated_by"], "updated_at": row["updated_at"]}


async def save_newmember(db, guild_id: int, enabled: bool, minutes: int, user_id: int) -> None:
    await db.execute(
        "INSERT INTO newmember_restriction (guild_id, enabled, minutes, updated_by, updated_at) VALUES (?,?,?,?,?) "
        "ON CONFLICT(guild_id) DO UPDATE SET enabled=excluded.enabled, minutes=excluded.minutes, "
        "updated_by=excluded.updated_by, updated_at=excluded.updated_at",
        (guild_id, int(enabled), minutes, user_id, int(time.time())))


def slowmode_ok(seconds) -> int:
    if isinstance(seconds, bool) or not isinstance(seconds, int) or not (0 <= seconds <= 21600):
        raise ValueError("Slowmode must be a whole number of seconds from 0 to 21600 (6 hours).")
    return seconds

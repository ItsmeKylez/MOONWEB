"""Temporary roles (Feature 5, stage 5E).

A role given from Moderation Actions ("Add a role" + a duration) gets one row in `temp_roles`; the expiry loop in
cogs/tasks_cog.py calls `expire_due` and the bot takes the role back. The timer lives in the database, so it survives a restart.
One row per (server, member, role): adding the same role again restarts the timer; removing the role by hand cancels it.
"""
from __future__ import annotations

import logging
import time

import discord

from . import modauditlog

log = logging.getLogger("bot.temproles")


async def schedule(db, guild_id: int, user_id: int, role_id: int, expires_at: int, created_by: int | None) -> None:
    await db.execute(
        "INSERT INTO temp_roles (guild_id, user_id, role_id, expires_at, created_by, created_at) VALUES (?,?,?,?,?,?) "
        "ON CONFLICT(guild_id, user_id, role_id) DO UPDATE SET expires_at=excluded.expires_at, created_by=excluded.created_by, created_at=excluded.created_at",
        (guild_id, user_id, role_id, int(expires_at), created_by, int(time.time())))


async def cancel(db, guild_id: int, user_id: int, role_id: int) -> None:
    await db.execute("DELETE FROM temp_roles WHERE guild_id=? AND user_id=? AND role_id=?", (guild_id, user_id, role_id))


async def expire_due(bot, now: int | None = None) -> dict:
    """Takes back every temporary role whose time is up. Returns counts {removed, skipped, failed, retry}.
    removed = role taken back; skipped = nothing to do (server/role/member gone, or the member no longer has it);
    failed = Discord refused for good (bot role too low / no permission), row dropped and audited;
    retry = a temporary Discord error, the row stays for the next run."""
    now = int(now if now is not None else time.time())
    out = {"removed": 0, "skipped": 0, "failed": 0, "retry": 0}
    rows = await bot.db.fetchall("SELECT * FROM temp_roles WHERE expires_at <= ? ORDER BY expires_at LIMIT 200", (now,))
    for row in rows:
        gid, uid, rid = row["guild_id"], row["user_id"], row["role_id"]
        guild = bot.get_guild(gid)
        role = guild.get_role(rid) if guild is not None else None
        member = guild.get_member(uid) if guild is not None else None
        if guild is None or role is None or member is None or role not in member.roles:
            await bot.db.execute("DELETE FROM temp_roles WHERE id=?", (row["id"],))
            out["skipped"] += 1
            continue
        failure = None
        try:
            await member.remove_roles(role, reason="Temporary role expired")
        except discord.Forbidden:
            failure = "Discord refused: the bot's role is too low or it lacks the permission."
        except discord.NotFound:
            out["skipped"] += 1
            await bot.db.execute("DELETE FROM temp_roles WHERE id=?", (row["id"],))
            continue
        except discord.HTTPException as exc:
            log.warning("Temporary role %s for %s in %s not removed yet: %s", rid, uid, gid, exc)
            out["retry"] += 1
            continue
        await bot.db.execute("DELETE FROM temp_roles WHERE id=?", (row["id"],))
        bot_id = getattr(getattr(bot, "user", None), "id", 0) or 0
        try:
            await modauditlog.record(bot.db, gid, bot_id, "role_change", actor_name="Zyn Bot (timer)", target_id=uid,
                                     target_name=getattr(member, "display_name", None) or str(uid),
                                     reason="Temporary role expired" if failure is None else f"Temporary role could not be removed. {failure}",
                                     new={"action": "role_remove", "role": {"id": rid, "name": role.name}, "change": "expired" if failure is None else "expire_failed"},
                                     source="system")
        except Exception:
            log.exception("audit entry for an expired temporary role failed")
        out["removed" if failure is None else "failed"] += 1
    return out


async def list_active(bot, guild) -> dict:
    """All pending temporary roles of this server, soonest first (read only). Ids are strings for JS."""
    rows = await bot.db.fetchall("SELECT * FROM temp_roles WHERE guild_id=? ORDER BY expires_at, id LIMIT 500", (guild.id,))
    items = []
    for r in rows:
        member, role = guild.get_member(r["user_id"]), guild.get_role(r["role_id"])
        items.append({"id": int(r["id"]), "user_id": str(r["user_id"]), "role_id": str(r["role_id"]),
                      "member_name": (getattr(member, "display_name", None) or None) if member is not None else None,
                      "in_server": member is not None, "role_name": role.name if role is not None else None,
                      "expires_at": int(r["expires_at"]), "created_by": str(r["created_by"]) if r["created_by"] else None,
                      "created_at": int(r["created_at"] or 0)})
    return {"items": items, "total": len(items), "generated_at": int(time.time())}


async def cancel_timer(bot, guild, timer_id: int, actor_id: int, actor_name: str | None = None) -> dict | None:
    """Deletes ONE timer of this server (the role stays on the member, it just becomes permanent) and audits it.
    Returns the cancelled row, or None when it does not exist in this server (also for another server's id)."""
    row = await bot.db.fetchone("SELECT * FROM temp_roles WHERE id=? AND guild_id=?", (timer_id, guild.id))
    if row is None:
        return None
    await bot.db.execute("DELETE FROM temp_roles WHERE id=? AND guild_id=?", (timer_id, guild.id))
    role, member = guild.get_role(row["role_id"]), guild.get_member(row["user_id"])
    await modauditlog.record(bot.db, guild.id, actor_id, "role_change", actor_name=actor_name, target_id=row["user_id"],
                             target_name=getattr(member, "display_name", None), reason="Temporary role timer cancelled (the role stays)",
                             new={"action": "temp_role_timer_cancel", "role": {"id": row["role_id"], "name": role.name if role is not None else None}, "change": "timer_cancelled"})
    return dict(row)

"""Staff activity for the dashboard (Moderation V2 / phase 6d). Read-only: no tables, no writes.

Builds on `modreports.gather` (cases, resolved appeals, evidence; automatic bot sanctions kept apart) and adds
staff notes written and actions done from the dashboard. "Staff" = members holding a role mapped to a staff
tier (or the legacy `staff_role` setting, counted as Moderator like `modperms.tier_for` does). Discord
administrators / the server owner are not configurable staff, so they only appear if they have activity.
"""

from __future__ import annotations

from utils import modperms, modreports

MAX_ROWS = 200


async def roster(db, guild) -> dict[int, str]:
    """user id -> staff tier for every non-bot member holding a mapped staff role."""
    rmap = await modperms.get_role_map(db, guild.id)
    cfg = await db.get("guild_config", guild.id)
    staff_role = (cfg or {}).get("staff_role")
    out: dict[int, str] = {}
    for m in guild.members:
        if getattr(m, "bot", False):
            continue
        ids = {r.id for r in m.roles}
        tiers = [t for rid, t in rmap.items() if rid in ids]
        if staff_role and staff_role in ids and staff_role not in rmap:
            tiers.append("moderator")
        t = modperms.max_tier(tiers)
        if t:
            out[m.id] = t
    return out


async def activity(bot, guild, since: int) -> dict:
    db = bot.db
    bot_id = getattr(getattr(bot, "user", None), "id", None)
    data = await modreports.gather(bot, guild.id, since, bot_id)
    notes = {r["author_id"]: r["n"] for r in await db.fetchall(
        "SELECT author_id, COUNT(*) AS n FROM notes WHERE guild_id=? AND created_at>=? GROUP BY author_id",
        (guild.id, since))}
    dash = {r["actor_id"]: r["n"] for r in await db.fetchall(
        "SELECT actor_id, COUNT(*) AS n FROM mod_audit WHERE guild_id=? AND created_at>=? AND source='dashboard' "
        "GROUP BY actor_id", (guild.id, since))}
    staff = await roster(db, guild)
    ids = set(data["moderators"]) | set(notes) | set(dash)
    ids.discard(bot_id)
    rows = []
    for uid in ids:
        m = data["moderators"].get(uid) or {}
        row = {"id": uid, "tier": staff.get(uid), "in_staff": uid in staff,
               "sanctions": m.get("sanctions", 0), "reversals": m.get("reversals", 0), "other": m.get("other", 0),
               "cases": m.get("total", 0), "by_action": m.get("by_action", {}),
               "appeals_accepted": m.get("appeals_accepted", 0), "appeals_denied": m.get("appeals_denied", 0),
               "evidence": m.get("evidence", 0), "notes": notes.get(uid, 0), "dashboard_actions": dash.get(uid, 0),
               "first": m.get("first"), "last": m.get("last")}
        row["score"] = (row["cases"] + row["appeals_accepted"] + row["appeals_denied"] + row["evidence"]
                        + row["notes"] + row["dashboard_actions"])
        rows.append(row)
    rows.sort(key=lambda r: (r["sanctions"], r["score"]), reverse=True)
    inactive = sorted(((uid, t) for uid, t in staff.items() if uid not in ids), key=lambda x: x[0])
    return {"since": since, "totals": data["totals"], "appeals": data["appeals"],
            "automated": data["automated"], "moderators": rows[:MAX_ROWS], "truncated": len(rows) > MAX_ROWS,
            "inactive": inactive, "staff_count": len(staff)}

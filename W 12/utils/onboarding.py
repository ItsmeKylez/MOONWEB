"""Onboarding roles (Feature 4, stage 4A).

Three lists per server, edited together from the dashboard:
  join            roles given when someone joins (the FIRST one lives in guild_config.autorole so the old /autorole command still works;
                  the rest are rows in `onboarding_roles`, kind 'join')
  verified_add    roles given ONLY after the member passes verification (on top of the verification role itself)
  verified_remove roles taken away after verification (e.g. an "Unverified" role)
Every role that is GIVEN goes through selfservice.role_block_reason (the one safety rule). A role that is only REMOVED needs a lighter check.
Nothing here is executed from stored text: only numeric role ids are stored. Member-facing code never raises (a failed role is logged and skipped).
"""
from __future__ import annotations

import logging

import discord

from . import selfservice

log = logging.getLogger("bot.onboarding")

KINDS = ("join", "verified_add", "verified_remove")
MAX_PER_LIST = 5


class OnboardingError(ValueError):
    """A request the staff member can fix; the message is shown to them."""


async def _extras(db, gid: int, kind: str) -> list[int]:
    rows = await db.fetchall("SELECT role_id FROM onboarding_roles WHERE guild_id=? AND kind=? ORDER BY position, id", (gid, kind))
    return [r["role_id"] for r in rows]


async def get_lists(bot, gid: int) -> dict[str, list[int]]:
    cfg = await bot.db.get("guild_config", gid)
    join = []
    if cfg.get("autorole"):
        join.append(int(cfg["autorole"]))
    join += [r for r in await _extras(bot.db, gid, "join") if r not in join]
    return {"join": join, "verified_add": await _extras(bot.db, gid, "verified_add"), "verified_remove": await _extras(bot.db, gid, "verified_remove")}


def remove_block_reason(guild, role) -> str | None:
    """Taking a role AWAY is not an escalation, but the bot must be able to do it and it must be a normal role."""
    if role is None:
        return "This role no longer exists."
    if role.is_default():
        return "Not available."
    if getattr(role, "managed", False):
        return "Managed by an integration."
    me = getattr(guild, "me", None)
    if me is not None and role >= me.top_role:
        return "Higher than the bot's role."
    return None


async def _verify_role_id(db, gid: int) -> int | None:
    row = await db.fetchone("SELECT role_id FROM verification_panels WHERE guild_id=?", (gid,))
    return row["role_id"] if row and row["role_id"] else None


async def describe(bot, guild) -> dict:
    lists = await get_lists(bot, guild.id)
    protected = await selfservice._protected_ids(bot, guild)

    async def item(rid: int, kind: str) -> dict:
        role = guild.get_role(rid)
        problem = remove_block_reason(guild, role) if kind == "verified_remove" else await selfservice.role_block_reason(bot, guild, role, protected=protected)
        return {"id": str(rid), "name": role.name if role is not None else None, "problem": problem}

    panel = await bot.db.fetchone("SELECT * FROM verification_panels WHERE guild_id=?", (guild.id,))
    vrole = guild.get_role(panel["role_id"]) if panel and panel["role_id"] else None
    return {"join_roles": [await item(r, "join") for r in lists["join"]],
            "verified_add": [await item(r, "verified_add") for r in lists["verified_add"]],
            "verified_remove": [await item(r, "verified_remove") for r in lists["verified_remove"]],
            "verification": {"configured": bool(panel and panel["role_id"]), "role_id": str(panel["role_id"]) if panel and panel["role_id"] else None,
                             "role_name": vrole.name if vrole is not None else None, "captcha": bool(panel["captcha"]) if panel else None,
                             "published": bool(panel and panel["message_id"])},
            "limits": {"per_list": MAX_PER_LIST}}


async def picker(bot, guild) -> list[dict]:
    protected = await selfservice._protected_ids(bot, guild)
    out = []
    for r in guild.roles:
        if r.is_default():
            continue
        out.append({"id": str(r.id), "name": r.name, "problem_add": await selfservice.role_block_reason(bot, guild, r, protected=protected),
                    "problem_remove": remove_block_reason(guild, r)})
    return out


def _ids(value, key: str) -> list[int]:
    if not isinstance(value, list):
        raise OnboardingError(f"{key} must be a list of role ids.")
    out: list[int] = []
    for v in value:
        if isinstance(v, bool) or not isinstance(v, (str, int)) or not str(v).isdigit() or not 0 < int(v) < 2 ** 63:
            raise OnboardingError(f"{key} contains an invalid role id.")
        if int(v) not in out:
            out.append(int(v))
    if len(out) > MAX_PER_LIST:
        raise OnboardingError(f"At most {MAX_PER_LIST} roles per list.")
    return out


async def save(bot, guild, body: dict) -> tuple[dict, dict]:
    """Validates EVERYTHING first, then writes. Only the keys present in `body` change. Returns (before, after) as lists of id strings."""
    if not isinstance(body, dict) or not any(k in body for k in ("join_roles", "verified_add", "verified_remove")):
        raise OnboardingError("Nothing to save.")
    db = bot.db
    before = await get_lists(bot, guild.id)
    new = {"join": before["join"], "verified_add": before["verified_add"], "verified_remove": before["verified_remove"]}
    for body_key, kind in (("join_roles", "join"), ("verified_add", "verified_add"), ("verified_remove", "verified_remove")):
        if body_key in body:
            new[kind] = _ids(body[body_key], body_key)
    protected = await selfservice._protected_ids(bot, guild)
    changed = {k for k in KINDS if new[k] != before[k]}
    for kind in KINDS:
        for rid in new[kind]:
            if rid in before[kind] and kind not in changed:
                continue
            role = guild.get_role(rid)
            reason = remove_block_reason(guild, role) if kind == "verified_remove" else await selfservice.role_block_reason(bot, guild, role, protected=protected)
            if reason and (rid not in before[kind]):               # a role that was ALREADY configured may stay (e.g. legacy autorole); new ones must pass
                raise OnboardingError(f"{role.name if role is not None else 'That role'} can't be used here: {reason}")
    vrole = await _verify_role_id(db, guild.id)
    for rid in new["verified_remove"]:
        if rid in new["join"] or rid in new["verified_add"] or rid == vrole:
            raise OnboardingError("A role can't be both given and taken away by onboarding.")
    for rid in new["verified_add"]:
        if rid in new["join"]:
            raise OnboardingError("A role is already given when someone joins; it doesn't need to be given again after verification.")
        if rid == vrole:
            raise OnboardingError("The verification role is already given by verification.")
    if "join" in changed:
        first = new["join"][0] if new["join"] else None
        await db.set("guild_config", guild.id, autorole=first)
        await db.execute("DELETE FROM onboarding_roles WHERE guild_id=? AND kind='join'", (guild.id,))
        for i, rid in enumerate(new["join"][1:]):
            await db.execute("INSERT OR IGNORE INTO onboarding_roles (guild_id, kind, role_id, position) VALUES (?,?,?,?)", (guild.id, "join", rid, i))
    for kind in ("verified_add", "verified_remove"):
        if kind in changed:
            await db.execute("DELETE FROM onboarding_roles WHERE guild_id=? AND kind=?", (guild.id, kind))
            for i, rid in enumerate(new[kind]):
                await db.execute("INSERT OR IGNORE INTO onboarding_roles (guild_id, kind, role_id, position) VALUES (?,?,?,?)", (guild.id, kind, rid, i))
    snap = lambda d: {k: [str(x) for x in v] for k, v in d.items()}
    return snap(before), snap(new)


async def _give(bot, member, role_ids: list[int], why: str) -> list[int]:
    guild, given = member.guild, []
    protected = await selfservice._protected_ids(bot, guild)
    for rid in role_ids:
        role = guild.get_role(rid)
        if await selfservice.role_block_reason(bot, guild, role, protected=protected) or role in member.roles:
            continue
        try:
            await member.add_roles(role, reason=why)
            given.append(rid)
        except discord.HTTPException as exc:
            log.warning("Onboarding: role %s not given to %s in %s: %s", rid, member.id, guild.id, exc)
    return given


async def apply_join(bot, member) -> list[int]:
    """EXTRA join roles (the first one is still given by cogs/welcome.py). Never raises."""
    try:
        if getattr(member, "bot", False):
            return []
        return await _give(bot, member, (await get_lists(bot, member.guild.id))["join"][1:], "Onboarding: join role")
    except Exception:
        log.exception("apply_join failed")
        return []


async def apply_verified(bot, member) -> dict:
    """After the verification role was given: add the 'after verification' roles, take the 'remove' roles. Never raises."""
    out = {"added": [], "removed": []}
    try:
        lists = await get_lists(bot, member.guild.id)
        out["added"] = await _give(bot, member, lists["verified_add"], "Onboarding: verified")
        for rid in lists["verified_remove"]:
            role = member.guild.get_role(rid)
            if remove_block_reason(member.guild, role) or role not in member.roles:
                continue
            try:
                await member.remove_roles(role, reason="Onboarding: verified")
                out["removed"].append(rid)
            except discord.HTTPException as exc:
                log.warning("Onboarding: role %s not removed from %s: %s", rid, member.id, exc)
    except Exception:
        log.exception("apply_verified failed")
    return out


# ----------------------------------------------------------------------------- progress (Feature 4, stage 4C)
# READ-ONLY and DERIVED: nothing is stored. A member's progress is computed from the roles they hold NOW and from the saved onboarding
# config. It is not a history log: someone who was verified and later lost the verification role shows as not verified.
PROGRESS_PAGE = 25
PROGRESS_FILTERS = ("incomplete", "not_verified")


async def _flow(bot, guild) -> tuple[dict, object]:
    lists = await get_lists(bot, guild.id)
    rid = await _verify_role_id(bot.db, guild.id)
    return lists, (guild.get_role(rid) if rid else None)


def _steps(guild, member, lists: dict, vrole) -> list[dict]:
    held = {r.id for r in getattr(member, "roles", [])}
    steps = [{"key": "joined", "label": "Joined the server", "done": True, "detail": None}]
    join = [r for r in (guild.get_role(i) for i in lists["join"]) if r is not None]
    if join:
        missing = [r.name for r in join if r.id not in held]
        steps.append({"key": "join_roles", "label": "Received the welcome roles", "done": not missing,
                      "detail": ("Still missing: " + ", ".join(missing)) if missing else None})
    if vrole is not None:
        verified = vrole.id in held
        steps.append({"key": "verification", "label": "Verified", "done": verified,
                      "detail": None if verified else f"Pass verification to get {vrole.name}."})
        add = [r for r in (guild.get_role(i) for i in lists["verified_add"]) if r is not None]
        rem = [r for r in (guild.get_role(i) for i in lists["verified_remove"]) if r is not None]
        if add or rem:
            miss = [r.name for r in add if r.id not in held]
            keep = [r.name for r in rem if r.id in held]
            done = verified and not miss and not keep
            detail = None
            if not verified:
                detail = "Happens after you verify."
            elif miss:
                detail = "Still to be given: " + ", ".join(miss)
            elif keep:
                detail = "Still to be taken away: " + ", ".join(keep)
            steps.append({"key": "after_verification", "label": "Roles after verification", "done": done, "detail": detail})
    return steps


async def member_progress(bot, guild, member) -> dict:
    lists, vrole = await _flow(bot, guild)
    steps = _steps(guild, member, lists, vrole)
    done = sum(1 for s in steps if s["done"])
    jt = getattr(member, "joined_at", None)
    try:
        joined = int(jt.timestamp()) if jt else None
    except Exception:
        joined = None
    return {"configured": len(steps) > 1, "steps": steps, "done": done, "total": len(steps), "complete": done == len(steps),
            "joined_at": joined, "verification_configured": vrole is not None}


async def progress_overview(bot, guild, flt: str, page: int, now: int) -> dict:
    """Staff view. Counts cover every non-bot member in the server now; the list holds those who still have a step open (oldest join first)."""
    if flt not in PROGRESS_FILTERS:
        raise OnboardingError("Unknown filter.")
    lists, vrole = await _flow(bot, guild)
    members = [m for m in guild.members if not getattr(m, "bot", False)]
    flow_on = vrole is not None or any(guild.get_role(i) is not None for i in lists["join"])
    out = {"filter": flt, "page": page, "page_size": PROGRESS_PAGE, "verification_configured": vrole is not None, "configured": flow_on,
           "counts": {"members": len(members), "verified": None, "not_verified": None, "not_verified_24h": None, "incomplete": 0},
           "total": 0, "items": []}
    rows, verified, nv24 = [], 0, 0
    for m in members:
        steps = _steps(guild, m, lists, vrole)
        configured = len(steps) > 1
        open_steps = [s for s in steps if not s["done"]]
        is_verified = vrole is not None and vrole.id in {r.id for r in getattr(m, "roles", [])}
        jt = getattr(m, "joined_at", None)
        try:
            joined = int(jt.timestamp()) if jt else None
        except Exception:
            joined = None
        if vrole is not None:
            if is_verified:
                verified += 1
            elif joined is not None and now - joined > 86400:
                nv24 += 1
        if not configured:
            continue
        if open_steps:
            out["counts"]["incomplete"] += 1
        pick = (flt == "incomplete" and open_steps) or (flt == "not_verified" and vrole is not None and not is_verified)
        if pick:
            rows.append((joined, m, open_steps))
    if vrole is not None:
        out["counts"].update({"verified": verified, "not_verified": len(members) - verified, "not_verified_24h": nv24})
    rows.sort(key=lambda t: (t[0] is None, t[0] or 0, t[1].id))
    out["total"] = len(rows)
    for joined, m, open_steps in rows[(page - 1) * PROGRESS_PAGE: page * PROGRESS_PAGE]:
        out["items"].append({"id": str(m.id), "name": getattr(m, "name", ""), "display_name": getattr(m, "display_name", getattr(m, "name", "")),
                             "joined_at": joined, "missing": [{"key": s["key"], "label": s["label"]} for s in open_steps]})
    return out

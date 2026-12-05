"""Role Management Center, stage 5A: READ-ONLY role overview and risk audit.

Nothing here writes to Discord or to the database. It looks at the server's roles and at where the bot
already uses them (role panels / menus, open role requests, the staff tier map, autorole, the
verification role) and reports facts plus a list of risks.

The ONLY safety rule is `utils.selfservice.role_block_reason` (+ `DANGEROUS`): this module reuses it so the
audit, the panel editor, the self-service page and the Discord menu click can never disagree.
Guild / role objects are duck-typed so the logic is testable with fakes (no discord import).
"""
from __future__ import annotations

import time
from collections import Counter

from utils import modperms, selfservice

SEVERITIES = ("high", "medium", "low")


def _sid(v) -> str | None:
    return None if v in (None, 0) else str(v)


def _colour(role) -> str | None:
    c = getattr(role, "color", None) or getattr(role, "colour", None)
    v = getattr(c, "value", c)
    return f"#{v:06x}" if isinstance(v, int) and v else None


def dangerous_perms(role) -> list[str]:
    """Which of the shared DANGEROUS permissions this role carries (administrator first)."""
    perms = getattr(role, "permissions", None)
    if perms is None:
        return []
    return sorted((p for p in selfservice.DANGEROUS if getattr(perms, p, False)),
                  key=lambda p: (p != "administrator", p))


def _members_complete(guild) -> bool:
    mc = getattr(guild, "member_count", None)
    return mc is None or mc == len(getattr(guild, "members", []) or [])


async def build(bot, guild) -> dict:
    """{roles, risks, summary}. Ids are strings. Roles are sorted top of the hierarchy first."""
    db = bot.db
    cfg = await db.get("guild_config", guild.id) or {}
    protected = await selfservice._protected_ids(bot, guild)
    tiers = await modperms.get_role_map(db, guild.id)
    me = getattr(guild, "me", None)

    panel_rows = await db.fetchall(
        "SELECT o.role_id, m.id AS menu_id, m.title FROM role_menu_options o "
        "JOIN role_menus m ON m.id=o.menu_id WHERE m.guild_id=? ORDER BY m.id", (guild.id,))
    in_panels: dict[int, list[dict]] = {}
    for r in panel_rows:
        in_panels.setdefault(r["role_id"], []).append({"id": str(r["menu_id"]), "title": r["title"] or "Roles"})
    req_rows = await db.fetchall(
        "SELECT role_id, COUNT(*) AS n FROM member_requests WHERE guild_id=? AND kind='role' "
        "AND role_id IS NOT NULL AND status IN ('pending','approved') GROUP BY role_id", (guild.id,))
    open_requests = {r["role_id"]: r["n"] for r in req_rows}
    verify = await db.fetchone("SELECT role_id FROM verification_panels WHERE guild_id=?", (guild.id,))
    config_uses: dict[int, list[str]] = {}
    for key, label in (("autorole", "Autorole (given to every new member)"),
                       ("staff_role", "Staff role"), ("admin_role", "Admin role"),
                       ("quarantine_role", "Quarantine role")):
        if cfg.get(key):
            config_uses.setdefault(cfg[key], []).append(label)
    if verify and verify.get("role_id"):
        config_uses.setdefault(verify["role_id"], []).append("Verification role")

    counts: Counter = Counter()
    members = list(getattr(guild, "members", []) or [])
    for m in members:
        for r in getattr(m, "roles", []):
            counts[r.id] += 1
    complete = _members_complete(guild)

    guild_roles = list(guild.roles)
    names = Counter((getattr(r, "name", "") or "").strip().lower() for r in guild_roles if not r.is_default())

    roles, risks = [], []

    def risk(sev, code, role_id, name, message):
        risks.append({"severity": sev, "code": code, "role_id": _sid(role_id), "role_name": name, "message": message})

    for role in sorted(guild_roles, key=lambda r: -r.position):
        reason = await selfservice.role_block_reason(bot, guild, role, protected=protected)
        danger = dangerous_perms(role)
        above = bool(me is not None and role >= me.top_role and not role.is_default())
        uses = list(config_uses.get(role.id, []))
        row = {
            "id": str(role.id), "name": role.name, "colour": _colour(role), "position": role.position,
            "members": len(members) if role.is_default() else counts.get(role.id, 0),
            "default": role.is_default(), "managed": bool(getattr(role, "managed", False)),
            "mentionable": bool(getattr(role, "mentionable", False)), "hoist": bool(getattr(role, "hoist", False)),
            "dangerous": danger, "tier": tiers.get(role.id), "uses": uses,
            "panels": in_panels.get(role.id, []), "open_requests": open_requests.get(role.id, 0),
            "above_bot": above, "self_assign_blocked": reason,
        }
        roles.append(row)
        if role.is_default():
            continue
        if role.id in in_panels and reason:
            for p in in_panels[role.id]:
                risk("high" if danger or role.id in protected else "medium", "panel_unsafe", role.id, role.name,
                     f"Offered in panel \"{p['title']}\" but cannot be self-assigned: {reason}")
        if role.id in open_requests and reason:
            risk("medium", "request_unsafe", role.id, role.name,
                 f"{open_requests[role.id]} open role request(s) for a role that cannot be granted now: {reason}")
        if role.id in config_uses and config_uses[role.id] and "Autorole (given to every new member)" in config_uses[role.id]:
            if danger:
                risk("high", "autorole_dangerous", role.id, role.name,
                     "Every new member receives this role and it has " + ", ".join(danger) + ".")
            elif above:
                risk("medium", "autorole_above_bot", role.id, role.name,
                     "Autorole is above the bot's role, so the bot cannot give it.")
        if "Verification role" in config_uses.get(role.id, []):
            if danger:
                risk("high", "verify_dangerous", role.id, role.name,
                     "Anyone who passes verification receives this role and it has " + ", ".join(danger) + ".")
            elif above:
                risk("medium", "verify_above_bot", role.id, role.name,
                     "Verification role is above the bot's role, so the bot cannot give it.")
        if names[(role.name or "").strip().lower()] > 1:
            risk("low", "duplicate_name", role.id, role.name, "Another role has the same name.")
        if (complete and counts.get(role.id, 0) == 0 and not row["managed"] and not uses and role.id not in in_panels
                and role.id not in tiers and role.id not in open_requests):
            risk("low", "empty_unused", role.id, role.name,
                 "Nobody has this role and the bot does not use it anywhere.")
    for rid in sorted(set(in_panels) | set(open_requests) | set(config_uses)):
        if guild.get_role(rid) is None:
            where = [p["title"] for p in in_panels.get(rid, [])] + config_uses.get(rid, [])
            risk("medium", "role_missing", rid, None,
                 "A role used by the bot no longer exists" + (f" ({', '.join(where)})." if where else "."))

    order = {s: i for i, s in enumerate(SEVERITIES)}
    risks.sort(key=lambda x: (order[x["severity"]], x["code"], x["role_name"] or ""))
    return {
        "roles": roles, "risks": risks,
        "summary": {"roles": len(roles) - 1 if any(r["default"] for r in roles) else len(roles),
                    "members_known": len(members), "members_complete": complete,
                    "risks": {s: sum(1 for x in risks if x["severity"] == s) for s in SEVERITIES},
                    "generated_at": int(time.time())},
    }


# ---------------------------------------------------------------------------------- 5C-lite: who has this role
MEMBERS_PER_PAGE = 50


def members_of(guild, role_id, q: str = "", page: int = 1) -> dict:
    """READ-ONLY list of the members (from the bot's cache) who hold one role of THIS server.

    Raises LookupError if the role does not exist in this server (other servers' ids look the same: not found)
    and ValueError for @everyone (it would just be the whole server). Ids are strings; no roles/permissions of the
    members are returned, only who they are."""
    role = guild.get_role(int(role_id)) if role_id is not None else None
    if role is None:
        raise LookupError("Role not found.")
    if role.is_default():
        raise ValueError("Pick a specific role: @everyone is every member.")
    q = (q or "").strip().lower()[:100]
    rows = []
    for m in list(getattr(guild, "members", []) or []):
        if role not in getattr(m, "roles", []):
            continue
        name = getattr(m, "display_name", None) or getattr(m, "name", "") or ""
        uname = getattr(m, "name", "") or ""
        if q and q not in name.lower() and q not in uname.lower() and q != str(m.id):
            continue
        rows.append({"id": str(m.id), "name": name, "username": uname, "bot": bool(getattr(m, "bot", False)),
                     "joined_at": (int(m.joined_at.timestamp()) if getattr(m, "joined_at", None) else None)})
    rows.sort(key=lambda r: (r["name"].lower(), r["id"]))
    total = len(rows)
    pages = max(1, -(-total // MEMBERS_PER_PAGE))
    page = min(max(int(page or 1), 1), pages)
    start = (page - 1) * MEMBERS_PER_PAGE
    return {"role": {"id": str(role.id), "name": role.name}, "items": rows[start:start + MEMBERS_PER_PAGE],
            "total": total, "page": page, "page_size": MEMBERS_PER_PAGE,
            "members_complete": _members_complete(guild)}

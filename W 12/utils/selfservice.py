"""Self-Service Panel core (Feature 1).

Everything here works on ONE member's own data. Callers pass the member/user id taken from the
authenticated session, never from the request body. No Discord import: guild/member/role objects are
duck-typed so the logic is testable with fakes.

Self-assignable roles are the roles the admins already put in role menus (`/rolemenu`), so the panel and
the Discord menus always agree. A role is only offered if it is still safe (see `role_block_reason`).
"""
from __future__ import annotations

import time

from utils import modperms

MAX_OPEN = 3                 # open (pending/approved) requests per member
SUBJECT_MAX = 100
DETAILS_MAX = 1000
RESPONSE_MAX = 500
STATUSES = ("pending", "approved", "rejected", "completed", "cancelled")
KINDS = ("role", "other")
# A role carrying any of these Discord permissions is never self-service or requestable from the panel.
DANGEROUS = ("administrator", "manage_guild", "manage_roles", "manage_channels", "manage_webhooks",
             "manage_messages", "manage_nicknames", "kick_members", "ban_members", "moderate_members",
             "mention_everyone", "view_audit_log", "manage_expressions", "manage_threads")


# ----------------------------------------------------------------------------- roles
async def _protected_ids(bot, guild) -> set[int]:
    """Role ids that are staff / admin / quarantine: never self-service."""
    cfg = await bot.db.get("guild_config", guild.id)
    ids = {cfg.get(k) for k in ("staff_role", "admin_role", "quarantine_role")}
    ids |= set((await modperms.get_role_map(bot.db, guild.id)).keys())
    return {i for i in ids if i}


async def role_block_reason(bot, guild, role, *, protected: set[int] | None = None) -> str | None:
    """None = the role may be self-assigned / requested. Otherwise a short reason."""
    if role is None:
        return "This role no longer exists."
    if role.is_default():
        return "Not available."
    if getattr(role, "managed", False):
        return "Managed by an integration."
    if protected is None:
        protected = await _protected_ids(bot, guild)
    if role.id in protected:
        return "Staff or protected role."
    perms = getattr(role, "permissions", None)
    if perms is not None and any(getattr(perms, p, False) for p in DANGEROUS):
        return "Has moderation or admin permissions."
    me = getattr(guild, "me", None)
    if me is not None and role >= me.top_role:
        return "Higher than the bot's role."
    return None


async def selfrole_menus(bot, guild, member) -> list[dict]:
    """Role menus of this server with only the ROLES that are safe and still exist."""
    menus = await bot.db.fetchall("SELECT * FROM role_menus WHERE guild_id=? ORDER BY id", (guild.id,))
    protected = await _protected_ids(bot, guild)
    have = {r.id for r in member.roles}
    out = []
    for m in menus:
        opts = await bot.db.fetchall("SELECT * FROM role_menu_options WHERE menu_id=? ORDER BY id", (m["id"],))
        items = []
        for o in opts:
            role = guild.get_role(o["role_id"])
            if await role_block_reason(bot, guild, role, protected=protected):
                continue
            items.append({"role_id": o["role_id"], "name": role.name, "label": o["label"] or role.name,
                          "emoji": o["emoji"], "description": o["description"],
                          "has": role.id in have})
        if items:
            out.append({"id": m["id"], "title": m["title"] or "Roles", "description": m["description"],
                        "max_roles": m["max_roles"] or 0, "options": items})
    return out


async def requestable_roles(bot, guild, member) -> list[dict]:
    """Roles the member may ASK staff for: safe (same rules as self-service), not already held."""
    protected = await _protected_ids(bot, guild)
    have = {r.id for r in member.roles}
    out = []
    for r in sorted(guild.roles, key=lambda r: -r.position):
        if r.id in have or await role_block_reason(bot, guild, r, protected=protected):
            continue
        out.append({"id": str(r.id), "name": r.name})
    return out


async def change_role(bot, guild, member, role_id: int, add: bool) -> tuple[bool, str | None, int]:
    """Add/remove ONE self-service role on the caller. Returns (ok, error, http_status)."""
    opt = await bot.db.fetchone(
        "SELECT o.role_id, m.id AS menu_id, m.max_roles FROM role_menu_options o "
        "JOIN role_menus m ON m.id=o.menu_id WHERE m.guild_id=? AND o.role_id=? LIMIT 1", (guild.id, role_id))
    if opt is None:
        return False, "That role is not available for self-service.", 403
    role = guild.get_role(role_id)
    why = await role_block_reason(bot, guild, role)
    if why:
        return False, f"That role can't be changed here: {why}", 403
    qr = (await bot.db.get("guild_config", guild.id)).get("quarantine_role")
    if qr and any(r.id == qr for r in member.roles):
        return False, "You can't change roles right now.", 403
    has = any(r.id == role_id for r in member.roles)
    if add and has:
        return False, "You already have this role.", 409
    if not add and not has:
        return False, "You don't have this role.", 409
    if add and opt["max_roles"]:
        ids = {r["role_id"] for r in await bot.db.fetchall(
            "SELECT role_id FROM role_menu_options WHERE menu_id=?", (opt["menu_id"],))}
        if sum(1 for r in member.roles if r.id in ids) >= opt["max_roles"]:
            return False, f"This menu allows at most {opt['max_roles']} role(s). Remove one first.", 409
    try:
        if add:
            await member.add_roles(role, reason="Self-service panel")
        else:
            await member.remove_roles(role, reason="Self-service panel")
    except Exception:
        return False, "Discord refused the change (the bot may lack permission).", 502
    return True, None, 200


# ----------------------------------------------------------------------------- profile
async def profile(bot, guild, member) -> dict:
    """Only data the member can already see about themselves."""
    row = await bot.db.fetchone("SELECT xp, level FROM levels WHERE guild_id=? AND user_id=?", (guild.id, member.id))
    rank = None
    if row:
        rank = 1 + await bot.db.fetchval(
            "SELECT COUNT(*) FROM levels WHERE guild_id=? AND xp>?", (guild.id, row["xp"]), 0)
    enabled = bool((await bot.db.get("level_config", guild.id)).get("enabled"))
    open_n = await bot.db.fetchval(
        "SELECT COUNT(*) FROM member_requests WHERE guild_id=? AND user_id=? AND status IN ('pending','approved')",
        (guild.id, member.id), 0)
    return {
        "id": str(member.id), "name": member.name, "display_name": member.display_name,
        "avatar": getattr(getattr(member, "display_avatar", None), "url", None),
        "joined_at": int(member.joined_at.timestamp()) if getattr(member, "joined_at", None) else None,
        "created_at": int(member.created_at.timestamp()) if getattr(member, "created_at", None) else None,
        "roles": [{"id": str(r.id), "name": r.name} for r in sorted(member.roles, key=lambda r: -r.position)
                  if not r.is_default()],
        "levels": {"enabled": enabled, "xp": row["xp"], "level": row["level"], "rank": rank} if row else
                  {"enabled": enabled, "xp": 0, "level": 0, "rank": None},
        "open_requests": open_n, "max_open_requests": MAX_OPEN,
    }


# ----------------------------------------------------------------------------- prefs
async def get_prefs(db, guild_id: int, user_id: int) -> dict:
    r = await db.fetchone("SELECT dm_updates FROM selfservice_prefs WHERE guild_id=? AND user_id=?", (guild_id, user_id))
    return {"dm_updates": bool(r["dm_updates"]) if r else True}


async def set_prefs(db, guild_id: int, user_id: int, data: dict) -> tuple[dict | None, str | None]:
    if set(data) - {"dm_updates"}:
        return None, "Unknown setting."
    if not isinstance(data.get("dm_updates"), bool):
        return None, "dm_updates must be true or false."
    await db.execute(
        "INSERT INTO selfservice_prefs (guild_id, user_id, dm_updates, updated_at) VALUES (?,?,?,?) "
        "ON CONFLICT(guild_id, user_id) DO UPDATE SET dm_updates=excluded.dm_updates, updated_at=excluded.updated_at",
        (guild_id, user_id, int(data["dm_updates"]), int(time.time())))
    return await get_prefs(db, guild_id, user_id), None


async def reset_prefs(db, guild_id: int, user_id: int) -> dict:
    await db.execute("DELETE FROM selfservice_prefs WHERE guild_id=? AND user_id=?", (guild_id, user_id))
    return await get_prefs(db, guild_id, user_id)


# ----------------------------------------------------------------------------- requests (member side)
def _public(r: dict, role_name: str | None = None) -> dict:
    return {"id": r["id"], "kind": r["kind"], "role_id": str(r["role_id"]) if r["role_id"] else None,
            "role_name": role_name, "subject": r["subject"], "details": r["details"], "status": r["status"],
            "created_at": r["created_at"], "updated_at": r["updated_at"], "handled_at": r["handled_at"],
            "response": r["response"]}


def _rname(guild, r) -> str | None:
    role = guild.get_role(r["role_id"]) if r["role_id"] else None
    return role.name if role else ("(deleted role)" if r["role_id"] else None)


async def create_request(bot, guild, member, data: dict) -> tuple[dict | None, str | None, int]:
    kind = data.get("kind")
    if kind not in KINDS:
        return None, "Choose a request type.", 400
    subject = (data.get("subject") or "").strip() if isinstance(data.get("subject"), str) else ""
    details = (data.get("details") or "").strip() if isinstance(data.get("details"), str) else ""
    role_id = None
    if kind == "role":
        try:
            role_id = int(data.get("role_id"))
        except (TypeError, ValueError):
            return None, "Choose a role.", 400
        role = guild.get_role(role_id)
        why = await role_block_reason(bot, guild, role)
        if why:
            return None, f"That role can't be requested: {why}", 400
        if any(r.id == role_id for r in member.roles):
            return None, "You already have this role.", 409
        if await bot.db.fetchone(
                "SELECT id FROM member_requests WHERE guild_id=? AND user_id=? AND kind='role' AND role_id=? "
                "AND status IN ('pending','approved')", (guild.id, member.id, role_id)):
            return None, "You already have an open request for this role.", 409
        subject = subject or f"Role request: {role.name}"
    if not subject:
        return None, "Write a short subject.", 400
    if len(subject) > SUBJECT_MAX:
        return None, f"Subject is too long (max {SUBJECT_MAX}).", 400
    if len(details) > DETAILS_MAX:
        return None, f"Details are too long (max {DETAILS_MAX}).", 400
    if kind == "other" and len(details) < 10:
        return None, "Explain your request in at least 10 characters.", 400
    open_n = await bot.db.fetchval(
        "SELECT COUNT(*) FROM member_requests WHERE guild_id=? AND user_id=? AND status IN ('pending','approved')",
        (guild.id, member.id), 0)
    if open_n >= MAX_OPEN:
        return None, f"You already have {MAX_OPEN} open requests. Wait for an answer or cancel one.", 409
    now = int(time.time())
    rid = await bot.db.execute(
        "INSERT INTO member_requests (guild_id, user_id, kind, role_id, subject, details, status, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?,'pending',?,?)", (guild.id, member.id, kind, role_id, subject, details or None, now, now))
    row = await bot.db.fetchone("SELECT * FROM member_requests WHERE id=?", (rid,))
    return _public(row, _rname(guild, row)), None, 201


async def list_own(bot, guild, user_id: int) -> list[dict]:
    rows = await bot.db.fetchall(
        "SELECT * FROM member_requests WHERE guild_id=? AND user_id=? ORDER BY id DESC LIMIT 50", (guild.id, user_id))
    return [_public(r, _rname(guild, r)) for r in rows]


async def cancel_own(bot, guild, user_id: int, request_id: int) -> tuple[dict | None, str | None, int]:
    """Scoped by guild AND user: someone else's id answers 404, same as a missing one."""
    row = await bot.db.fetchone(
        "SELECT * FROM member_requests WHERE id=? AND guild_id=? AND user_id=?", (request_id, guild.id, user_id))
    if row is None:
        return None, "Request not found.", 404
    if row["status"] != "pending":
        return None, "Only pending requests can be cancelled.", 409
    now = int(time.time())
    n = await bot.db.execute(
        "UPDATE member_requests SET status='cancelled', updated_at=? WHERE id=? AND status='pending'", (now, request_id))
    row = await bot.db.fetchone("SELECT * FROM member_requests WHERE id=?", (request_id,))
    return _public(row, _rname(guild, row)), None, 200


# ----------------------------------------------------------------------------- requests (staff side)
async def staff_list(bot, guild, status: str | None, page: int, size: int = 25) -> dict:
    where, params = "guild_id=?", [guild.id]
    if status in STATUSES:
        where += " AND status=?"; params.append(status)
    total = await bot.db.fetchval(f"SELECT COUNT(*) FROM member_requests WHERE {where}", tuple(params), 0)
    rows = await bot.db.fetchall(
        f"SELECT * FROM member_requests WHERE {where} ORDER BY (status='pending') DESC, id DESC LIMIT ? OFFSET ?",
        (*params, size, max(0, page - 1) * size))
    counts = {r["status"]: r["n"] for r in await bot.db.fetchall(
        "SELECT status, COUNT(*) n FROM member_requests WHERE guild_id=? GROUP BY status", (guild.id,))}
    out = []
    for r in rows:
        d = _public(r, _rname(guild, r)); d["user_id"] = str(r["user_id"])
        d["handled_by"] = str(r["handled_by"]) if r["handled_by"] else None
        out.append(d)
    return {"requests": out, "total": total, "page": page, "page_size": size,
            "counts": {s: counts.get(s, 0) for s in STATUSES}}


async def staff_handle(bot, guild, staff_id: int, request_id: int, decision: str,
                       response: str) -> tuple[dict | None, str | None, int]:
    """decision: approved | rejected | completed. Server-side workflow; role requests really assign the role."""
    if decision not in ("approved", "rejected", "completed"):
        return None, "Unknown decision.", 400
    response = (response or "").strip() if isinstance(response, str) else ""
    if len(response) > RESPONSE_MAX:
        return None, f"The answer is too long (max {RESPONSE_MAX}).", 400
    if decision == "rejected" and not response:
        return None, "Write a short reason for the member.", 400
    row = await bot.db.fetchone("SELECT * FROM member_requests WHERE id=? AND guild_id=?", (request_id, guild.id))
    if row is None:
        return None, "Request not found.", 404
    if row["user_id"] == staff_id:
        return None, "You can't answer your own request.", 403
    allowed = {"pending": ("approved", "rejected"), "approved": ("completed",)}
    if decision not in allowed.get(row["status"], ()):
        return None, f"A {row['status']} request can't become {decision}.", 409
    note = ""
    if decision == "approved" and row["kind"] == "role":
        role = guild.get_role(row["role_id"])
        why = await role_block_reason(bot, guild, role)
        if why:
            return None, f"The role can't be given: {why}", 409
        target = guild.get_member(row["user_id"])
        if target is None:
            return None, "The member is no longer in the server.", 409
        if not any(r.id == role.id for r in target.roles):
            try:
                await target.add_roles(role, reason=f"Member request #{request_id} approved by {staff_id}")
            except Exception:
                return None, "Discord refused to give the role (check the bot's role position).", 502
        decision_final = "completed"          # nothing left to do: the role is now on the member
        note = " The role was given."
    else:
        decision_final = decision
    now = int(time.time())
    await bot.db.execute(
        "UPDATE member_requests SET status=?, handled_by=?, handled_at=?, updated_at=?, response=? "
        "WHERE id=? AND guild_id=? AND status=?",
        (decision_final, staff_id, now, now, response or None, request_id, guild.id, row["status"]))
    new = await bot.db.fetchone("SELECT * FROM member_requests WHERE id=?", (request_id,))
    d = _public(new, _rname(guild, new)); d["user_id"] = str(new["user_id"]); d["note"] = note.strip()
    return d, None, 200


async def notify(bot, guild, req: dict) -> bool:
    """DM the member about the new status, only if their preference allows it. Never raises."""
    try:
        if not (await get_prefs(bot.db, guild.id, int(req["user_id"])))["dm_updates"]:
            return False
        user = guild.get_member(int(req["user_id"]))
        if user is None:
            return False
        text = (f"Your request **{req['subject']}** in **{guild.name}** is now **{req['status']}**."
                + (f"\nStaff note: {req['response']}" if req.get("response") else ""))
        await user.send(content=text)
        return True
    except Exception:
        return False


# ----------------------------------------------------------------------------- own moderation history
async def my_history(bot, guild, user_id: int) -> dict:
    """The member's own record. No moderator identity, no staff notes, no voided cases, no other member."""
    from utils import appeals as appeals_core, modlog
    cases = await bot.db.fetchall(
        "SELECT number, action, reason, duration, created_at FROM cases WHERE guild_id=? AND user_id=? "
        "AND voided_at IS NULL ORDER BY id DESC LIMIT 50", (guild.id, user_id))
    appeals = await bot.db.fetchall(
        "SELECT id, case_number, status, created_at, reviewed_at, review_note FROM appeals "
        "WHERE guild_id=? AND user_id=? ORDER BY id DESC LIMIT 50", (guild.id, user_id))
    appealed = {a["case_number"] for a in appeals}
    cfg = await appeals_core.get_config(bot, guild.id)
    out_cases = []
    for c in cases:
        label = modlog.describe(c["action"])[0]
        out_cases.append({"number": c["number"], "action": c["action"], "label": label,
                          "reason": c["reason"], "duration": c["duration"], "created_at": c["created_at"],
                          "can_appeal": bool(cfg.get("enabled")) and c["action"] in appeals_core.APPEALABLE
                          and c["number"] not in appealed})
    warns = await bot.db.fetchall(
        "SELECT reason, created_at, expired_at FROM warns WHERE guild_id=? AND user_id=? ORDER BY id DESC LIMIT 50",
        (guild.id, user_id))
    return {"cases": out_cases,
            "warnings": [{"reason": w["reason"], "created_at": w["created_at"], "active": w["expired_at"] is None}
                         for w in warns],
            "appeals": [{"id": a["id"], "case_number": a["case_number"], "status": a["status"],
                         "created_at": a["created_at"], "reviewed_at": a["reviewed_at"],
                         "review_note": a["review_note"]} for a in appeals],
            "appeals_enabled": bool(cfg.get("enabled"))}

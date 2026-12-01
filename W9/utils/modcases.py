"""Moderation V2 / Phase 3b: Cases v2, Warnings v2 and escalation settings (data layer, no web, no Discord I/O).

Everything here reuses what the bot already has: `utils/casemgmt.py` (search, audit), `utils/evidence.py`,
`utils/escalation.py` (validation + limits), `utils/warnexpiry.py`. New: `case_notes` and a few read helpers.
Authorization is NOT decided here: `web/modapi.py` checks the staff tier before calling these.
"""
from __future__ import annotations

import csv
import io
import json
import time

from . import casemgmt, escalation, evidence, modauditlog, warnexpiry
from .time_parser import human_duration, parse_duration

NOTE_MAX = 1000
MAX_NOTES_PER_CASE = 100
EXPORT_MAX = 5000
EXPORT_COLS = ("number", "created_at", "action", "user_id", "target_name", "moderator_id", "moderator_name",
               "reason", "status", "source", "ends_at", "edited_at", "voided_at", "void_reason")
WARN_STATES = ("active", "expired", "all")


def _ids(rows, key="number") -> list[int]:
    return [r[key] for r in rows]


def check_text(value, lo: int, hi: int, what: str) -> tuple[str | None, str | None]:
    """-> (clean text, None) or (None, English error). The shared casemgmt validators speak Spanish; the dashboard doesn't."""
    text = value.strip() if isinstance(value, str) else ""
    if len(text) < lo:
        return None, f"The {what} must be at least {lo} characters."
    if len(text) > hi:
        return None, f"The {what} can't be longer than {hi} characters."
    return text, None


# ------------------------------------------------------------------ cases
async def decorate(db, gid: int, rows: list[dict]) -> list[dict]:
    """Add appeal status, evidence count and note count to each case row (3 queries per page, not 3 per row)."""
    if not rows:
        return rows
    nums = _ids(rows)
    mark = ",".join("?" * len(nums))
    ap = {r["case_number"]: r["status"] for r in await db.fetchall(
        f"SELECT case_number, status FROM appeals WHERE guild_id=? AND case_number IN ({mark})", (gid, *nums))}
    ev = {r["case_number"]: r["n"] for r in await db.fetchall(
        f"SELECT case_number, COUNT(*) n FROM case_evidence WHERE guild_id=? AND case_number IN ({mark}) GROUP BY case_number", (gid, *nums))}
    nt = {r["case_number"]: r["n"] for r in await db.fetchall(
        f"SELECT case_number, COUNT(*) n FROM case_notes WHERE guild_id=? AND case_number IN ({mark}) GROUP BY case_number", (gid, *nums))}
    for r in rows:
        r["appeal"], r["evidence_count"], r["note_count"] = ap.get(r["number"]), ev.get(r["number"], 0), nt.get(r["number"], 0)
    return rows


async def related_cases(bot, gid: int, case: dict, limit: int = 10) -> list[dict]:
    """Other cases about the SAME member (newest first)."""
    return await bot.db.fetchall(
        "SELECT number, action, reason, created_at, status, moderator_id, moderator_name, voided_at FROM cases "
        "WHERE guild_id=? AND user_id=? AND number<>? ORDER BY number DESC LIMIT ?", (gid, case["user_id"], case["number"], limit))


async def notes_for_case(db, gid: int, number: int) -> list[dict]:
    return await db.fetchall("SELECT id, author_id, author_name, content, created_at FROM case_notes "
                             "WHERE guild_id=? AND case_number=? ORDER BY id", (gid, number))


async def add_case_note(db, gid: int, number: int, author_id: int, author_name: str | None, content) -> tuple[bool, str, int | None]:
    text = content.strip() if isinstance(content, str) else ""
    if not text:
        return False, "Write something first.", None
    if len(text) > NOTE_MAX:
        return False, f"A note can't be longer than {NOTE_MAX} characters.", None
    if not await db.fetchval("SELECT 1 FROM cases WHERE guild_id=? AND number=?", (gid, number)):
        return False, "That case doesn't exist.", None
    if await db.fetchval("SELECT COUNT(*) FROM case_notes WHERE guild_id=? AND case_number=?", (gid, number), 0) >= MAX_NOTES_PER_CASE:
        return False, f"This case already has {MAX_NOTES_PER_CASE} notes.", None
    nid = await db.execute("INSERT INTO case_notes (guild_id, case_number, author_id, author_name, content, created_at) "
                           "VALUES (?,?,?,?,?,?)", (gid, number, author_id, (author_name or "")[:80] or None, text, int(time.time())))
    try:
        await modauditlog.record(db, gid, author_id, "note_change", actor_name=author_name, case_number=number,
                                 new={"case_note": nid, "length": len(text)})
    except Exception:
        pass                                                     # the note is saved; a failed audit write must not hide that
    return True, "Note added.", nid


async def evidence_for_case(bot, gid: int, number: int) -> list[dict]:
    """Metadata only (never a server path)."""
    rows = await evidence.list_for_case(bot, gid, number)
    return [{"id": r["id"], "filename": r["filename"], "content_type": r.get("content_type"), "size": r.get("size") or 0,
             "note": r.get("note"), "added_by": r["added_by"], "added_at": r["added_at"]} for r in rows]


async def case_detail(bot, gid: int, number: int, *, with_evidence: bool) -> dict | None:
    db = bot.db
    case = await db.fetchone("SELECT * FROM cases WHERE guild_id=? AND number=?", (gid, number))
    if not case:
        return None
    (case,) = await decorate(db, gid, [case])
    appeal = await db.fetchone("SELECT id, status, created_at, reviewed_by, reviewed_at, review_note FROM appeals "
                               "WHERE guild_id=? AND case_number=?", (gid, number))
    return {"case": case, "related": await related_cases(bot, gid, case), "notes": await notes_for_case(db, gid, number),
            "audit": await casemgmt.audit_for_case(bot, gid, number, 50), "appeal": appeal,
            "evidence": await evidence_for_case(bot, gid, number) if with_evidence else None}


def _safe_cell(v):
    """Spreadsheet formula injection guard: a text that starts with = + - @ is shown literally."""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


def export_cases(rows: list[dict], fmt: str) -> tuple[str, str, str]:
    """-> (body, content_type, extension). Only whitelisted columns leave the server."""
    rows = rows[:EXPORT_MAX]
    if fmt == "json":
        return json.dumps([{c: r.get(c) for c in EXPORT_COLS} for r in rows], ensure_ascii=False, indent=1), "application/json", "json"
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(EXPORT_COLS)
    for r in rows:
        w.writerow([_safe_cell(r.get(c)) for c in EXPORT_COLS])
    return buf.getvalue(), "text/csv", "csv"


# ------------------------------------------------------------------ warnings
async def list_warnings(db, gid: int, *, user_id: int | None, moderator_id: int | None, state: str,
                        page: int, size: int) -> tuple[list[dict], int, int]:
    if state not in WARN_STATES:
        state = "active"
    where, p = ["guild_id=?"], [gid]
    if user_id is not None:
        where.append("user_id=?"); p.append(user_id)
    if moderator_id is not None:
        where.append("moderator_id=?"); p.append(moderator_id)
    if state == "active":
        where.append("expired_at IS NULL")
    elif state == "expired":
        where.append("expired_at IS NOT NULL")
    clause = " AND ".join(where)
    total = await db.fetchval(f"SELECT COUNT(*) FROM warns WHERE {clause}", p, 0)
    rows = await db.fetchall(f"SELECT id, user_id, moderator_id, reason, created_at, expired_at FROM warns WHERE {clause} "
                             f"ORDER BY id DESC LIMIT ? OFFSET ?", (*p, size, (max(1, page) - 1) * size))
    days = (await db.get("warn_expiry_config", gid)).get("days") or 0
    for r in rows:
        r["expires_at"] = warnexpiry.expires_at(r["created_at"] or 0, days) if r["expired_at"] is None else None
    active_total = await db.fetchval("SELECT COUNT(*) FROM warns WHERE guild_id=? AND expired_at IS NULL", (gid,), 0)
    return rows, total, active_total


async def remove_warning(bot, gid: int, wid: int, actor_id: int, actor_name: str | None, reason) -> tuple[bool, str]:
    """Hard-delete one warning (same as the old dashboard button) + re-arm escalation + append-only audit WITH the old row."""
    reason = reason.strip() if isinstance(reason, str) else ""
    if len(reason) < 3 or len(reason) > 500:
        return False, "Give a reason for removing the warning (3-500 characters)."
    row = await bot.db.fetchone("SELECT * FROM warns WHERE guild_id=? AND id=?", (gid, wid))
    if not row:
        return False, "That warning doesn't exist (maybe someone already removed it)."
    await bot.db.execute("DELETE FROM warns WHERE guild_id=? AND id=?", (gid, wid))
    try:
        await escalation.rearm(bot, gid, row["user_id"], await warnexpiry.count_active(bot, gid, row["user_id"]))
    except Exception:
        pass
    try:
        await modauditlog.record(bot.db, gid, actor_id, "warn_remove", actor_name=actor_name, target_id=row["user_id"],
                                 reason=reason, previous=row)
    except Exception:
        pass
    return True, "Warning removed."


# ------------------------------------------------------------------ escalation + expiry settings
def rule_out(r: dict) -> dict:
    return {"threshold": r["threshold"], "action": r["action"], "duration": r.get("duration"),
            "description": escalation.describe_rule(r), "duration_text": human_duration(r["duration"]) if r.get("duration") else None}


async def get_settings(bot, gid: int) -> dict:
    rules = await escalation.get_rules(bot, gid)
    cfg = await warnexpiry.get_config(bot, gid)
    days = cfg.get("days") or 0
    return {"enabled": await escalation.is_enabled(bot, gid), "rules": [rule_out(r) for r in rules],
            "limits": {"max_rules": escalation.MAX_RULES, "max_threshold": escalation.MAX_THRESHOLD,
                       "max_timeout_days": escalation.MAX_TIMEOUT // 86400, "actions": list(escalation.ACTIONS),
                       "max_expiry_days": warnexpiry.MAX_DAYS},
            "expiry": {"days": days, "notify": bool(cfg.get("notify", 1)),
                       "pending": await warnexpiry.pending_count(bot, gid, days) if days else 0}}


def _duration(value) -> tuple[int | None, str | None]:
    if value in (None, "", 0):
        return None, None
    if isinstance(value, bool):
        return None, "Duration not understood."
    if isinstance(value, int):
        return (value, None) if value > 0 else (None, "Duration not understood.")
    secs = parse_duration(str(value)) if isinstance(value, str) else None
    return (secs, None) if secs else (None, "Duration not understood. Use 30m, 12h or 7d.")


async def upsert_rule(bot, gid: int, actor_id: int, threshold, action, duration) -> tuple[bool, str, dict | None]:
    if not isinstance(threshold, int) or isinstance(threshold, bool):
        return False, "The threshold must be a whole number.", None
    secs, bad = _duration(duration)
    if bad:
        return False, bad, None
    problem = escalation.validate_rule(threshold, action if isinstance(action, str) else "", secs)
    if problem:
        return False, problem, None
    old = await bot.db.fetchone("SELECT action, duration FROM escalation_rules WHERE guild_id=? AND threshold=?", (gid, threshold))
    if not old and await bot.db.fetchval("SELECT COUNT(*) FROM escalation_rules WHERE guild_id=?", (gid,), 0) >= escalation.MAX_RULES:
        return False, f"At most {escalation.MAX_RULES} thresholds per server.", None
    await bot.db.execute(
        "INSERT INTO escalation_rules (guild_id, threshold, action, duration, created_by, created_at) VALUES (?,?,?,?,?,?) "
        "ON CONFLICT(guild_id, threshold) DO UPDATE SET action=excluded.action, duration=excluded.duration, created_by=excluded.created_by",
        (gid, threshold, action, secs, actor_id, int(time.time())))
    return True, "Threshold updated." if old else "Threshold added.", {"previous": old, "new": {"threshold": threshold, "action": action, "duration": secs}}


async def delete_rule(bot, gid: int, threshold) -> tuple[bool, str, dict | None]:
    row = await bot.db.fetchone("SELECT * FROM escalation_rules WHERE guild_id=? AND threshold=?", (gid, threshold)) \
        if isinstance(threshold, int) and not isinstance(threshold, bool) else None
    if not row:
        return False, "There is no threshold with that number.", None
    await bot.db.execute("DELETE FROM escalation_rules WHERE id=?", (row["id"],))
    note = ""
    if not await bot.db.fetchval("SELECT COUNT(*) FROM escalation_rules WHERE guild_id=?", (gid,), 0) and await escalation.is_enabled(bot, gid):
        await bot.db.set("escalation_config", gid, enabled=0)
        note = " No thresholds are left, so automatic escalation was turned off."
    return True, "Threshold removed." + note, {"previous": row}


async def set_enabled(bot, gid: int, enabled) -> tuple[bool, str]:
    if not isinstance(enabled, bool):
        return False, "enabled must be true or false."
    if enabled and not await escalation.get_rules(bot, gid):
        return False, "Add at least one threshold first."
    await bot.db.set("escalation_config", gid, enabled=int(enabled))
    return True, "Automatic escalation is ON." if enabled else "Automatic escalation is OFF."


async def set_expiry(bot, gid: int, days, notify) -> tuple[bool, str]:
    problem = warnexpiry.validate_days(days)
    if problem:
        return False, problem
    values = {"days": days}
    if notify is not None:
        if not isinstance(notify, bool):
            return False, "notify must be true or false."
        values["notify"] = int(notify)
    await bot.db.set("warn_expiry_config", gid, **values)
    return True, "Warnings never expire." if days == 0 else f"Warnings now expire after {days} day(s)."

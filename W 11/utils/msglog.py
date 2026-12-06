"""Opt-in, retention-limited message log for the Moderation V2 Message Manager (Phase 4).

Privacy by design: nothing is recorded unless an administrator turns it on for that server
(`msglog_settings.enabled`, default OFF). Text is kept `retention_days` (default 14, 1..90) and then
pruned, unless staff PRESERVED the message as evidence. No Discord objects here: pure SQL + small helpers,
so it is testable without Discord. Attachment files are never stored, only name + size.
"""
from __future__ import annotations

import json
import time

DEFAULT_RETENTION = 14
MIN_RETENTION, MAX_RETENTION = 1, 90
MAX_CONTENT = 4000
MAX_ATTACHMENTS = 10
MAX_SELECTION = 200            # one delete / purge / preserve request
MAX_REASON = 500
STATES = ("all", "deleted", "edited", "preserved", "staff_deleted")

_ENABLED: dict[int, tuple[bool, float]] = {}      # guild -> (enabled, checked_at): the listener runs on EVERY message
_TTL = 30.0


def _like(s: str) -> str:
    return "%" + s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def clamp_retention(v) -> int | None:
    """None if `v` isn't a whole number in range (bools are rejected)."""
    if isinstance(v, bool) or not isinstance(v, int):
        return None
    return v if MIN_RETENTION <= v <= MAX_RETENTION else None


# ----------------------------------------------------------------------------- settings
async def get_settings(db, guild_id: int) -> dict:
    row = await db.fetchone("SELECT * FROM msglog_settings WHERE guild_id=?", (guild_id,))
    if not row:
        return {"enabled": False, "retention_days": DEFAULT_RETENTION, "updated_by": None, "updated_at": None}
    return {"enabled": bool(row["enabled"]), "retention_days": row["retention_days"] or DEFAULT_RETENTION,
            "updated_by": row["updated_by"], "updated_at": row["updated_at"] or None}


async def set_settings(db, guild_id: int, *, enabled: bool | None = None, retention_days: int | None = None,
                       by: int | None = None) -> dict:
    cur = await get_settings(db, guild_id)
    en = cur["enabled"] if enabled is None else bool(enabled)
    days = cur["retention_days"] if retention_days is None else retention_days
    await db.execute(
        "INSERT INTO msglog_settings (guild_id, enabled, retention_days, updated_by, updated_at) VALUES (?,?,?,?,?) "
        "ON CONFLICT(guild_id) DO UPDATE SET enabled=excluded.enabled, retention_days=excluded.retention_days, "
        "updated_by=excluded.updated_by, updated_at=excluded.updated_at",
        (guild_id, int(en), days, by, int(time.time())))
    _ENABLED[guild_id] = (en, time.monotonic())
    return await get_settings(db, guild_id)


async def is_enabled(db, guild_id: int) -> bool:
    hit = _ENABLED.get(guild_id)
    if hit and time.monotonic() - hit[1] < _TTL:
        return hit[0]
    row = await db.fetchval("SELECT enabled FROM msglog_settings WHERE guild_id=?", (guild_id,), 0)
    _ENABLED[guild_id] = (bool(row), time.monotonic())
    return bool(row)


# ----------------------------------------------------------------------------- capture
def clean_attachments(atts) -> str | None:
    """JSON [{name,size}] (names only, no URLs), or None."""
    out = []
    for a in list(atts or [])[:MAX_ATTACHMENTS]:
        name = str(getattr(a, "filename", None) or "file")[:100]
        size = getattr(a, "size", 0)
        out.append({"name": name, "size": size if isinstance(size, int) and not isinstance(size, bool) else 0})
    return json.dumps(out, ensure_ascii=False) if out else None


async def record_message(db, guild_id: int, channel_id: int, message_id: int, user_id: int, author_name: str | None,
                         content: str | None, attachments_json: str | None, created_at: int | None = None) -> bool:
    """Idempotent (a message is recorded once). Callers check `is_enabled` first."""
    n = await db.fetchval("SELECT COUNT(*) FROM messages_log WHERE guild_id=? AND message_id=?", (guild_id, message_id), 0)
    if n:
        return False
    await db.execute(
        "INSERT OR IGNORE INTO messages_log (guild_id, channel_id, message_id, user_id, author_name, content, attachments, created_at) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (guild_id, channel_id, message_id, user_id, (author_name or "")[:100] or None, (content or "")[:MAX_CONTENT],
         attachments_json, created_at or int(time.time())))
    return True


async def record_edit(db, guild_id: int, message_id: int, new_content: str | None, edited_at: int | None = None) -> bool:
    """Only for messages already in the log (we never invent history). Keeps the FIRST version in `original`."""
    row = await db.fetchone("SELECT id, content, original FROM messages_log WHERE guild_id=? AND message_id=?", (guild_id, message_id))
    new = (new_content or "")[:MAX_CONTENT]
    if not row or row["content"] == new:
        return False
    await db.execute("UPDATE messages_log SET content=?, original=COALESCE(original, ?), edited_at=? WHERE id=?",
                     (new, row["content"], edited_at or int(time.time()), row["id"]))
    return True


async def mark_deleted(db, guild_id: int, message_ids, when: int | None = None, by: int | None = None) -> int:
    """Marks rows deleted (first deletion time wins). `by` only fills deleted_by when it is still empty."""
    ids = [int(i) for i in message_ids][:1000]
    if not ids:
        return 0
    marks = ",".join("?" * len(ids))
    await db.execute(
        f"UPDATE messages_log SET deleted_at=COALESCE(deleted_at, ?), deleted_by=COALESCE(deleted_by, ?) "
        f"WHERE guild_id=? AND message_id IN ({marks})", (when or int(time.time()), by, guild_id, *ids))
    return len(ids)


# ----------------------------------------------------------------------------- reading
def _where(guild_id: int, *, q=None, user_id=None, channel_id=None, state="all", case_number=None, since=None, until=None):
    where, p = ["guild_id=?"], [guild_id]
    if q:
        where.append("(content LIKE ? ESCAPE '\\' OR original LIKE ? ESCAPE '\\')"); p += [_like(q), _like(q)]
    if user_id:
        where.append("user_id=?"); p.append(user_id)
    if channel_id:
        where.append("channel_id=?"); p.append(channel_id)
    if case_number:
        where.append("case_number=?"); p.append(case_number)
    if since:
        where.append("created_at>=?"); p.append(since)
    if until:
        where.append("created_at<=?"); p.append(until)
    if state == "deleted":
        where.append("deleted_at IS NOT NULL")
    elif state == "staff_deleted":
        where.append("deleted_by IS NOT NULL")
    elif state == "edited":
        where.append("edited_at IS NOT NULL")
    elif state == "preserved":
        where.append("preserved=1")
    return " AND ".join(where), p


def shape(r: dict) -> dict:
    """API row: ids as strings (JS safe), attachments decoded."""
    try:
        atts = json.loads(r["attachments"]) if r.get("attachments") else []
    except (TypeError, ValueError):
        atts = []
    return {"id": r["id"], "message_id": str(r["message_id"]), "channel_id": str(r["channel_id"]), "user_id": str(r["user_id"]),
            "author_name": r.get("author_name"), "content": r.get("content") or "", "original": r.get("original"),
            "attachments": atts, "created_at": r["created_at"], "edited_at": r.get("edited_at"), "deleted_at": r.get("deleted_at"),
            "deleted_by": str(r["deleted_by"]) if r.get("deleted_by") else None, "preserved": bool(r.get("preserved")),
            "preserved_by": str(r["preserved_by"]) if r.get("preserved_by") else None, "preserved_at": r.get("preserved_at"),
            "case_number": r.get("case_number"), "reason": r.get("reason")}


async def search(db, guild_id: int, *, page: int = 1, size: int = 25, **flt) -> tuple[list[dict], int]:
    w, p = _where(guild_id, **flt)
    total = await db.fetchval(f"SELECT COUNT(*) FROM messages_log WHERE {w}", p, 0)
    rows = await db.fetchall(f"SELECT * FROM messages_log WHERE {w} ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
                             (*p, size, max(0, page - 1) * size))
    return [shape(r) for r in rows], total


async def recent_for_user(db, guild_id: int, user_id: int, limit: int = 20) -> tuple[list[dict], int]:
    return await search(db, guild_id, page=1, size=limit, user_id=user_id)


async def stats(db, guild_id: int) -> dict:
    row = await db.fetchone(
        "SELECT COUNT(*) AS n, MIN(created_at) AS oldest, SUM(preserved) AS pres, "
        "SUM(CASE WHEN deleted_at IS NOT NULL THEN 1 ELSE 0 END) AS deleted FROM messages_log WHERE guild_id=?", (guild_id,))
    return {"total": row["n"] or 0, "oldest": row["oldest"], "preserved": row["pres"] or 0, "deleted": row["deleted"] or 0}


async def resolve_selection(db, guild_id: int, *, ids=None, flt: dict | None = None, limit: int = MAX_SELECTION,
                            include_deleted: bool = False) -> tuple[list[dict], bool]:
    """Rows a staff request refers to: explicit message ids OR a filter. Always this server only.
    Returns (rows, truncated). Rows already deleted from Discord are excluded unless include_deleted."""
    if ids is not None:
        clean = []
        for i in ids:
            try:
                n = int(i)
            except (TypeError, ValueError):
                continue
            if n > 0 and n not in clean:
                clean.append(n)
        clean = clean[:limit + 1]
        if not clean:
            return [], False
        marks = ",".join("?" * len(clean))
        extra = "" if include_deleted else " AND deleted_at IS NULL"
        rows = await db.fetchall(f"SELECT * FROM messages_log WHERE guild_id=? AND message_id IN ({marks}){extra} ORDER BY created_at DESC",
                                 (guild_id, *clean))
    else:
        w, p = _where(guild_id, **(flt or {}))
        if not include_deleted:
            w += " AND deleted_at IS NULL"
        rows = await db.fetchall(f"SELECT * FROM messages_log WHERE {w} ORDER BY created_at DESC LIMIT ?", (*p, limit + 1))
    return rows[:limit], len(rows) > limit


# ----------------------------------------------------------------------------- evidence + maintenance
async def preserve(db, guild_id: int, message_ids, by: int, case_number: int | None = None, reason: str | None = None) -> int:
    ids = [int(i) for i in message_ids][:MAX_SELECTION]
    if not ids:
        return 0
    marks = ",".join("?" * len(ids))
    await db.execute(
        f"UPDATE messages_log SET preserved=1, preserved_by=COALESCE(preserved_by, ?), preserved_at=COALESCE(preserved_at, ?), "
        f"case_number=COALESCE(?, case_number), reason=COALESCE(?, reason) WHERE guild_id=? AND message_id IN ({marks})",
        (by, int(time.time()), case_number, (reason or None) and reason[:MAX_REASON], guild_id, *ids))
    return await db.fetchval(f"SELECT COUNT(*) FROM messages_log WHERE guild_id=? AND preserved=1 AND message_id IN ({marks})", (guild_id, *ids), 0)


async def release(db, guild_id: int, message_ids) -> int:
    """Back to normal retention (it is pruned once older than the retention window). The case link is kept."""
    ids = [int(i) for i in message_ids][:MAX_SELECTION]
    if not ids:
        return 0
    marks = ",".join("?" * len(ids))
    before = await db.fetchval(f"SELECT COUNT(*) FROM messages_log WHERE guild_id=? AND preserved=1 AND message_id IN ({marks})", (guild_id, *ids), 0)
    await db.execute(f"UPDATE messages_log SET preserved=0 WHERE guild_id=? AND message_id IN ({marks})", (guild_id, *ids))
    return before


async def prune(db, now: int | None = None) -> int:
    """Removes unpreserved rows older than each server's retention. Runs even when logging is switched off."""
    now = now or int(time.time())
    removed = 0
    for s in await db.fetchall("SELECT guild_id, retention_days FROM msglog_settings"):
        days = clamp_retention(s["retention_days"]) or DEFAULT_RETENTION
        cutoff = now - days * 86400
        n = await db.fetchval("SELECT COUNT(*) FROM messages_log WHERE guild_id=? AND preserved=0 AND created_at<?", (s["guild_id"], cutoff), 0)
        if n:
            await db.execute("DELETE FROM messages_log WHERE guild_id=? AND preserved=0 AND created_at<?", (s["guild_id"], cutoff))
            removed += n
    return removed


async def clear_unpreserved(db, guild_id: int) -> int:
    n = await db.fetchval("SELECT COUNT(*) FROM messages_log WHERE guild_id=? AND preserved=0", (guild_id,), 0)
    if n:
        await db.execute("DELETE FROM messages_log WHERE guild_id=? AND preserved=0", (guild_id,))
    return n

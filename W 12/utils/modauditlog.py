"""Append-only moderator audit log (Moderation V2, Phase 1).

`record()` is the ONLY writer. There is deliberately no update / delete function, the web
layer exposes no such route, and SQLite triggers (schema.sql) abort UPDATE and DELETE.
`previous_state` / `new_state` are stored as JSON text.
"""
from __future__ import annotations

import json
import time
from typing import Any

ACTIONS = (
    "warn", "warn_remove", "timeout", "untimeout", "kick", "ban", "unban", "tempban", "softban",
    "quarantine", "unquarantine", "voice_disconnect", "role_change", "nickname_change", "message_delete", "bulk_delete", "message_preserve", "message_release", "messages_settings",
    "channel_lock", "channel_unlock", "server_lockdown", "server_unlock",
    "report_handle", "appeal_decision", "case_edit", "case_void", "case_restore", "evidence_change",
    "watchlist_change", "note_change", "permissions_change", "automod_change",
    "case_export", "request_handle", "escalation_change", "join_import", "slowmode_change", "newmember_restriction", "announcement_change", "panel_change", "onboarding_change", "members_export", "automation_change",
)
MAX_TEXT = 1000


def _js(v: Any) -> str | None:
    if v is None:
        return None
    try:
        s = json.dumps(v, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        s = json.dumps(str(v))
    return s[:4000]


async def record(db, guild_id: int, actor_id: int, action: str, *, actor_name: str | None = None,
                 target_id: int | None = None, target_name: str | None = None,
                 case_number: int | None = None, reason: str | None = None,
                 previous: Any = None, new: Any = None, source: str = "dashboard") -> int:
    """Append one entry. Raises ValueError for an unknown action so typos can't create junk kinds."""
    if action not in ACTIONS:
        raise ValueError(f"unknown audit action {action!r}")
    return await db.execute(
        "INSERT INTO mod_audit (guild_id, actor_id, actor_name, action, target_id, target_name, "
        "case_number, reason, previous_state, new_state, source, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (guild_id, actor_id, (actor_name or None) and actor_name[:100], action, target_id,
         (target_name or None) and target_name[:100], case_number,
         (reason or None) and reason[:MAX_TEXT], _js(previous), _js(new), source, int(time.time())))


def _like(s: str) -> str:
    return "%" + s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


async def list_entries(db, guild_id: int, page: int, size: int, *, actor_id: int | None = None,
                       action: str | None = None, target_id: int | None = None,
                       case_number: int | None = None, text: str | None = None,
                       since: int | None = None, until: int | None = None) -> tuple[list[dict], int]:
    where, params = ["guild_id=?"], [guild_id]
    if actor_id:
        where.append("actor_id=?"); params.append(actor_id)
    if action:
        where.append("action=?"); params.append(action)
    if target_id:
        where.append("target_id=?"); params.append(target_id)
    if case_number:
        where.append("case_number=?"); params.append(case_number)
    if since is not None:
        where.append("created_at>=?"); params.append(since)
    if until is not None:
        where.append("created_at<=?"); params.append(until)
    if text:
        where.append("(reason LIKE ? ESCAPE '\\' OR actor_name LIKE ? ESCAPE '\\' OR target_name LIKE ? ESCAPE '\\')")
        params += [_like(text)] * 3
    clause = " AND ".join(where)
    total = await db.fetchval(f"SELECT COUNT(*) FROM mod_audit WHERE {clause}", params, 0)
    rows = await db.fetchall(
        f"SELECT * FROM mod_audit WHERE {clause} ORDER BY id DESC LIMIT ? OFFSET ?",
        (*params, size, max(0, page - 1) * size))
    for r in rows:
        for k in ("previous_state", "new_state"):
            if r.get(k):
                try:
                    r[k] = json.loads(r[k])
                except ValueError:
                    pass
    return rows, total

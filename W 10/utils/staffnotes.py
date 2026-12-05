"""Moderation V2 / Phase 6b: staff notes on top of the EXISTING `notes` table (/nota data).

Pure SQL, no Discord. Adding a note is the same INSERT the /nota command does. Editing or deleting
keeps the old text in `note_edits` (append-only). Authors manage their own notes; anyone else's
needs the `notes.manage` capability (checked by the API).
"""
from __future__ import annotations

import time

MAX_NOTE = 900          # same limit as /nota
MAX_REASON = 500
PER_PAGE = 25


def _like(s: str) -> str:
    return "%" + s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def clean(v, limit: int) -> str:
    return v.strip()[:limit] if isinstance(v, str) else ""


_SEL = ("SELECT n.id, n.user_id, n.author_id, n.content, n.created_at, "
        "(SELECT MAX(created_at) FROM note_edits e WHERE e.note_id = n.id AND e.guild_id = n.guild_id AND e.action='edit') AS edited_at "
        "FROM notes n")


async def list_notes(db, guild_id: int, *, q: str | None = None, user_id: int | None = None,
                     author_id: int | None = None, page: int = 1) -> tuple[list[dict], int]:
    where, params = ["n.guild_id=?"], [guild_id]
    if user_id:
        where.append("n.user_id=?"); params.append(user_id)
    if author_id:
        where.append("n.author_id=?"); params.append(author_id)
    if q:
        where.append("n.content LIKE ? ESCAPE '\\'"); params.append(_like(q[:100]))
    clause = " AND ".join(where)
    total = await db.fetchval(f"SELECT COUNT(*) FROM notes n WHERE {clause}", params, 0)
    rows = await db.fetchall(f"{_SEL} WHERE {clause} ORDER BY n.id DESC LIMIT ? OFFSET ?",
                             (*params, PER_PAGE, max(0, int(page) - 1) * PER_PAGE))
    return rows, total


async def get(db, guild_id: int, note_id: int) -> dict | None:
    return await db.fetchone(f"{_SEL} WHERE n.guild_id=? AND n.id=?", (guild_id, note_id))


async def add(db, guild_id: int, user_id: int, author_id: int, content) -> tuple[dict | None, str | None]:
    text = clean(content, MAX_NOTE)
    if not text:
        return None, "A note can't be empty."
    nid = await db.execute("INSERT INTO notes (guild_id, user_id, author_id, content, created_at) VALUES (?,?,?,?,?)",
                           (guild_id, user_id, author_id, text, int(time.time())))
    return await get(db, guild_id, nid), None


async def edit(db, guild_id: int, note_id: int, editor_id: int, content, reason) -> tuple[dict | None, dict | None, str | None]:
    """Returns (new_row, old_row, error)."""
    old = await get(db, guild_id, note_id)
    if not old:
        return None, None, "That note doesn't exist in this server."
    text, why = clean(content, MAX_NOTE), clean(reason, MAX_REASON)
    if not text:
        return None, None, "A note can't be empty."
    if not why:
        return None, None, "A reason is required."
    if text == old["content"]:
        return None, None, "Nothing changed."
    await db.execute("INSERT INTO note_edits (guild_id, note_id, user_id, action, editor_id, old_content, new_content, reason, created_at) "
                     "VALUES (?,?,?,?,?,?,?,?,?)", (guild_id, note_id, old["user_id"], "edit", editor_id, old["content"], text, why, int(time.time())))
    await db.execute("UPDATE notes SET content=? WHERE id=? AND guild_id=?", (text, note_id, guild_id))
    return await get(db, guild_id, note_id), old, None


async def delete(db, guild_id: int, note_id: int, editor_id: int, reason) -> tuple[dict | None, str | None]:
    old = await get(db, guild_id, note_id)
    if not old:
        return None, "That note doesn't exist in this server."
    why = clean(reason, MAX_REASON)
    if not why:
        return None, "A reason is required."
    await db.execute("INSERT INTO note_edits (guild_id, note_id, user_id, action, editor_id, old_content, new_content, reason, created_at) "
                     "VALUES (?,?,?,?,?,?,?,?,?)", (guild_id, note_id, old["user_id"], "delete", editor_id, old["content"], None, why, int(time.time())))
    await db.execute("DELETE FROM notes WHERE id=? AND guild_id=?", (note_id, guild_id))
    return old, None


async def history(db, guild_id: int, note_id: int) -> list[dict]:
    return await db.fetchall("SELECT id, action, editor_id, old_content, new_content, reason, created_at FROM note_edits "
                             "WHERE guild_id=? AND note_id=? ORDER BY id", (guild_id, note_id))

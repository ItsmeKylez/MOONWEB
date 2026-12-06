"""Evidence (screenshots, videos, documents) attached to moderation cases.

Discord attachments are downloaded and stored in data/evidence/ because CDN
URLs expire. Only bytes are stored; they are never executed.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import time
import uuid

import discord

log = logging.getLogger("bot.evidence")

MAX_SIZE = 8 * 1024 * 1024        # 8 MB per file (Discord's upload limit without boost)
MAX_PER_CASE = 10
MAX_NOTE = 200

_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


def safe_filename(name: str | None) -> str:
    """Name without paths or odd characters, with a bounded length."""
    name = os.path.basename((name or "").replace("\\", "/")) or "file"
    name = _SAFE.sub("_", name).strip("._") or "file"
    root, ext = os.path.splitext(name)
    return root[:60] + ext[:10]


def validate_attachment(att) -> str | None:
    """Reason for rejection, or None if the attachment is acceptable."""
    if att is None:
        return "There is no file."
    if att.size <= 0:
        return "The file is empty."
    if att.size > MAX_SIZE:
        return f"El archivo supera el maximo de {MAX_SIZE // (1024 * 1024)} MB."
    return None


def evidence_dir(bot) -> str:
    return os.path.join(os.path.dirname(os.path.abspath(bot.db.path)), "evidence")


def resolve_path(bot, stored_path: str) -> str | None:
    """Absolute path of a stored file, only if it falls INSIDE data/evidence/."""
    base = os.path.realpath(evidence_dir(bot))
    full = os.path.realpath(os.path.join(base, stored_path))
    return full if full.startswith(base + os.sep) else None


async def count_for_case(bot, guild_id: int, case_number: int) -> int:
    return await bot.db.fetchval(
        "SELECT COUNT(*) FROM case_evidence WHERE guild_id=? AND case_number=?",
        (guild_id, case_number), 0)


async def list_for_case(bot, guild_id: int, case_number: int) -> list[dict]:
    return await bot.db.fetchall(
        "SELECT * FROM case_evidence WHERE guild_id=? AND case_number=? ORDER BY id",
        (guild_id, case_number))


async def add(bot, guild_id: int, case_number: int, attachment, added_by: int,
              note: str | None = None) -> tuple[dict | None, str | None]:
    """Downloads and stores an attachment. Returns (row, None) or (None, reason)."""
    problem = validate_attachment(attachment)
    if problem:
        return None, problem
    if await count_for_case(bot, guild_id, case_number) >= MAX_PER_CASE:
        return None, f"Un caso admite como maximo {MAX_PER_CASE} evidencias."
    try:
        data = await attachment.read()
    except discord.HTTPException:
        return None, "I couldn't download the file from Discord."
    if len(data) > MAX_SIZE:
        return None, "The file exceeds the maximum size."

    filename = safe_filename(attachment.filename)
    rel = os.path.join(str(guild_id), f"{case_number}_{uuid.uuid4().hex[:8]}_{filename}")
    full = resolve_path(bot, rel)
    if full is None:
        return None, "Invalid file name."
    try:
        await asyncio.to_thread(_write, full, data)
    except OSError:
        log.exception("Could not save the evidence %s", rel)
        return None, "I couldn't save the file to the bot's disk."

    note = (note or "").strip()[:MAX_NOTE] or None
    row_id = await bot.db.execute(
        "INSERT INTO case_evidence (guild_id, case_number, filename, stored_path, "
        "content_type, size, note, added_by, added_at) VALUES (?,?,?,?,?,?,?,?,?)",
        (guild_id, case_number, filename, rel, getattr(attachment, "content_type", None),
         len(data), note, added_by, int(time.time())))
    row = await bot.db.fetchone("SELECT * FROM case_evidence WHERE id=?", (row_id,))
    return row, None


def _write(path: str, data: bytes) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)


async def remove(bot, guild_id: int, evidence_id: int) -> bool:
    """Deletes the row and the file. False if it doesn't exist in that server."""
    row = await bot.db.fetchone(
        "SELECT * FROM case_evidence WHERE id=? AND guild_id=?", (evidence_id, guild_id))
    if not row:
        return False
    await bot.db.execute("DELETE FROM case_evidence WHERE id=?", (evidence_id,))
    full = resolve_path(bot, row["stored_path"])
    if full:
        try:
            await asyncio.to_thread(os.remove, full)
        except OSError:
            pass
    return True


async def attach_on_action(bot, guild_id: int, case_number: int, attachment,
                           moderator_id: int) -> str:
    """Used by /warn, /ban, /kick and /timeout. Returns a line for the
    reply ('' if there was no attachment). A failure here never undoes the sanction."""
    if attachment is None:
        return ""
    row, err = await add(bot, guild_id, case_number, attachment, moderator_id)
    if err:
        return f"\n⚠️ Evidencia no guardada: {err}"
    return f"\n📎 Evidencia #{row['id']} guardada en el caso."

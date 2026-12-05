"""Import of OLD join history from a join-log channel (additive; Moderation V2, phase 6 extra).

Before phase 2a the bot did not store joins. It did, however, post a "Miembro nuevo" embed in the join-log
channel, and (depending on the version) that embed named the invite used. This module reads those embeds
back and stores them in the SAME tables the live tracker uses (`member_invites`, `member_events`), so the
member profile shows them. Nothing is invented:

* only embeds posted BY THE BOT itself are read (a user cannot forge history by posting a look-alike);
* a join with no invite field is imported as `unknown` (the join is known, the invite is not);
* a named invite is imported as `likely`, never `exact` - the old code asserted it without the safeguards
  the live tracker has, and the profile says where the row came from;
* a row is skipped when the member already has a recorded join within 10 minutes of that time,
  so running the import twice, or over a period the live tracker already covers, adds nothing.

Pure SQL + duck-typed message objects (no discord.py import): easy to test with fakes.
"""

from __future__ import annotations

import json
import re
from typing import Any

from utils import membertrack

JOIN_TITLES = ("miembro nuevo", "new member")        # title the old join log used (Spanish) + English fallback
F_USED = "invitacion usada"                           # field: `code` de <@id> (`name` · `id`)
F_UNSURE = "invitacion (no concluyente)"              # field: "likely: `a`, `b`"
F_BOT = "bot añadido por"                             # bot joins are not imported
DUP_WINDOW = 600                                      # seconds
DEFAULT_LIMIT = 5000
MAX_LIMIT = 20000
SAMPLE = 50

_AUTHOR_ID = re.compile(r"\((\d{1,22})\)\s*$")
_CODE = re.compile(r"`([A-Za-z0-9_-]{2,40})`")
_MENTION = re.compile(r"<@!?(\d{1,22})>")
_ID_TICKS = re.compile(r"·\s*`(\d{1,22})`")


def clamp_limit(v) -> int | None:
    """None = invalid. Whole numbers 1..MAX_LIMIT; a missing value is the default."""
    if v is None:
        return DEFAULT_LIMIT
    if isinstance(v, bool) or not isinstance(v, int) or not (1 <= v <= MAX_LIMIT):
        return None
    return v


def parse_join_embed(title: str | None, author_name: str | None, fields: list[tuple[str, str]],
                     when: int) -> dict | None:
    """One embed -> entry dict, or None when it is not a human join. `fields` = [(name, value)]."""
    if (title or "").strip().lower() not in JOIN_TITLES:
        return None
    m = _AUTHOR_ID.search(author_name or "")
    if not m:
        return None
    names = {(n or "").strip().lower(): (v or "") for n, v in fields}
    if F_BOT in names:
        return None
    user_id = int(m.group(1))
    code = inviter = None
    cands: list[str] = []
    conf, reason = "unknown", "Imported from the old join log: it did not name an invite."
    if F_USED in names:
        v = names[F_USED]
        c = _CODE.search(v)
        if c:
            code = c.group(1)
            im = _MENTION.search(v) or _ID_TICKS.search(v)
            inviter = int(im.group(1)) if im else None
            conf = "likely"
            reason = ("Imported from the old join log. The bot named this invite at the time, but it was not "
                      "verified the way live tracking does it.")
    elif F_UNSURE in names:
        v = names[F_UNSURE]
        cands = _CODE.findall(v)[:5]
        word = v.split(":", 1)[0].strip().lower()
        conf = word if word in ("likely", "ambiguous") else "ambiguous"
        reason = "Imported from the old join log, which marked this invite as not conclusive."
        if conf == "likely" and len(cands) == 1:
            code = cands[0]
    return {"user_id": user_id, "joined_at": int(when), "code": code, "inviter_id": inviter,
            "confidence": conf, "reason": reason, "candidates": cands}


def parse_message(msg, bot_id: int) -> dict | None:
    """A (duck-typed) Discord message -> entry. Only the bot's own embeds count."""
    author = getattr(msg, "author", None)
    if author is None or getattr(author, "id", None) != bot_id:
        return None
    ts = getattr(msg, "created_at", None)
    for e in getattr(msg, "embeds", None) or []:
        when = ts or getattr(e, "timestamp", None)
        if when is None:
            continue
        a = getattr(e, "author", None)
        fields = [(getattr(f, "name", ""), getattr(f, "value", "")) for f in (getattr(e, "fields", None) or [])]
        ent = parse_join_embed(getattr(e, "title", None), getattr(a, "name", None) if a else None, fields,
                               int(when.timestamp()))
        if ent:
            ent["message_id"] = getattr(msg, "id", None)
            return ent
    return None


async def scan(channel, bot_id: int, limit: int = DEFAULT_LIMIT) -> dict:
    """Walk the channel history newest -> oldest (read only). Returns {scanned, entries, reached_limit}."""
    entries, scanned = [], 0
    async for msg in channel.history(limit=limit, oldest_first=False):
        scanned += 1
        ent = parse_message(msg, bot_id)
        if ent:
            entries.append(ent)
    return {"scanned": scanned, "entries": entries, "reached_limit": scanned >= limit}


async def plan(db, guild_id: int, scanned: dict) -> dict:
    """Decide what would be written. Writes nothing."""
    todo, seen, skipped_existing, skipped_dup = [], set(), 0, 0
    for ent in scanned["entries"]:
        if ent.get("message_id") in seen:
            skipped_dup += 1
            continue
        seen.add(ent.get("message_id"))
        n = await db.fetchval(
            "SELECT COUNT(*) FROM member_invites WHERE guild_id=? AND user_id=? AND joined_at BETWEEN ? AND ?",
            (guild_id, ent["user_id"], ent["joined_at"] - DUP_WINDOW, ent["joined_at"] + DUP_WINDOW), 0)
        if n:
            skipped_existing += 1
            continue
        todo.append(ent)
    todo.sort(key=lambda e: e["joined_at"])
    # the same member twice within the window inside one scan: keep the first only
    uniq, last = [], {}
    for ent in todo:
        prev = last.get(ent["user_id"])
        if prev is not None and abs(ent["joined_at"] - prev) <= DUP_WINDOW:
            skipped_dup += 1
            continue
        last[ent["user_id"]] = ent["joined_at"]
        uniq.append(ent)
    by_conf = {"likely": 0, "ambiguous": 0, "unknown": 0}
    for e in uniq:
        by_conf[e["confidence"]] += 1
    return {"scanned": scanned["scanned"], "found": len(scanned["entries"]), "importable": len(uniq),
            "skipped_existing": skipped_existing, "skipped_duplicate": skipped_dup, "by_confidence": by_conf,
            "reached_limit": scanned["reached_limit"], "items": uniq,
            "oldest": uniq[0]["joined_at"] if uniq else None, "newest": uniq[-1]["joined_at"] if uniq else None}


async def apply(db, guild_id: int, p: dict, channel_id: int | None = None) -> int:
    """Write the planned rows. Returns how many joins were imported."""
    n = 0
    for e in p["items"]:
        await db.execute(
            "INSERT INTO member_invites (guild_id,user_id,joined_at,code,inviter_id,confidence,reason,candidates) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (guild_id, e["user_id"], e["joined_at"], e["code"], e["inviter_id"], e["confidence"], e["reason"],
             json.dumps(e["candidates"]) if e["candidates"] else None))
        has_event = await db.fetchval(
            "SELECT COUNT(*) FROM member_events WHERE guild_id=? AND user_id=? AND kind='join' "
            "AND created_at BETWEEN ? AND ?",
            (guild_id, e["user_id"], e["joined_at"] - DUP_WINDOW, e["joined_at"] + DUP_WINDOW), 0)
        if not has_event:
            await membertrack.record_event(db, guild_id, e["user_id"], "join", channel_id=channel_id,
                                           data={"imported": True, "source": "join_log"}, at=e["joined_at"])
        n += 1
    return n


def public_item(e: dict) -> dict[str, Any]:
    """JSON-safe row for the API (ids as strings)."""
    return {"user_id": str(e["user_id"]), "joined_at": e["joined_at"], "code": e["code"],
            "inviter_id": str(e["inviter_id"]) if e["inviter_id"] else None, "confidence": e["confidence"]}

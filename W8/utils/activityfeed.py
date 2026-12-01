"""Server Activity Feed core (Feature 2).

One chronological stream built at READ time from stores that already exist (member_events, cases, tickets) plus
`activity_events` (channel / role / invite changes, recorded by cogs/activityfeed.py). Nothing is duplicated and no
message text is ever stored or shown. Pure DB code: no Discord import.
Key = "<source><id>" (m member_events, c cases, t ticket, a activity_events); order = (created_at, key) DESC.
"""
from __future__ import annotations

import json
import re
import time

from . import modlog

ACTIVITY_DAYS = 90
MAX_DATA = 600
SERVER_KINDS = ("channel_create", "channel_delete", "channel_update", "role_create", "role_delete", "role_update",
                "invite_create", "invite_delete")
CATEGORIES = {
    "members": ("join", "leave", "role_add", "role_remove", "nickname", "verified"),
    "voice": ("voice_join", "voice_leave", "voice_move"),
    "messages": ("message_delete", "message_edit"),
    "moderation": (),                                   # every case action
    "tickets": ("ticket_open", "ticket_close"),
    "server": SERVER_KINDS,
}
CATEGORY_LABELS = {"members": "Members", "voice": "Voice", "messages": "Messages", "moderation": "Moderation",
                   "tickets": "Tickets", "server": "Server changes"}
KIND_LABELS = {
    "join": "Member joined", "leave": "Member left", "role_add": "Role added", "role_remove": "Role removed",
    "nickname": "Nickname changed", "verified": "Member verified", "voice_join": "Joined voice",
    "voice_leave": "Left voice", "voice_move": "Moved voice channel", "message_delete": "Message deleted",
    "message_edit": "Message edited", "ticket_open": "Ticket opened", "ticket_close": "Ticket closed",
    "channel_create": "Channel created", "channel_delete": "Channel deleted", "channel_update": "Channel changed",
    "role_create": "Role created", "role_delete": "Role deleted", "role_update": "Role changed",
    "invite_create": "Invite created", "invite_delete": "Invite deleted",
}
_CAT_OF = {k: c for c, ks in CATEGORIES.items() for k in ks}


def category_of(kind: str, source: str) -> str:
    return "moderation" if source == "c" else _CAT_OF.get(kind, "server")


def _js(v) -> str | None:
    if v is None:
        return None
    s = json.dumps(v, ensure_ascii=False, default=str)
    return s if len(s) <= MAX_DATA else json.dumps({"truncated": True})


async def record(db, guild_id: int, kind: str, *, subject_id: int | None = None, subject_name: str | None = None,
                 actor_id: int | None = None, data=None, at: int | None = None) -> None:
    if kind not in SERVER_KINDS:
        raise ValueError(f"unknown activity kind {kind!r}")
    await db.execute(
        "INSERT INTO activity_events (guild_id,kind,subject_id,subject_name,actor_id,data,created_at) VALUES (?,?,?,?,?,?,?)",
        (guild_id, kind, subject_id, (subject_name or "")[:100] or None, actor_id, _js(data), at or int(time.time())))


def channel_changes(before, after) -> list[str]:
    """Human-readable differences between two channel objects (duck-typed, pure)."""
    out = []
    if before.name != after.name:
        out.append(f"name: {before.name} -> {after.name}")
    for attr, label in (("topic", "topic changed"), ("nsfw", "age restriction changed"),
                        ("slowmode_delay", "slowmode changed"), ("bitrate", "bitrate changed"),
                        ("user_limit", "user limit changed")):
        if getattr(before, attr, None) != getattr(after, attr, None):
            out.append(label)
    bc, ac = getattr(before, "category", None), getattr(after, "category", None)
    if (bc.id if bc else None) != (ac.id if ac else None):
        out.append("moved to another category")
    return out


def role_changes(before, after) -> list[str]:
    out = []
    if before.name != after.name:
        out.append(f"name: {before.name} -> {after.name}")
    if before.colour != after.colour if hasattr(before, "colour") else getattr(before, "color", None) != getattr(after, "color", None):
        out.append("colour changed")
    if before.permissions != after.permissions:
        out.append("permissions changed")
    for attr, label in (("hoist", "shown separately changed"), ("mentionable", "mentionable changed")):
        if getattr(before, attr, None) != getattr(after, attr, None):
            out.append(label)
    return out


async def prune(db, now: int | None = None) -> int:
    cutoff = (now or int(time.time())) - ACTIVITY_DAYS * 86400
    n = await db.fetchval("SELECT COUNT(*) FROM activity_events WHERE created_at<?", (cutoff,), 0)
    if n:
        await db.execute("DELETE FROM activity_events WHERE created_at<?", (cutoff,))
    return n


def parse_categories(raw: str | None) -> tuple[list[str] | None, str | None]:
    """'members,voice' -> (['members','voice'], None). Unknown name -> error. None/'' -> all."""
    if not raw:
        return list(CATEGORIES), None
    names = [x.strip() for x in raw.split(",") if x.strip()]
    if not names or any(n not in CATEGORIES for n in names) or len(names) > len(CATEGORIES):
        return None, "Unknown category."
    return list(dict.fromkeys(names)), None


def _sel(key, ts, src, kind, uid, aid, ref, nm, dt, frm, where) -> str:
    return (f"SELECT {key} AS k, {ts} AS ts, '{src}' AS src, {kind} AS kind, {uid} AS uid, {aid} AS aid, "
            f"{ref} AS ref, {nm} AS nm, {dt} AS dt FROM {frm} WHERE {where}")


def _union(guild_id: int, cats: list[str], user_id: int | None) -> tuple[str, list]:
    """SQL for the normalised stream (k, ts, src, kind, uid, aid, ref, nm, dt) and its parameters."""
    parts, params = [], []
    mkinds = [k for c in ("members", "voice", "messages") if c in cats for k in CATEGORIES[c]]
    if mkinds:
        parts.append(_sel("'m'||id", "created_at", "m", "kind", "user_id", "actor_id", "channel_id", "NULL", "data",
                          "member_events", f"guild_id=? AND kind IN ({','.join('?' * len(mkinds))})"))
        params += [guild_id, *mkinds]
    if "moderation" in cats:
        parts.append(_sel("'c'||id", "created_at", "c", "action", "user_id", "moderator_id", "number", "reason", "NULL",
                          "cases", "guild_id=? AND voided_at IS NULL"))
        params.append(guild_id)
    if "tickets" in cats:
        parts.append(_sel("'t'||id||'o'", "opened_at", "t", "'ticket_open'", "user_id", "NULL", "number", "category_name",
                          "NULL", "tickets", "guild_id=? AND opened_at>0"))
        parts.append(_sel("'t'||id||'c'", "closed_at", "t", "'ticket_close'", "user_id", "closed_by", "number",
                          "category_name", "close_reason", "tickets", "guild_id=? AND closed_at IS NOT NULL"))
        params += [guild_id, guild_id]
    if "server" in cats:
        parts.append(_sel("'a'||id", "created_at", "a", "kind", "NULL", "actor_id", "subject_id", "subject_name", "data",
                          "activity_events", "guild_id=?"))
        params.append(guild_id)
    if not parts:
        return "", []
    sql = " UNION ALL ".join(parts)
    if user_id is not None:
        sql = f"SELECT * FROM ({sql}) WHERE uid=? OR aid=?"
        params += [user_id, user_id]
    return sql, params


_CUR = re.compile(r"^(\d{1,12}):([mcta]\d{1,18}[oc]?)$")


def parse_cursor(raw: str | None) -> tuple[tuple[int, str] | None, str | None]:
    """'<ts>:<key>' of a row the client already has. Strictly validated: it goes into SQL as a parameter only."""
    if not raw:
        return None, None
    m = _CUR.match(raw)
    return ((int(m.group(1)), m.group(2)), None) if m else (None, "Invalid cursor.")


def _item(r) -> dict:
    k, ts, src, kind, uid, aid, ref, nm, dt = (r[c] for c in ("k", "ts", "src", "kind", "uid", "aid", "ref", "nm", "dt"))
    data = None
    if dt and src != "t":
        try:
            data = json.loads(dt)
        except ValueError:
            data = None
    if src == "c":
        label, name, note = modlog.describe(kind)[0], None, nm
    else:
        label, name, note = KIND_LABELS.get(kind, kind), nm, (dt if src == "t" else None)
    return {"key": k, "ts": ts, "category": category_of(kind, src), "kind": kind, "label": label,
            "user_id": str(uid) if uid else None, "actor_id": str(aid) if aid else None, "ref": ref, "name": name,
            "note": note[:200] if isinstance(note, str) and note else None, "data": data,
            "cursor": f"{ts}:{k}"}


async def query(db, guild_id: int, *, categories: list[str], user_id: int | None = None, before=None, after=None,
                limit: int = 50) -> dict:
    """before = older page (cursor of the oldest row you have); after = only rows newer than the cursor (live polling)."""
    sql, params = _union(guild_id, categories, user_id)
    if not sql:
        return {"items": [], "has_more": False}
    limit = max(1, min(int(limit), 100))
    if after:
        rows = await db.fetchall(f"SELECT * FROM ({sql}) WHERE ts>? OR (ts=? AND k>?) ORDER BY ts ASC, k ASC LIMIT ?",
                                 (*params, after[0], after[0], after[1], limit + 1))
        more = len(rows) > limit
        return {"items": [_item(r) for r in reversed(rows[:limit])], "has_more": more}
    if before:
        rows = await db.fetchall(f"SELECT * FROM ({sql}) WHERE ts<? OR (ts=? AND k<?) ORDER BY ts DESC, k DESC LIMIT ?",
                                 (*params, before[0], before[0], before[1], limit + 1))
    else:
        rows = await db.fetchall(f"SELECT * FROM ({sql}) ORDER BY ts DESC, k DESC LIMIT ?", (*params, limit + 1))
    return {"items": [_item(r) for r in rows[:limit]], "has_more": len(rows) > limit}


async def summary(db, guild_id: int, now: int | None = None) -> dict:
    """Counts per category for the last 24 h and 7 days, and events per hour for the last 24 h."""
    now = now or int(time.time())
    sql, params = _union(guild_id, list(CATEGORIES), None)
    out = {"day": {c: 0 for c in CATEGORIES}, "week": {c: 0 for c in CATEGORIES}, "hours": [0] * 24, "now": now}
    rows = await db.fetchall(f"SELECT src, kind, ts FROM ({sql}) WHERE ts>=?", (*params, now - 7 * 86400))
    for r in rows:
        cat = category_of(r["kind"], r["src"])
        out["week"][cat] += 1
        if r["ts"] >= now - 86400:
            out["day"][cat] += 1
            h = min(23, max(0, int((now - r["ts"]) // 3600)))
            out["hours"][23 - h] += 1          # index 23 = the most recent hour
    out["total_day"], out["total_week"] = sum(out["day"].values()), sum(out["week"].values())
    return out

"""Member Intelligence queries (Moderation V2, Phase 2b).

Read-only SQL over tables that already exist (`cases`, `warns`, `notes`, `appeals`, `case_evidence`) and the
Phase 2a tables (`member_events`, `member_invites`, `invite_codes`). No Discord objects in here, so it can be
tested with a real SQLite file. Nothing is invented: if the bot never saw something, it is simply absent and the
API says so (e.g. `invite.tracked = false`).
"""
from __future__ import annotations

import json
import time
from typing import Any, Iterable

DISCORD_EPOCH_MS = 1420070400000
DAY = 86400
RECENT_DAYS = 7
NEW_ACCOUNT_DAYS = 7
MULTI_CASES = 2
FILTERS = ("all", "in_server", "left", "recent", "new_accounts", "punished", "multiple_cases", "invited_by",
           "no_roles", "no_avatar", "unverified")        # the last three (Feature 4, stage 4D-a): read-only lists of people in the server now, bots excluded
# kinds shown on the Activity tab (message_* are counted, never listed with content)
ACTIVITY_KINDS = ("join", "leave", "nickname", "role_add", "role_remove", "verified", "voice_join", "voice_leave", "voice_move")
TIMELINE_LIMIT = 200


def account_created(uid: int) -> int:
    """Creation time of a Discord account/entity, from its snowflake id (exact, no API call)."""
    return ((int(uid) >> 22) + DISCORD_EPOCH_MS) // 1000


def like_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _marks(n: int) -> str:
    return ",".join("?" * n)


def _loads(s: str | None) -> Any:
    if not s:
        return None
    try:
        return json.loads(s)
    except (TypeError, ValueError):
        return None


ACTIVE_SQL = "status='active' AND (ends_at IS NULL OR ends_at>?)"


# --------------------------------------------------------------------------- search helpers
async def name_matches(db, gid: int, text: str, limit: int = 300) -> list[int]:
    """Users whose name was saved in a case (this is how members who already left can be found by name)."""
    like = f"%{like_escape(text.strip().lower())}%"
    rows = await db.fetchall(
        "SELECT user_id, MAX(id) AS m FROM cases WHERE guild_id=? AND target_name IS NOT NULL "
        "AND LOWER(target_name) LIKE ? ESCAPE '\\' GROUP BY user_id ORDER BY m DESC LIMIT ?", (gid, like, limit))
    return [r["user_id"] for r in rows]


async def users_with_cases(db, gid: int, min_cases: int) -> list[int]:
    """Users with at least `min_cases` cases (voided cases do not count), most recently punished first."""
    rows = await db.fetchall(
        "SELECT user_id, COUNT(*) AS c, MAX(created_at) AS last FROM cases WHERE guild_id=? AND voided_at IS NULL "
        "GROUP BY user_id HAVING c>=? ORDER BY last DESC, user_id", (gid, min_cases))
    return [r["user_id"] for r in rows]


async def invited_users(db, gid: int, inviter_id: int) -> list[int]:
    rows = await db.fetchall(
        "SELECT user_id, MAX(joined_at) AS j FROM member_invites WHERE guild_id=? AND inviter_id=? "
        "GROUP BY user_id ORDER BY j DESC", (gid, inviter_id))
    return [r["user_id"] for r in rows]


async def users_who_left(db, gid: int, limit: int = 2000) -> list[int]:
    rows = await db.fetchall(
        "SELECT user_id, MAX(created_at) AS t FROM member_events WHERE guild_id=? AND kind='leave' "
        "GROUP BY user_id ORDER BY t DESC LIMIT ?", (gid, limit))
    return [r["user_id"] for r in rows]


async def has_footprint(db, gid: int, uid: int) -> bool:
    """Does the database know anything about this user in this server?"""
    for sql in ("SELECT 1 FROM cases WHERE guild_id=? AND user_id=? LIMIT 1",
                "SELECT 1 FROM member_events WHERE guild_id=? AND user_id=? LIMIT 1",
                "SELECT 1 FROM member_invites WHERE guild_id=? AND user_id=? LIMIT 1",
                "SELECT 1 FROM warns WHERE guild_id=? AND user_id=? LIMIT 1"):
        if await db.fetchval(sql, (gid, uid), None) is not None:
            return True
    return False


async def row_stats(db, gid: int, ids: list[int], now: int | None = None) -> dict[int, dict]:
    """Per-user case count, last case, active punishment, saved name, last leave time (one query each)."""
    now = now or int(time.time())
    out = {i: {"cases": 0, "last_case_at": None, "active": False, "saved_name": None, "left_at": None} for i in ids}
    if not ids:
        return out
    m = _marks(len(ids))
    for r in await db.fetchall(
            f"SELECT user_id, COUNT(*) AS c, MAX(created_at) AS last FROM cases WHERE guild_id=? AND voided_at IS NULL "
            f"AND user_id IN ({m}) GROUP BY user_id", (gid, *ids)):
        out[r["user_id"]].update(cases=r["c"], last_case_at=r["last"])
    for r in await db.fetchall(
            f"SELECT DISTINCT user_id FROM cases WHERE guild_id=? AND action IN ('ban','tempban','timeout') "
            f"AND {ACTIVE_SQL} AND voided_at IS NULL AND user_id IN ({m})", (gid, now, *ids)):
        out[r["user_id"]]["active"] = True
    for r in await db.fetchall(
            f"SELECT user_id, target_name, MAX(id) FROM cases WHERE guild_id=? AND target_name IS NOT NULL "
            f"AND user_id IN ({m}) GROUP BY user_id", (gid, *ids)):
        out[r["user_id"]]["saved_name"] = r["target_name"]
    for r in await db.fetchall(
            f"SELECT user_id, MAX(created_at) AS t FROM member_events WHERE guild_id=? AND kind='leave' "
            f"AND user_id IN ({m}) GROUP BY user_id", (gid, *ids)):
        out[r["user_id"]]["left_at"] = r["t"]
    return out


# --------------------------------------------------------------------------- profile pieces
def event_out(r: dict) -> dict:
    d = _loads(r["data"]) or {}
    return {"id": r["id"], "kind": r["kind"], "at": r["created_at"],
            "actor_id": str(r["actor_id"]) if r["actor_id"] else None,
            "channel_id": str(r["channel_id"]) if r["channel_id"] else None, "data": d}


async def events(db, gid: int, uid: int, kinds: Iterable[str] | None = None, limit: int = 50) -> list[dict]:
    kinds = tuple(kinds) if kinds else None
    sql = "SELECT * FROM member_events WHERE guild_id=? AND user_id=?"
    params: list[Any] = [gid, uid]
    if kinds:
        sql += f" AND kind IN ({_marks(len(kinds))})"
        params += kinds
    sql += " ORDER BY created_at DESC, id DESC LIMIT ?"
    params.append(limit)
    return [event_out(r) for r in await db.fetchall(sql, tuple(params))]


async def event_counts(db, gid: int, uid: int, since: int) -> dict[str, int]:
    rows = await db.fetchall(
        "SELECT kind, COUNT(*) AS c FROM member_events WHERE guild_id=? AND user_id=? AND created_at>=? GROUP BY kind",
        (gid, uid, since))
    return {r["kind"]: r["c"] for r in rows}


async def first_join_at(db, gid: int, uid: int) -> int | None:
    return await db.fetchval("SELECT MIN(created_at) FROM member_events WHERE guild_id=? AND user_id=? AND kind='join'",
                             (gid, uid), None)


async def last_leave(db, gid: int, uid: int) -> dict | None:
    r = await db.fetchone("SELECT * FROM member_events WHERE guild_id=? AND user_id=? AND kind='leave' "
                          "ORDER BY created_at DESC, id DESC LIMIT 1", (gid, uid))
    return event_out(r) if r else None


async def case_rows(db, gid: int, uid: int, *, with_evidence: bool) -> list[dict]:
    """All cases of a user, newest first, with appeal status and (optionally) evidence count."""
    rows = await db.fetchall(
        "SELECT number, action, moderator_id, moderator_name, reason, duration, created_at, status, ends_at, source, "
        "voided_at FROM cases WHERE guild_id=? AND user_id=? ORDER BY created_at DESC, id DESC", (gid, uid))
    appeals = {r["case_number"]: r for r in await db.fetchall(
        "SELECT case_number, status, created_at, reviewed_at FROM appeals WHERE guild_id=? AND user_id=?", (gid, uid))}
    ev: dict[int, int] = {}
    if with_evidence and rows:
        nums = [r["number"] for r in rows]
        for r in await db.fetchall(
                f"SELECT case_number, COUNT(*) AS c FROM case_evidence WHERE guild_id=? AND case_number IN ({_marks(len(nums))}) "
                f"GROUP BY case_number", (gid, *nums)):
            ev[r["case_number"]] = r["c"]
    out = []
    for r in rows:
        ap = appeals.get(r["number"])
        out.append({"number": r["number"], "action": r["action"], "reason": r["reason"], "duration": r["duration"],
                    "created_at": r["created_at"], "status": r["status"], "ends_at": r["ends_at"], "source": r["source"],
                    "voided": r["voided_at"] is not None,
                    "moderator_id": str(r["moderator_id"]) if r["moderator_id"] else None,
                    "moderator_name": r["moderator_name"],
                    "appeal": {"status": ap["status"], "created_at": ap["created_at"]} if ap else None,
                    "evidence_count": ev.get(r["number"], 0) if with_evidence else None})
    return out


async def warn_counts(db, gid: int, uid: int) -> dict:
    total = await db.fetchval("SELECT COUNT(*) FROM warns WHERE guild_id=? AND user_id=?", (gid, uid), 0)
    active = await db.fetchval("SELECT COUNT(*) FROM warns WHERE guild_id=? AND user_id=? AND expired_at IS NULL", (gid, uid), 0)
    return {"total": total, "active": active, "expired": total - active}


async def notes(db, gid: int, uid: int, limit: int = 100) -> list[dict]:
    rows = await db.fetchall("SELECT id, author_id, content, created_at FROM notes WHERE guild_id=? AND user_id=? "
                             "ORDER BY created_at DESC, id DESC LIMIT ?", (gid, uid, limit))
    return [{"id": r["id"], "author_id": str(r["author_id"]), "content": r["content"], "created_at": r["created_at"]} for r in rows]


def build_timeline(cases: list[dict], evs: list[dict], limit: int = TIMELINE_LIMIT) -> tuple[list[dict], bool]:
    """Merge cases (+ their appeals) and recorded events into one list, newest first."""
    items: list[dict] = []
    for c in cases:
        items.append({"source": "case", "kind": c["action"], "at": c["created_at"], "number": c["number"],
                      "reason": c["reason"], "moderator_id": c["moderator_id"], "duration": c["duration"],
                      "voided": c["voided"]})
        if c["appeal"]:
            items.append({"source": "appeal", "kind": "appeal", "at": c["appeal"]["created_at"], "number": c["number"],
                          "status": c["appeal"]["status"]})
    for e in evs:
        items.append({"source": "event", "kind": e["kind"], "at": e["at"], "actor_id": e["actor_id"],
                      "channel_id": e["channel_id"], "data": e["data"]})
    items.sort(key=lambda x: x["at"] or 0, reverse=True)
    return items[:limit], len(items) > limit


# --------------------------------------------------------------------------- invites
def invite_out(r: dict) -> dict:
    return {"joined_at": r["joined_at"], "code": r["code"], "inviter_id": str(r["inviter_id"]) if r["inviter_id"] else None,
            "confidence": r["confidence"], "reason": r["reason"], "candidates": _loads(r["candidates"]) or []}


async def invite_history(db, gid: int, uid: int) -> list[dict]:
    rows = await db.fetchall("SELECT * FROM member_invites WHERE guild_id=? AND user_id=? ORDER BY joined_at DESC, id DESC", (gid, uid))
    return [invite_out(r) for r in rows]


async def invited_summary(db, gid: int, uid: int, in_server) -> dict:
    """Members attributed to `uid` as inviter. `in_server(id)->bool` comes from the Discord cache.
    banned = invited users that have a (non-voided) ban case; left = not in server and not banned."""
    rows = await db.fetchall(
        "SELECT user_id, MAX(joined_at) AS j, MAX(CASE confidence WHEN 'exact' THEN 2 ELSE 1 END) AS best "
        "FROM member_invites WHERE guild_id=? AND inviter_id=? GROUP BY user_id ORDER BY j DESC", (gid, uid))
    ids = [r["user_id"] for r in rows]
    banned: set[int] = set()
    if ids:
        for r in await db.fetchall(
                f"SELECT DISTINCT user_id FROM cases WHERE guild_id=? AND action IN ('ban','tempban') AND voided_at IS NULL "
                f"AND user_id IN ({_marks(len(ids))})", (gid, *ids)):
            banned.add(r["user_id"])
    remaining = sum(1 for i in ids if in_server(i))
    ban_n = sum(1 for i in ids if i in banned)
    left = sum(1 for i in ids if not in_server(i) and i not in banned)
    exact = sum(1 for r in rows if r["best"] == 2)
    return {"total": len(ids), "remaining": remaining, "left": left, "banned": ban_n,
            "exact": exact, "likely": len(ids) - exact,
            "recent": [{"user_id": str(r["user_id"]), "joined_at": r["j"], "confidence": "exact" if r["best"] == 2 else "likely",
                        "in_server": in_server(r["user_id"]), "banned": r["user_id"] in banned} for r in rows[:50]]}


async def codes_created_by(db, gid: int, uid: int, limit: int = 25) -> list[dict]:
    rows = await db.fetchall(
        "SELECT code, uses, max_uses, created_at, deleted_at FROM invite_codes WHERE guild_id=? AND inviter_id=? "
        "ORDER BY COALESCE(created_at,0) DESC LIMIT ?", (gid, uid, limit))
    return [dict(r) for r in rows]

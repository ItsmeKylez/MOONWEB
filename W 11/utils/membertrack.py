"""Persisted member events + invite attribution (Moderation V2, Phase 2a).

Everything here is observation only: it never changes Discord or any pre-V2 table.
Invite attribution is INFERENCE from invite use-counters, so every result carries a confidence:
  exact      exactly one invite's counter went up and no invite vanished
  likely     one invite counter went up but another vanished too, or nothing went up and exactly one
             invite vanished (a single-use / expired invite that Discord deleted)
  ambiguous  several candidates (joins at the same moment)
  unknown    nothing to go on: vanity URL, bot not allowed to read invites, cache not ready, ...
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any

log = logging.getLogger("bot.membertrack")

KINDS = ("join", "leave", "role_add", "role_remove", "nickname", "verified",
         "voice_join", "voice_leave", "voice_move", "message_delete", "message_edit")
NOISY = ("voice_join", "voice_leave", "voice_move", "message_delete", "message_edit")   # pruned sooner
NOISY_DAYS = 90
MAX_DATA = 900
# Stage 6B: listeners (the automation dispatcher) that are told about every stored event. They must be plain functions that return quickly.
EVENT_HOOKS: list = []
HOOK_KINDS = ("join", "verified", "role_add", "role_remove")


@dataclass
class Attribution:
    confidence: str = "unknown"
    code: str | None = None
    candidates: list[str] = field(default_factory=list)
    reason: str | None = None


def attribute(before: dict[str, int], current: dict[str, int], primed: bool = True,
              reason_if_unknown: str | None = None) -> Attribution:
    """Pure: compare invite use counters before / after a join."""
    if not primed:
        return Attribution("unknown", None, [], "The invite list wasn't loaded yet when this member joined.")
    increased = sorted(c for c, u in current.items() if u > before.get(c, 0))
    vanished = sorted(c for c in before if c not in current)
    if len(increased) == 1:
        if vanished:
            return Attribution("likely", increased[0], sorted(increased + vanished),
                               "Another invite disappeared at the same moment.")
        return Attribution("exact", increased[0], [], None)
    if len(increased) > 1:
        return Attribution("ambiguous", None, increased, "Several invites were used at the same moment.")
    if len(vanished) == 1:
        return Attribution("likely", vanished[0], [], "The invite was deleted by Discord right after being used "
                                                       "(single-use or expired).")
    if len(vanished) > 1:
        return Attribution("ambiguous", None, vanished, "Several invites disappeared at the same moment.")
    return Attribution("unknown", None, [], reason_if_unknown or
                       "No invite counter changed (vanity URL, widget, discovery, or the invite list couldn't be read).")


def _js(v: Any) -> str | None:
    if v is None:
        return None
    s = json.dumps(v, ensure_ascii=False, default=str)
    return s if len(s) <= MAX_DATA else json.dumps({"truncated": True})


async def record_event(db, guild_id: int, user_id: int, kind: str, *, actor_id: int | None = None,
                       channel_id: int | None = None, data: Any = None, at: int | None = None) -> int:
    if kind not in KINDS:
        raise ValueError(f"unknown member event {kind!r}")
    rid = await db.execute(
        "INSERT INTO member_events (guild_id,user_id,kind,actor_id,channel_id,data,created_at) VALUES (?,?,?,?,?,?,?)",
        (guild_id, user_id, kind, actor_id, channel_id, _js(data), at or int(time.time())))
    if EVENT_HOOKS and kind in HOOK_KINDS:
        for hook in list(EVENT_HOOKS):
            try:
                hook(db, guild_id, user_id, kind, rid, data, at)
            except Exception:                                   # a hook can never break event recording
                log.exception("member event hook failed")
    return rid


async def sync_invites(db, guild_id: int, invites) -> None:
    """Store creation info of the invites currently visible; mark the ones that disappeared."""
    now = int(time.time())
    seen = set()
    for i in invites:
        seen.add(i.code)
        created = getattr(i, "created_at", None)
        await db.execute(
            "INSERT INTO invite_codes (guild_id,code,inviter_id,channel_id,created_at,max_uses,uses,deleted_at) "
            "VALUES (?,?,?,?,?,?,?,NULL) ON CONFLICT(guild_id,code) DO UPDATE SET uses=excluded.uses, "
            "max_uses=excluded.max_uses, deleted_at=NULL, "
            "inviter_id=COALESCE(excluded.inviter_id, inviter_id), channel_id=COALESCE(excluded.channel_id, channel_id)",
            (guild_id, i.code, getattr(getattr(i, "inviter", None), "id", None),
             getattr(getattr(i, "channel", None), "id", None),
             int(created.timestamp()) if created else None, i.max_uses or 0, i.uses or 0))
    rows = await db.fetchall("SELECT code FROM invite_codes WHERE guild_id=? AND deleted_at IS NULL", (guild_id,))
    for r in rows:
        if r["code"] not in seen:
            await db.execute("UPDATE invite_codes SET deleted_at=? WHERE guild_id=? AND code=?",
                             (now, guild_id, r["code"]))


async def inviter_of_code(db, guild_id: int, code: str | None) -> int | None:
    if not code:
        return None
    return await db.fetchval("SELECT inviter_id FROM invite_codes WHERE guild_id=? AND code=?", (guild_id, code), None)


async def record_join(db, guild_id: int, user_id: int, joined_at: int | None, attr: Attribution | None,
                      inviter_id: int | None, *, is_bot: bool = False) -> None:
    """One `join` event; for humans also the invite attribution row."""
    now = int(time.time())
    when = joined_at or now
    await record_event(db, guild_id, user_id, "join", data={"bot": True} if is_bot else None, at=when)
    if is_bot or attr is None:
        return
    await db.execute(
        "INSERT INTO member_invites (guild_id,user_id,joined_at,code,inviter_id,confidence,reason,candidates) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (guild_id, user_id, when, attr.code, inviter_id, attr.confidence, attr.reason,
         json.dumps(attr.candidates) if attr.candidates else None))


async def prune(db, now: int | None = None) -> int:
    """Delete only the NOISY kinds older than NOISY_DAYS. Joins, leaves, role/nick changes are kept."""
    cutoff = (now or int(time.time())) - NOISY_DAYS * 86400
    marks = ",".join("?" * len(NOISY))
    before = await db.fetchval(f"SELECT COUNT(*) FROM member_events WHERE kind IN ({marks}) AND created_at<?", (*NOISY, cutoff), 0)
    if before:
        await db.execute(f"DELETE FROM member_events WHERE kind IN ({marks}) AND created_at<?", (*NOISY, cutoff))
    return before

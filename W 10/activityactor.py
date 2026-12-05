"""Who did it? Best-effort audit-log attribution for the Activity Feed (Stage 4).

Fills the EXISTING `actor_id` column of activity_events / member_events after the event was already stored. An entry
is accepted only when action, target and age all match; anything else leaves the actor unknown (never guessed). If the
bot cannot read the audit log, nothing changes. Reuses `utils.modaudit.audit_lookup` (distinguishes "no entry" from
"cannot look"). No schema change.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from . import modaudit

WINDOW = 30            # an entry counts when it is at most 30 s older than the event
SKEW = 5               # ... or at most 5 s newer (clock differences)
_MISSING = object()


def _target_id(entry):
    t = getattr(entry, "target", None)
    return getattr(t, "id", t)


def _in_window(entry, event_time: datetime) -> bool:
    created = getattr(entry, "created_at", None)
    if created is None:
        return False
    age = (event_time - created).total_seconds()
    return -SKEW <= age <= WINDOW


def _user_id(entry) -> int | None:
    uid = getattr(getattr(entry, "user", None), "id", None)
    return uid if isinstance(uid, int) and not isinstance(uid, bool) and uid > 0 else None


def _ids(seq) -> set[int]:
    return {getattr(x, "id", x) for x in (seq or [])}


def match_target(target_id: int, event_time: datetime):
    """channel_* / role_*: same target id, inside the time window."""
    return lambda e: _target_id(e) == target_id and _in_window(e, event_time)


def match_member_role(user_id: int, role_id: int, added: bool, event_time: datetime):
    """member_role_update: this member, and the role is in the entry's added (after) / removed (before) list."""
    def m(e):
        if _target_id(e) != user_id or not _in_window(e, event_time):
            return False
        side = getattr(e, "after" if added else "before", None)
        return role_id in _ids(getattr(side, "roles", None))
    return m


def match_nick(user_id: int, new_nick, event_time: datetime):
    """member_update with a nick change to exactly this value."""
    def m(e):
        return (_target_id(e) == user_id and _in_window(e, event_time)
                and getattr(getattr(e, "after", None), "nick", _MISSING) == new_nick)
    return m


async def find_actor(guild, action: str, match, *, delays=None) -> tuple[int | None, str]:
    """-> (actor_id | None, status) with status found | not_found | no_permission | error."""
    res = await modaudit.audit_lookup(guild, action, match, delays=delays)
    return (_user_id(res.entry) if res.status == "found" else None), res.status


async def set_activity_actor(db, row_id: int, actor_id: int) -> bool:
    """Only fills an EMPTY actor (never overwrites)."""
    n = await db.fetchval("SELECT COUNT(*) FROM activity_events WHERE id=? AND actor_id IS NULL", (row_id,), 0)
    if n:
        await db.execute("UPDATE activity_events SET actor_id=? WHERE id=? AND actor_id IS NULL", (actor_id, row_id))
    return bool(n)


async def set_member_event_actor(db, guild_id: int, user_id: int, kind: str, since: int, actor_id: int, *,
                                 role_id: int | None = None, new_nick=_MISSING) -> bool:
    """Fills the newest still-unattributed member_events row of that kind (and role / nickname) at or after `since`."""
    rows = await db.fetchall(
        "SELECT id, data FROM member_events WHERE guild_id=? AND user_id=? AND kind=? AND actor_id IS NULL AND created_at>=? "
        "ORDER BY id DESC LIMIT 20", (guild_id, user_id, kind, since))
    for r in rows:
        try:
            d = json.loads(r["data"]) if r["data"] else {}
        except ValueError:
            d = {}
        if role_id is not None and d.get("role_id") != role_id:
            continue
        if new_nick is not _MISSING and d.get("new") != new_nick:
            continue
        await db.execute("UPDATE member_events SET actor_id=? WHERE id=? AND actor_id IS NULL", (actor_id, r["id"]))
        return True
    return False


def now_utc() -> datetime:
    return datetime.now(timezone.utc)

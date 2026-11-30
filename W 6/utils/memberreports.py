"""Moderation V2 / Phase 5: appeals workflow (6 states) on top of the existing `appeals` table.

Pure SQL, no Discord. The original table keeps pending/accepted/denied (the final decision is
still made by `utils.appeals.decide`, which also undoes the sanction). This module adds the
triage states in `appeal_workflow` and a history in `appeal_events` (no update/delete here).

States: pending (new) -> under_review -> awaiting_user -> closed | accepted | denied
"""
from __future__ import annotations

import time

STATES = ("pending", "under_review", "awaiting_user", "accepted", "denied", "closed")
LABELS = {"pending": "New", "under_review": "Under review", "awaiting_user": "Waiting for member",
          "accepted": "Accepted", "denied": "Denied", "closed": "Closed"}
TRIAGE = ("pending", "under_review", "awaiting_user", "closed")   # states staff can move between
DECIDED = ("accepted", "denied")
NOTE_REQUIRED = ("awaiting_user", "closed")
MAX_NOTE = 1000
PER_PAGE = 25

_SELECT = ("SELECT a.*, w.state AS wf_state, w.assigned_to, w.updated_at AS wf_updated "
           "FROM appeals a LEFT JOIN appeal_workflow w ON w.appeal_id = a.id")


def effective_state(row: dict) -> str:
    if row.get("status") in DECIDED:
        return row["status"]
    wf = row.get("wf_state")
    return wf if wf in TRIAGE else "pending"


def _shape(row: dict) -> dict:
    d = dict(row)
    d["state"] = effective_state(d)
    d["state_label"] = LABELS[d["state"]]
    return d


async def counts(db, guild_id: int) -> dict:
    out = {s: 0 for s in STATES}
    rows = await db.fetchall(_SELECT + " WHERE a.guild_id=?", (guild_id,))
    for r in rows:
        out[effective_state(r)] += 1
    out["total"] = sum(out.values())
    return out


async def list_appeals(db, guild_id: int, *, state: str | None = None, user_id: int | None = None,
                       case_number: int | None = None, assigned_to: int | None = None,
                       page: int = 1) -> dict:
    rows = await db.fetchall(_SELECT + " WHERE a.guild_id=? ORDER BY a.id DESC", (guild_id,))
    items = [_shape(r) for r in rows]
    if state in STATES:
        items = [i for i in items if i["state"] == state]
    if user_id:
        items = [i for i in items if i["user_id"] == user_id]
    if case_number:
        items = [i for i in items if i["case_number"] == case_number]
    if assigned_to:
        items = [i for i in items if i.get("assigned_to") == assigned_to]
    page = max(1, int(page or 1))
    total = len(items)
    return {"items": items[(page - 1) * PER_PAGE: page * PER_PAGE], "total": total,
            "page": page, "per_page": PER_PAGE}


async def get(db, guild_id: int, appeal_id: int) -> dict | None:
    row = await db.fetchone(_SELECT + " WHERE a.guild_id=? AND a.id=?", (guild_id, appeal_id))
    if not row:
        return None
    d = _shape(row)
    d["events"] = await db.fetchall(
        "SELECT * FROM appeal_events WHERE guild_id=? AND appeal_id=? ORDER BY id", (guild_id, appeal_id))
    return d


def clean_note(v, required: bool = False) -> str | None:
    n = v.strip()[:MAX_NOTE] if isinstance(v, str) else ""
    if required and not n:
        return ""
    return n or None


async def _event(db, guild_id, appeal_id, actor_id, kind, frm=None, to=None, note=None) -> None:
    await db.execute(
        "INSERT INTO appeal_events (guild_id, appeal_id, actor_id, kind, from_state, to_state, note, created_at) "
        "VALUES (?,?,?,?,?,?,?,?)", (guild_id, appeal_id, actor_id, kind, frm, to, note, int(time.time())))


async def _upsert(db, guild_id, appeal_id, state, actor_id, assigned_to=...) -> None:
    cur = await db.fetchone("SELECT assigned_to FROM appeal_workflow WHERE appeal_id=?", (appeal_id,))
    asg = (cur["assigned_to"] if cur else None) if assigned_to is ... else assigned_to
    if cur:
        await db.execute("UPDATE appeal_workflow SET state=?, assigned_to=?, updated_by=?, updated_at=? WHERE appeal_id=?",
                         (state, asg, actor_id, int(time.time()), appeal_id))
    else:
        await db.execute("INSERT INTO appeal_workflow (appeal_id, guild_id, state, assigned_to, updated_by, updated_at) "
                         "VALUES (?,?,?,?,?,?)", (appeal_id, guild_id, state, asg, actor_id, int(time.time())))


async def set_state(db, guild_id: int, appeal_id: int, to: str, actor_id: int,
                    note=None) -> tuple[dict | None, str | None]:
    a = await get(db, guild_id, appeal_id)
    if not a:
        return None, "That appeal doesn't exist in this server."
    if to not in TRIAGE:
        return None, "Staff can only move an appeal to New, Under review, Waiting for member or Closed. Accept / deny use their own buttons."
    if a["state"] in DECIDED:
        return None, f"This appeal is already {LABELS[a['state']].lower()}; its state can't change."
    if a["user_id"] == actor_id:
        return None, "You can't handle your own appeal."
    if a["state"] == to:
        return None, f"The appeal is already {LABELS[to].lower()}."
    note = clean_note(note, to in NOTE_REQUIRED)
    if note == "":
        return None, "A note is required for this state."
    await _upsert(db, guild_id, appeal_id, to, actor_id)
    await _event(db, guild_id, appeal_id, actor_id, "state", a["state"], to, note)
    return await get(db, guild_id, appeal_id), None


async def assign(db, guild_id: int, appeal_id: int, actor_id: int,
                 assignee_id: int | None) -> tuple[dict | None, str | None]:
    a = await get(db, guild_id, appeal_id)
    if not a:
        return None, "That appeal doesn't exist in this server."
    if a["state"] in DECIDED or a["state"] == "closed":
        return None, "A decided or closed appeal can't be assigned."
    if assignee_id and a["user_id"] == assignee_id:
        return None, "The appellant can't be the reviewer."
    new_state = "under_review" if (assignee_id and a["state"] == "pending") else a["state"]
    await _upsert(db, guild_id, appeal_id, new_state, actor_id, assigned_to=assignee_id)
    await _event(db, guild_id, appeal_id, actor_id, "assign", a["state"], new_state,
                 f"assigned to {assignee_id}" if assignee_id else "unassigned")
    return await get(db, guild_id, appeal_id), None


async def add_note(db, guild_id: int, appeal_id: int, actor_id: int, note) -> tuple[dict | None, str | None]:
    a = await get(db, guild_id, appeal_id)
    if not a:
        return None, "That appeal doesn't exist in this server."
    n = clean_note(note, True)
    if not n:
        return None, "A note can't be empty."
    await _event(db, guild_id, appeal_id, actor_id, "note", None, None, n)
    return await get(db, guild_id, appeal_id), None


def decision_block(a: dict, reviewer_id: int) -> str | None:
    """Reason a dashboard decision must NOT go ahead, else None (utils.appeals.decide re-checks the rest)."""
    if a["state"] in DECIDED:
        return f"This appeal is already {LABELS[a['state']].lower()}."
    if a["state"] == "closed":
        return "This appeal is closed. Reopen it (set it to New) before deciding."
    if a["user_id"] == reviewer_id:
        return "You can't resolve your own appeal."
    return None


async def log_decision(db, guild_id: int, appeal_id: int, actor_id: int, accepted: bool, note=None) -> None:
    await _event(db, guild_id, appeal_id, actor_id, "decision", "", "accepted" if accepted else "denied",
                 clean_note(note))

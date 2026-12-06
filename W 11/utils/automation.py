"""Automation engine (Feature 6, stage 6A): validation, loop guard, limits, dedupe, failure handling and dry-run preview.

This module is pure (no Discord). `process_event` only runs an action when the caller passes an `executors` mapping (utils/automation_exec.py, stage 6B). Without executors every matching rule is reported as a dry run and
NOTHING is written. A rule is DATA (validated JSON from a fixed vocabulary); it is never evaluated as code.

Rule shape (version 1):
  {"version": 1, "name": "...", "trigger": {"type": "member_joined|member_verified|role_added|role_removed", "role_id": 123 (role_* only, optional)},
   "conditions": [{"type": "has_role|lacks_role", "role_id": 1} | {"type": "account_older_than_days|joined_within_days", "days": 7} | {"type": "invite_code_is", "code": "abc"}],
   "actions": [{"type": "add_role|remove_role", "role_id": 1, "duration_seconds": 3600 (add_role, optional)} | {"type": "send_dm|post_message", "text": "...", "channel_id": 1 (post only)} | {"type": "add_note", "text": "..."}]}
"""
from __future__ import annotations

import json
import logging
import re
import time
from typing import Any, Awaitable, Callable

log = logging.getLogger("bot.automation")

VERSION = 1
TRIGGERS = ("member_joined", "member_verified", "role_added", "role_removed")
CONDITIONS = ("has_role", "lacks_role", "account_older_than_days", "joined_within_days", "invite_code_is")
ACTIONS = ("add_role", "remove_role", "send_dm", "post_message", "add_note")   # no kick / ban / timeout / delete in version 1
MAX_RULES = 20
MAX_ACTIONS = 3
MAX_CONDITIONS = 5
MAX_NAME = 60
MAX_TEXT = 500
MAX_NOTE = 300
MAX_DAYS = 3650
MIN_DURATION, MAX_DURATION = 60, 365 * 86400
RULE_PER_HOUR = 30            # runs of one rule per hour
GUILD_PER_MINUTE = 60         # runs of all rules of a server per minute
AUTO_DISABLE_AFTER = 5        # consecutive failed runs
OWN_TTL = 60                  # seconds an automation-made change is remembered for the loop guard
RUN_KEEP_DAYS = 30

_ID = re.compile(r"^\d{1,20}$")
_CODE = re.compile(r"^[A-Za-z0-9-]{2,32}$")
_MENTION = re.compile(r"@everyone|@here|<@|<#|<@&", re.I)

TRIGGER_KEYS = {"member_joined": {"type"}, "member_verified": {"type"}, "role_added": {"type", "role_id"}, "role_removed": {"type", "role_id"}}
COND_KEYS = {"has_role": {"type", "role_id"}, "lacks_role": {"type", "role_id"}, "account_older_than_days": {"type", "days"},
             "joined_within_days": {"type", "days"}, "invite_code_is": {"type", "code"}}
ACT_KEYS = {"add_role": {"type", "role_id", "duration_seconds"}, "remove_role": {"type", "role_id"}, "send_dm": {"type", "text"},
            "post_message": {"type", "text", "channel_id"}, "add_note": {"type", "text"}}
TOP_KEYS = {"version", "name", "trigger", "conditions", "actions"}


class RuleError(ValueError):
    """A human-readable reason a rule was refused."""


class Skip(Exception):
    """Raised by an executor when an action is pointless or impossible for a normal reason (member already has the role, DMs closed).
    It is NOT a failure: it does not count towards auto-disable and the remaining actions still run."""


def _id(v: Any, what: str) -> int:
    if isinstance(v, bool) or not isinstance(v, (int, str)) or not _ID.match(str(v)) or int(v) <= 0:
        raise RuleError(f"{what} must be a Discord id (digits).")
    return int(v)


def _days(v: Any, what: str) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= MAX_DAYS:
        raise RuleError(f"{what} must be a whole number of days from 1 to {MAX_DAYS}.")
    return v


def _text(v: Any, what: str, limit: int, mentions_ok: bool = False) -> str:
    if not isinstance(v, str):
        raise RuleError(f"{what} must be text.")
    t = v.strip()
    if not t:
        raise RuleError(f"{what} can't be empty.")
    if len(t) > limit:
        raise RuleError(f"{what} is too long (max {limit} characters).")
    if not mentions_ok and _MENTION.search(t):
        raise RuleError(f"{what} can't contain mentions (@everyone, @here, users, roles or channels).")
    return t


def _no_extra(d: dict, allowed: set[str], what: str) -> None:
    extra = sorted(set(d) - allowed)
    if extra:
        raise RuleError(f"{what} has unknown field(s): {', '.join(map(str, extra))}.")


def validate(defn: Any) -> dict:
    """Return the CLEAN definition (ids as ints, text trimmed) or raise RuleError. Unknown keys are refused, never ignored."""
    if not isinstance(defn, dict):
        raise RuleError("The rule must be an object.")
    _no_extra(defn, TOP_KEYS, "The rule")
    if defn.get("version", VERSION) != VERSION:
        raise RuleError(f"Unsupported rule version (this bot understands version {VERSION}).")
    name = _text(defn.get("name"), "The name", MAX_NAME)
    trg = defn.get("trigger")
    if not isinstance(trg, dict) or trg.get("type") not in TRIGGERS:
        raise RuleError(f"The trigger must be one of: {', '.join(TRIGGERS)}.")
    _no_extra(trg, TRIGGER_KEYS[trg["type"]], "The trigger")
    trigger = {"type": trg["type"]}
    if trg.get("role_id") is not None:
        trigger["role_id"] = _id(trg["role_id"], "The trigger role")
    conds_in = defn.get("conditions", [])
    if not isinstance(conds_in, list) or len(conds_in) > MAX_CONDITIONS:
        raise RuleError(f"Conditions must be a list of at most {MAX_CONDITIONS}.")
    conds = []
    for c in conds_in:
        if not isinstance(c, dict) or c.get("type") not in CONDITIONS:
            raise RuleError(f"Each condition must be one of: {', '.join(CONDITIONS)}.")
        _no_extra(c, COND_KEYS[c["type"]], "A condition")
        t = c["type"]
        if t in ("has_role", "lacks_role"):
            conds.append({"type": t, "role_id": _id(c.get("role_id"), "The condition role")})
        elif t == "invite_code_is":
            code = c.get("code")
            if not isinstance(code, str) or not _CODE.match(code.strip()):
                raise RuleError("The invite code must be 2 to 32 letters, digits or dashes.")
            conds.append({"type": t, "code": code.strip()})
        else:
            conds.append({"type": t, "days": _days(c.get("days"), "Days")})
    acts_in = defn.get("actions")
    if not isinstance(acts_in, list) or not 1 <= len(acts_in) <= MAX_ACTIONS:
        raise RuleError(f"A rule needs 1 to {MAX_ACTIONS} actions.")
    acts = []
    for a in acts_in:
        if not isinstance(a, dict) or a.get("type") not in ACTIONS:
            raise RuleError(f"Each action must be one of: {', '.join(ACTIONS)}.")
        _no_extra(a, ACT_KEYS[a["type"]], "An action")
        t = a["type"]
        if t in ("add_role", "remove_role"):
            out = {"type": t, "role_id": _id(a.get("role_id"), "The action role")}
            if a.get("duration_seconds") is not None:
                if t != "add_role":
                    raise RuleError("Only 'add_role' can have a duration.")
                d = a["duration_seconds"]
                if isinstance(d, bool) or not isinstance(d, int) or not MIN_DURATION <= d <= MAX_DURATION:
                    raise RuleError("The duration must be between 1 minute and 365 days (in seconds).")
                out["duration_seconds"] = d
            acts.append(out)
        elif t == "send_dm":
            acts.append({"type": t, "text": _text(a.get("text"), "The DM text", MAX_TEXT)})
        elif t == "post_message":
            acts.append({"type": t, "channel_id": _id(a.get("channel_id"), "The channel"), "text": _text(a.get("text"), "The message", MAX_TEXT)})
        else:
            acts.append({"type": t, "text": _text(a.get("text"), "The note", MAX_NOTE, mentions_ok=True)})
    if trigger["type"] in ("member_joined", "member_verified") and "role_id" in trigger:
        raise RuleError("Only role triggers take a role.")
    return {"version": VERSION, "name": name, "trigger": trigger, "conditions": conds, "actions": acts}


# --------------------------------------------------------------------------------------------- storage (no Discord)
async def list_rules(db, guild_id: int) -> list[dict]:
    rows = await db.fetchall("SELECT * FROM automations WHERE guild_id=? ORDER BY id", (guild_id,))
    for r in rows:
        r["definition"] = json.loads(r["definition_json"])
    return rows


async def save_rule(db, guild_id: int, defn: Any, actor_id: int | None, rule_id: int | None = None, now: int | None = None) -> int:
    """Validate and store. New AND edited rules are always saved DISABLED (a separate, confirmed step enables them)."""
    clean = validate(defn)
    now = now or int(time.time())
    blob = json.dumps(clean, ensure_ascii=False, separators=(",", ":"))
    if rule_id is None:
        if await db.fetchval("SELECT COUNT(*) FROM automations WHERE guild_id=?", (guild_id,), 0) >= MAX_RULES:
            raise RuleError(f"At most {MAX_RULES} automations per server.")
        return await db.execute("INSERT INTO automations (guild_id,name,enabled,definition_json,version,created_by,created_at,updated_at) VALUES (?,?,0,?,?,?,?,?)",
                                (guild_id, clean["name"], blob, VERSION, actor_id, now, now))
    if not await db.fetchone("SELECT 1 FROM automations WHERE id=? AND guild_id=?", (rule_id, guild_id)):
        raise RuleError("That automation doesn't exist.")
    await db.execute("UPDATE automations SET name=?, enabled=0, definition_json=?, version=?, updated_at=?, consecutive_failures=0, disabled_reason=? WHERE id=? AND guild_id=?",
                     (clean["name"], blob, VERSION, now, "Edited: enable it again after checking the preview.", rule_id, guild_id))
    return rule_id


async def set_enabled(db, guild_id: int, rule_id: int, enabled: bool) -> None:
    row = await db.fetchone("SELECT * FROM automations WHERE id=? AND guild_id=?", (rule_id, guild_id))
    if not row:
        raise RuleError("That automation doesn't exist.")
    if enabled:
        validate(json.loads(row["definition_json"]))        # stored data is re-validated before it can run
        await db.execute("UPDATE automations SET enabled=1, consecutive_failures=0, disabled_reason=NULL WHERE id=?", (rule_id,))
    else:
        await db.execute("UPDATE automations SET enabled=0, disabled_reason=? WHERE id=?", ("Turned off by staff.", rule_id))


async def delete_rule(db, guild_id: int, rule_id: int) -> bool:
    if not await db.fetchone("SELECT 1 FROM automations WHERE id=? AND guild_id=?", (rule_id, guild_id)):
        return False
    await db.execute("DELETE FROM automation_runs WHERE automation_id=? AND guild_id=?", (rule_id, guild_id))
    await db.execute("DELETE FROM automations WHERE id=? AND guild_id=?", (rule_id, guild_id))
    return True


async def prune_runs(db, now: int | None = None) -> None:
    await db.execute("DELETE FROM automation_runs WHERE created_at < ?", ((now or int(time.time())) - RUN_KEEP_DAYS * 86400,))


# --------------------------------------------------------------------------------------------- loop guard
_OWN: dict[tuple, float] = {}


def mark_own(guild_id: int, user_id: int, kind: str, role_id: int | None = None, now: float | None = None) -> None:
    """Called by an executor right BEFORE it changes Discord: the resulting event must not trigger any automation."""
    now = now if now is not None else time.time()
    for k in [k for k, t in _OWN.items() if t < now]:
        _OWN.pop(k, None)
    _OWN[(guild_id, user_id, kind, role_id)] = now + OWN_TTL


def is_own(guild_id: int, user_id: int, kind: str, role_id: int | None = None, now: float | None = None) -> bool:
    now = now if now is not None else time.time()
    return _OWN.get((guild_id, user_id, kind, role_id), 0) >= now


def reset_guard() -> None:
    _OWN.clear()


# --------------------------------------------------------------------------------------------- matching
def trigger_matches(rule_def: dict, event: dict) -> bool:
    t = rule_def["trigger"]
    if t["type"] != event.get("kind"):
        return False
    return "role_id" not in t or t["role_id"] == event.get("role_id")


def check_conditions(conds: list[dict], facts: dict, now: int) -> tuple[bool, list[str]]:
    """Return (all known conditions hold, names of conditions that could not be judged because the fact is missing).
    facts: role_ids (set|None), account_created (int|None), joined_at (int|None), invite_code (str|None)."""
    unknown: list[str] = []
    ok = True
    for c in conds:
        t = c["type"]
        if t in ("has_role", "lacks_role"):
            roles = facts.get("role_ids")
            if roles is None:
                unknown.append(t); continue
            if (c["role_id"] in roles) != (t == "has_role"):
                ok = False
        elif t == "account_older_than_days":
            v = facts.get("account_created")
            if v is None:
                unknown.append(t); continue
            if now - v < c["days"] * 86400:
                ok = False
        elif t == "joined_within_days":
            v = facts.get("joined_at")
            if v is None:
                unknown.append(t); continue
            if now - v > c["days"] * 86400:
                ok = False
        elif t == "invite_code_is":
            v = facts.get("invite_code")
            if v is None:
                unknown.append(t); continue
            if v != c["code"]:
                ok = False
    return ok, unknown


async def _count_runs(db, where: str, params: tuple) -> int:
    return await db.fetchval(f"SELECT COUNT(*) FROM automation_runs WHERE {where}", params, 0)


async def _record(db, rule: dict, event: dict, status: str, detail: str | None, now: int, dedupe: str | None = None) -> None:
    await db.execute("INSERT OR IGNORE INTO automation_runs (guild_id,automation_id,user_id,trigger,status,detail,dedupe_key,created_at) VALUES (?,?,?,?,?,?,?,?)",
                     (rule["guild_id"], rule["id"], event.get("user_id"), event["kind"], status, (detail or "")[:300] or None, dedupe, now))


Executor = Callable[[dict, dict, dict], Awaitable[None]]     # (rule, action, event) -> raises on failure


async def process_event(db, event: dict, *, facts: dict | None = None, executors: dict[str, Executor] | None = None, now: int | None = None) -> list[dict]:
    """Handle one member event for one server. NEVER raises.
    event: {guild_id, user_id, kind (a trigger name), role_id?, key? (unique id of the event, for dedupe), caused_by_automation?}
    Without `executors` this is a pure dry run: it returns what WOULD happen and writes nothing.
    Result rows: {rule_id, name, status: would_fire|ok|failed|skipped_*|rate_limited|duplicate, detail, unknown_conditions}."""
    out: list[dict] = []
    try:
        now = now or int(time.time())
        gid, uid, kind = event["guild_id"], event.get("user_id"), event.get("kind")
        if kind not in TRIGGERS:
            return out
        if event.get("caused_by_automation") or is_own(gid, uid, kind, event.get("role_id")):
            return [{"rule_id": None, "name": None, "status": "skipped_loop", "detail": "The event was caused by an automation.", "unknown_conditions": []}]
        facts = facts or {}
        for rule in await db.fetchall("SELECT * FROM automations WHERE guild_id=? AND enabled=1 ORDER BY id", (gid,)):
            res = {"rule_id": rule["id"], "name": rule["name"], "status": "", "detail": None, "unknown_conditions": []}
            out.append(res)
            try:
                d = validate(json.loads(rule["definition_json"]))      # defence in depth: a hand-edited row is refused, not run
            except Exception as e:                                       # noqa: BLE001
                res.update(status="failed", detail=f"Stored rule is invalid: {e}")
                if executors is not None:
                    await _fail(db, rule, event, res["detail"], now)
                continue
            if not trigger_matches(d, event):
                out.pop(); continue
            ok, unknown = check_conditions(d["conditions"], facts, now)
            res["unknown_conditions"] = unknown
            if not ok:
                res.update(status="skipped_conditions", detail="A condition did not hold."); continue
            if executors is None:
                res.update(status="would_fire", detail=", ".join(a["type"] for a in d["actions"])); continue
            if unknown:
                res.update(status="skipped_conditions", detail=f"Could not check: {', '.join(unknown)}."); continue
            dedupe = f"{kind}:{uid}:{event['key']}" if event.get("key") else None
            if dedupe and await db.fetchone("SELECT 1 FROM automation_runs WHERE automation_id=? AND dedupe_key=?", (rule["id"], dedupe)):
                res.update(status="duplicate", detail="This event was already handled."); continue
            if await _count_runs(db, "automation_id=? AND created_at>? AND status IN ('ok','failed')", (rule["id"], now - 3600)) >= RULE_PER_HOUR \
               or await _count_runs(db, "guild_id=? AND created_at>? AND status IN ('ok','failed')", (gid, now - 60)) >= GUILD_PER_MINUTE:
                res.update(status="rate_limited", detail="Run limit reached; skipped."); await _record(db, rule, event, "rate_limited", res["detail"], now); continue
            notes: list[str] = []
            try:
                for a in d["actions"]:
                    ex = executors.get(a["type"])
                    if ex is None:
                        raise RuleError(f"Action '{a['type']}' is not available yet.")
                    try:
                        await ex(rule, a, event)
                    except Skip as sk:
                        notes.append(f"{a['type']} skipped: {sk}")
            except Exception as e:                                       # noqa: BLE001  (a failing action must never reach the event handler)
                res.update(status="failed", detail=str(e)[:300]); await _fail(db, rule, event, res["detail"], now, dedupe); continue
            res.update(status="ok", detail="; ".join([", ".join(a["type"] for a in d["actions"])] + notes))
            await _record(db, rule, event, "ok", res["detail"], now, dedupe)
            await db.execute("UPDATE automations SET consecutive_failures=0 WHERE id=?", (rule["id"],))
    except Exception:                                                    # noqa: BLE001
        log.exception("automation engine error")
    return out


async def _fail(db, rule: dict, event: dict, detail: str, now: int, dedupe: str | None = None) -> None:
    await _record(db, rule, event, "failed", detail, now, dedupe)
    n = (await db.fetchval("SELECT consecutive_failures FROM automations WHERE id=?", (rule["id"],), 0)) + 1
    if n >= AUTO_DISABLE_AFTER:
        await db.execute("UPDATE automations SET consecutive_failures=?, enabled=0, disabled_reason=? WHERE id=?",
                         (n, f"Turned off automatically after {n} failed runs in a row. Last error: {detail[:150]}", rule["id"]))
    else:
        await db.execute("UPDATE automations SET consecutive_failures=? WHERE id=?", (n, rule["id"]))


# --------------------------------------------------------------------------------------------- dry-run preview
_PREVIEW_KINDS = {"member_joined": "join", "member_verified": "verified", "role_added": "role_add", "role_removed": "role_remove"}


async def preview(db, guild_id: int, defn: Any, *, days: int = 7, limit: int = 50, roles_of: Callable[[int], set[int] | None] | None = None,
                  now: int | None = None) -> dict:
    """What this rule WOULD have done for recent stored events. Zero side effects (reads only). `roles_of(user_id)` supplies live roles
    (None = unknown); conditions that need a fact we don't have are listed as 'unknown', never guessed."""
    from utils import memberintel     # local import: keeps the validators importable without the rest of the bot
    clean = validate(defn)
    now = now or int(time.time())
    days = max(1, min(int(days), 30)); limit = max(1, min(int(limit), 200))
    kind = _PREVIEW_KINDS[clean["trigger"]["type"]]
    rows = await db.fetchall("SELECT id,user_id,data,created_at FROM member_events WHERE guild_id=? AND kind=? AND created_at>=? ORDER BY id DESC LIMIT ?",
                             (guild_id, kind, now - days * 86400, limit * 4))
    matches, skipped, unknown_total = [], 0, 0
    for r in rows:
        data = {}
        try: data = json.loads(r["data"]) if r["data"] else {}
        except ValueError: pass
        if isinstance(data, dict) and data.get("bot"):
            continue
        rid = data.get("role_id") if isinstance(data, dict) else None
        ev = {"guild_id": guild_id, "user_id": r["user_id"], "kind": clean["trigger"]["type"], "role_id": int(rid) if str(rid or "").isdigit() else None}
        if not trigger_matches(clean, ev):
            continue
        if is_own(guild_id, r["user_id"], clean["trigger"]["type"], ev["role_id"]):
            continue
        inv = await db.fetchval("SELECT code FROM member_invites WHERE guild_id=? AND user_id=? ORDER BY id DESC LIMIT 1", (guild_id, r["user_id"]), None)
        facts = {"role_ids": roles_of(r["user_id"]) if roles_of else None, "account_created": memberintel.account_created(r["user_id"]),
                 "joined_at": await memberintel.first_join_at(db, guild_id, r["user_id"]), "invite_code": inv}
        ok, unknown = check_conditions(clean["conditions"], facts, now)
        if not ok:
            skipped += 1; continue
        unknown_total += bool(unknown)
        matches.append({"user_id": r["user_id"], "at": r["created_at"], "unknown_conditions": unknown})
        if len(matches) >= limit:
            break
    return {"rule": clean, "days": days, "would_fire": len(matches), "skipped_by_conditions": skipped, "with_unknown_conditions": unknown_total,
            "actions": [a["type"] for a in clean["actions"]], "events": matches, "side_effects": False}

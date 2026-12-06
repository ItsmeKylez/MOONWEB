"""AutoMod per-rule management (Moderation V2, Phase 7a).

The anti-spam engine (`cogs/antispam.py`) already detects 12 kinds of violation and keeps ONE
server-wide configuration row (`antispam_config`). This module gives each violation kind its own
*optional* override row in `automod_rules`:

    enabled, threshold, points, action, exempt roles, exempt channels, log channel.

Design rules (so nothing existing changes behind anyone's back):
  * No row for a rule  = the rule behaves exactly as `antispam_config` says. A server that never
    touches the new page has identical behaviour.
  * `antispam_config.enabled` stays the master switch; rule rows only matter while it is on.
  * Every function that takes a decision (`effective_cfg`, `filter_violations`, `route`,
    `points_for`) is pure (no Discord, no database) so it can be tested directly.

Rule keys are the engine's own violation names (kept as they are so the engine and the stored rows
can't drift apart).
"""
from __future__ import annotations

import json
import time
from typing import Any

# Engine violation key -> catalog entry.
#   kind "threshold": has a number (`col` in antispam_config); 0 in antispam_config = off
#   kind "switch":    on/off only (`col` is a 0/1 column)
#   kind "words":     uses the server's banned-words list (managed on the existing Anti-spam page)
RULES: dict[str, dict[str, Any]] = {
    "rate":       {"label": "Message flood", "kind": "threshold", "col": "msg_rate", "unit": "messages per window", "min": 2, "max": 50, "always_on": True,
                   "desc": "Too many messages in a short time (the time window is set on the Anti-spam page)."},
    "duplicados": {"label": "Repeated messages", "kind": "threshold", "col": "dup_limit", "unit": "similar messages", "min": 2, "max": 20,
                   "desc": "The same (or almost the same) message sent again and again."},
    "menciones":  {"label": "Mass mentions", "kind": "threshold", "col": "mention_limit", "unit": "mentions in one message", "min": 2, "max": 50,
                   "desc": "Too many users or roles mentioned in a single message."},
    "everyone":   {"label": "@everyone / @here", "kind": "switch", "col": "block_everyone",
                   "desc": "Using @everyone or @here without the permission to."},
    "mayusculas": {"label": "Excessive capitals", "kind": "threshold", "col": "caps_percent", "unit": "% capitals", "min": 30, "max": 100,
                   "desc": "Long messages written mostly in capital letters."},
    "emojis":     {"label": "Emoji spam", "kind": "threshold", "col": "emoji_limit", "unit": "emojis in one message", "min": 2, "max": 100,
                   "desc": "Too many emojis in a single message."},
    "saltos":     {"label": "Line-break spam", "kind": "threshold", "col": "newline_limit", "unit": "line breaks in one message", "min": 2, "max": 100,
                   "desc": "Messages that are mostly empty lines."},
    "adjuntos":   {"label": "Attachment spam", "kind": "threshold", "col": "attach_limit", "unit": "attachments in one message", "min": 2, "max": 20,
                   "desc": "Too many files attached to one message."},
    "invitacion": {"label": "Discord invites", "kind": "switch", "col": "block_invites",
                   "desc": "Invite links to other Discord servers."},
    "enlace":     {"label": "Links", "kind": "switch", "col": "block_links",
                   "desc": "Any web link (off by default on most servers)."},
    "caracteres": {"label": "Zalgo / invisible characters", "kind": "switch", "col": "block_zalgo",
                   "desc": "Garbled stacked characters and invisible text."},
    "palabra":    {"label": "Banned words", "kind": "words", "col": None, "always_on": True,
                   "desc": "Words and patterns from the banned-words list (edited on the Anti-spam page)."},
}

# What the engine does when the rule triggers.
#   escalate = add heat points; the server-wide warn / mute / kick / ban ladder decides (today's behaviour)
#   delete   = delete the message and log it; no points, no case
#   warn     = delete (if the server deletes by default) + warning case + public notice; no points
#   timeout  = delete (same) + timeout for the server's mute length + case; no points
ACTIONS: dict[str, str] = {
    "escalate": "Add points (server-wide escalation)",
    "delete": "Delete the message only",
    "warn": "Warn the member",
    "timeout": "Time the member out",
}
# Severity order used when one message breaks several direct-action rules: the strongest runs, once.
_SEVERITY = {"delete": 0, "warn": 1, "timeout": 2}

MAX_EXEMPT = 25
POINTS_MIN, POINTS_MAX = 1, 20


# ---------------------------------------------------------------- pure helpers
def _ids(raw) -> list[int]:
    """Stored JSON text (or list) -> list of ints. Anything unreadable = empty, never an exception."""
    if raw in (None, ""):
        return []
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return []
    out = []
    for v in data if isinstance(data, list) else []:
        try:
            n = int(v)
        except (TypeError, ValueError):
            continue
        if 0 < n < 2 ** 63 and n not in out:
            out.append(n)
    return out


def normalize_row(row: dict) -> dict:
    """DB row -> the shape the engine and API use (ints, lists)."""
    return {
        "rule": row["rule"],
        "enabled": None if row.get("enabled") is None else bool(row["enabled"]),
        "threshold": row.get("threshold"),
        "points": row.get("points"),
        "action": row.get("action") if row.get("action") in ACTIONS else "escalate",
        "exempt_roles": _ids(row.get("exempt_roles")),
        "exempt_channels": _ids(row.get("exempt_channels")),
        "log_channel_id": row.get("log_channel_id") or None,
        "updated_by": row.get("updated_by"),
        "updated_at": row.get("updated_at"),
    }


def global_state(key: str, cfg: dict) -> dict:
    """What the rule does with NO override row, read from antispam_config."""
    r = RULES[key]
    if r["kind"] == "threshold":
        v = int(cfg.get(r["col"]) or 0)
        return {"enabled": True if r.get("always_on") else v > 0, "threshold": v or None}
    if r["kind"] == "switch":
        return {"enabled": bool(cfg.get(r["col"])), "threshold": None}
    return {"enabled": True, "threshold": None}


def effective_state(key: str, cfg: dict, row: dict | None) -> dict:
    """Merged view of one rule: override first, server-wide setting for whatever the override leaves empty."""
    g = global_state(key, cfg)
    if row is None:
        return {**g, "points": None, "action": "escalate", "exempt_roles": [], "exempt_channels": [], "log_channel_id": None, "custom": False}
    th = row["threshold"] if row["threshold"] is not None else g["threshold"]
    en = g["enabled"] if row["enabled"] is None else row["enabled"]
    return {"enabled": en, "threshold": th, "points": row["points"], "action": row["action"],
            "exempt_roles": row["exempt_roles"], "exempt_channels": row["exempt_channels"],
            "log_channel_id": row["log_channel_id"], "custom": True}


def effective_cfg(cfg: dict, rules: dict[str, dict]) -> dict:
    """A COPY of the antispam config with the rule overrides applied, so `_inspect` runs unchanged.
    Called only when at least one rule row exists."""
    eff = dict(cfg)
    for key, row in rules.items():
        meta = RULES.get(key)
        if meta is None or meta["col"] is None:
            continue
        col = meta["col"]
        if meta["kind"] == "threshold":
            if row["threshold"] is not None:
                eff[col] = row["threshold"]
            if row["enabled"] is False and not meta.get("always_on"):
                eff[col] = 0
        elif row["enabled"] is not None:
            eff[col] = 1 if row["enabled"] else 0
    return eff


def filter_violations(violations: list[str], rules: dict[str, dict], role_ids, channel_ids) -> list[str]:
    """Drop violations whose rule is switched off, or whose rule exempts this member's role / this channel
    (or its category). `role_ids` / `channel_ids` are iterables of ints."""
    roles, chans = set(role_ids), set(channel_ids)
    kept = []
    for v in violations:
        row = rules.get(v)
        if row is not None:
            if row["enabled"] is False:
                continue
            if roles & set(row["exempt_roles"]) or chans & set(row["exempt_channels"]):
                continue
        kept.append(v)
    return kept


def route(violations: list[str], rules: dict[str, dict]) -> tuple[list[str], dict[str, str]]:
    """Split violations into (heat violations, {direct violation: action})."""
    heat, direct = [], {}
    for v in violations:
        act = (rules.get(v) or {}).get("action", "escalate")
        if act == "escalate" or act not in _SEVERITY:
            heat.append(v)
        else:
            direct[v] = act
    return heat, direct


def strongest(direct: dict[str, str]) -> str | None:
    return max(direct.values(), key=lambda a: _SEVERITY[a]) if direct else None


def points_for(violations: list[str], rules: dict[str, dict], defaults: dict[str, int]) -> int:
    total = 0
    for v in violations:
        p = (rules.get(v) or {}).get("points")
        total += p if p else defaults[v]
    return total


def log_channel_for(violations: list[str], rules: dict[str, dict]) -> int | None:
    for v in violations:
        ch = (rules.get(v) or {}).get("log_channel_id")
        if ch:
            return ch
    return None


def _int(v, lo, hi, what):
    if isinstance(v, bool) or not isinstance(v, (int, str)) or (isinstance(v, str) and not v.strip().lstrip("-").isdigit()):
        raise ValueError(f"{what} must be a whole number.")
    n = int(v)
    if not lo <= n <= hi:
        raise ValueError(f"{what} must be between {lo} and {hi}.")
    return n


def _id_list(v, what) -> list[int]:
    if v is None:
        return []
    if not isinstance(v, list):
        raise ValueError(f"{what} must be a list.")
    out = []
    for x in v:
        if isinstance(x, bool) or not str(x).isdigit() or len(str(x)) > 20 or int(x) <= 0:
            raise ValueError(f"{what} contains an invalid ID.")
        if int(x) not in out:
            out.append(int(x))
    if len(out) > MAX_EXEMPT:
        raise ValueError(f"{what}: at most {MAX_EXEMPT} entries.")
    return out


def validate(key: str, body: dict, cfg: dict) -> dict:
    """Body of PUT -> clean values for the row. Raises ValueError with a plain-language message.
    Unknown keys are rejected rather than ignored so a typo can't silently do nothing."""
    meta = RULES.get(key)
    if meta is None:
        raise ValueError("Unknown rule.")
    extra = set(body) - {"enabled", "threshold", "points", "action", "exempt_roles", "exempt_channels", "log_channel_id"}
    if extra:
        raise ValueError(f"Unknown field: {sorted(extra)[0]}.")
    if not isinstance(body.get("enabled"), bool):
        raise ValueError("enabled must be true or false.")
    out: dict[str, Any] = {"enabled": body["enabled"]}
    th = body.get("threshold")
    if meta["kind"] == "threshold":
        out["threshold"] = None if th in (None, "") else _int(th, meta["min"], meta["max"], f"Limit ({meta['unit']})")
        if body["enabled"] and out["threshold"] is None and not global_state(key, cfg)["threshold"]:
            raise ValueError(f"Set a limit ({meta['unit']}) to turn this rule on.")
    elif th not in (None, ""):
        raise ValueError("This rule has no limit to set.")
    else:
        out["threshold"] = None
    pts = body.get("points")
    out["points"] = None if pts in (None, "") else _int(pts, POINTS_MIN, POINTS_MAX, "Points")
    act = body.get("action", "escalate") or "escalate"
    if act not in ACTIONS:
        raise ValueError("Unknown action.")
    out["action"] = act
    out["exempt_roles"] = _id_list(body.get("exempt_roles"), "Exempt roles")
    out["exempt_channels"] = _id_list(body.get("exempt_channels"), "Exempt channels")
    lc = body.get("log_channel_id")
    if lc in (None, "", 0, "0"):
        out["log_channel_id"] = None
    elif isinstance(lc, bool) or not str(lc).isdigit() or len(str(lc)) > 20:
        raise ValueError("Log channel is not valid.")
    else:
        out["log_channel_id"] = int(lc)
    return out


# ---------------------------------------------------------------- database
def _cache(db) -> dict[int, dict[str, dict]]:
    c = getattr(db, "_automod_cache", None)
    if c is None:
        c = db._automod_cache = {}
    return c


def invalidate(db, guild_id: int) -> None:
    _cache(db).pop(guild_id, None)


async def get_rules(db, guild_id: int) -> dict[str, dict]:
    """{rule key: normalized row}. Cached per guild (the engine calls this on every message);
    empty dict when the server has never customised anything."""
    cache = _cache(db)
    if guild_id in cache:
        return cache[guild_id]
    rows = await db.fetchall("SELECT * FROM automod_rules WHERE guild_id=?", (guild_id,))
    rules = {r["rule"]: normalize_row(r) for r in rows if r["rule"] in RULES}
    cache[guild_id] = rules
    return rules


async def save_rule(db, guild_id: int, key: str, values: dict, user_id: int) -> None:
    await db.execute(
        "INSERT INTO automod_rules (guild_id, rule, enabled, threshold, points, action, exempt_roles, exempt_channels, "
        "log_channel_id, updated_by, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?) "
        "ON CONFLICT(guild_id, rule) DO UPDATE SET enabled=excluded.enabled, threshold=excluded.threshold, "
        "points=excluded.points, action=excluded.action, exempt_roles=excluded.exempt_roles, "
        "exempt_channels=excluded.exempt_channels, log_channel_id=excluded.log_channel_id, "
        "updated_by=excluded.updated_by, updated_at=excluded.updated_at",
        (guild_id, key, int(values["enabled"]), values["threshold"], values["points"], values["action"],
         json.dumps(values["exempt_roles"]), json.dumps(values["exempt_channels"]), values["log_channel_id"],
         user_id, int(time.time())))
    invalidate(db, guild_id)


async def reset_rule(db, guild_id: int, key: str) -> bool:
    """Back to the server-wide setting. Returns False when there was nothing to reset."""
    had = await db.fetchval("SELECT COUNT(*) FROM automod_rules WHERE guild_id=? AND rule=?", (guild_id, key), 0)
    if had:
        await db.execute("DELETE FROM automod_rules WHERE guild_id=? AND rule=?", (guild_id, key))
    invalidate(db, guild_id)
    return bool(had)


def public_state(key: str, cfg: dict, row: dict | None) -> dict:
    """One rule as the API returns it (IDs as strings: they exceed JavaScript's safe integer range)."""
    meta = RULES[key]
    e = effective_state(key, cfg, row)
    g = global_state(key, cfg)
    return {"key": key, "label": meta["label"], "desc": meta["desc"], "kind": meta["kind"],
            "unit": meta.get("unit"), "min": meta.get("min"), "max": meta.get("max"),
            "always_on": bool(meta.get("always_on")),
            "default_points": None,   # filled by the caller from the engine's table
            "custom": e["custom"], "enabled": e["enabled"], "threshold": e["threshold"],
            "server_enabled": g["enabled"], "server_threshold": g["threshold"],
            "points": e["points"], "action": e["action"],
            "exempt_roles": [str(i) for i in e["exempt_roles"]],
            "exempt_channels": [str(i) for i in e["exempt_channels"]],
            "log_channel_id": str(e["log_channel_id"]) if e["log_channel_id"] else None,
            "updated_by": str(row["updated_by"]) if row and row.get("updated_by") else None,
            "updated_at": row.get("updated_at") if row else None}

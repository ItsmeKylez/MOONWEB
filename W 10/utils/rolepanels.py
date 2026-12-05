"""Self-Service role panels managed from the dashboard (Feature 1 gap: editor + publishing).

A "panel" IS an existing role menu (tables `role_menus` / `role_menu_options`, the same rows `/rolemenu` uses),
so panels made with the slash commands show up here and the reverse. No schema change.
Pure SQL + validation; Discord objects are duck-typed so tests can fake them.
"""
from __future__ import annotations

import re

from utils import selfservice

MAX_PANELS = 25            # per server
MAX_OPTIONS = 25           # Discord select limit
TITLE_MAX, DESC_MAX = 200, 2000
LABEL_MAX, OPT_DESC_MAX = 100, 100
_EMOJI_CUSTOM = re.compile(r"^<a?:[A-Za-z0-9_]{2,32}:[0-9]{15,22}>$")


def _text(v, name: str, maxlen: int, *, required: bool = False) -> str | None:
    if v is None:
        if required:
            raise ValueError(f"{name} is required.")
        return None
    if not isinstance(v, str):
        raise ValueError(f"{name} must be text.")
    v = v.strip()
    if not v:
        if required:
            raise ValueError(f"{name} is required.")
        return None
    if len(v) > maxlen:
        raise ValueError(f"{name} must be at most {maxlen} characters.")
    return v


def _emoji(v) -> str | None:
    v = _text(v, "Emoji", 64)
    if v is None:
        return None
    if _EMOJI_CUSTOM.match(v):
        return v
    # a plain unicode emoji: short, no letters/digits/whitespace/angle brackets (blocks injected text)
    if len(v) > 16 or any(ch.isalnum() or ch.isspace() or ch in "<>@#&" for ch in v):
        raise ValueError("Emoji must be a single emoji.")
    return v


def clean_option(o) -> dict:
    if not isinstance(o, dict):
        raise ValueError("Each option must be an object.")
    rid = o.get("role_id")
    try:
        rid = int(str(rid))
        if rid <= 0:
            raise ValueError
    except (TypeError, ValueError):
        raise ValueError("Each option needs a valid role.")
    return {"role_id": rid, "label": _text(o.get("label"), "Option label", LABEL_MAX),
            "emoji": _emoji(o.get("emoji")), "description": _text(o.get("description"), "Option description", OPT_DESC_MAX)}


def clean(body, current: dict | None = None) -> dict:
    """Validate a create / update body. On update, omitted keys keep the current value (options too)."""
    if not isinstance(body, dict):
        raise ValueError("Body must be an object.")
    cur = current or {}
    out = {"title": cur.get("title"), "description": cur.get("description"), "max_roles": cur.get("max_roles") or 0,
           "options": None}
    if "title" in body or current is None:
        out["title"] = _text(body.get("title"), "Title", TITLE_MAX, required=True)
    if "description" in body:
        out["description"] = _text(body.get("description"), "Description", DESC_MAX)
    if "max_roles" in body:
        m = body["max_roles"]
        if isinstance(m, bool) or not isinstance(m, int) or not 0 <= m <= MAX_OPTIONS:
            raise ValueError(f"Max roles must be a whole number from 0 (no limit) to {MAX_OPTIONS}.")
        out["max_roles"] = m
    if "options" in body:
        opts = body["options"]
        if not isinstance(opts, list):
            raise ValueError("Options must be a list.")
        if len(opts) > MAX_OPTIONS:
            raise ValueError(f"A panel admits at most {MAX_OPTIONS} options.")
        cleaned = [clean_option(o) for o in opts]
        if len({o["role_id"] for o in cleaned}) != len(cleaned):
            raise ValueError("The same role can't be in a panel twice.")
        out["options"] = cleaned
    return out


async def check_options(bot, guild, options: list[dict], existing_role_ids: set[int]) -> None:
    """Server-side role rules. A role must exist here and be safe for self-service. A role that is ALREADY in the
    panel (made with /rolemenu earlier) is kept even if it is no longer safe, but is reported by `describe` and
    never offered to members (selfservice filters it). Raises ValueError with a readable message."""
    protected = await selfservice._protected_ids(bot, guild)
    for o in options:
        role = guild.get_role(o["role_id"])
        if role is None:
            raise ValueError("One of the roles doesn't exist in this server.")
        if o["role_id"] in existing_role_ids:
            continue
        why = await selfservice.role_block_reason(bot, guild, role, protected=protected)
        if why:
            raise ValueError(f"{role.name}: {why}")


async def get(db, guild_id: int, pid: int) -> dict | None:
    return await db.fetchone("SELECT * FROM role_menus WHERE id=? AND guild_id=?", (pid, guild_id))


async def options_of(db, pid: int) -> list[dict]:
    return await db.fetchall("SELECT * FROM role_menu_options WHERE menu_id=? ORDER BY id", (pid,))


async def count(db, guild_id: int) -> int:
    return await db.fetchval("SELECT COUNT(*) FROM role_menus WHERE guild_id=?", (guild_id,), 0)


async def _replace_options(db, pid: int, options: list[dict]) -> None:
    await db.execute("DELETE FROM role_menu_options WHERE menu_id=?", (pid,))
    for o in options:
        role_label = o["label"] or str(o["role_id"])
        await db.execute("INSERT INTO role_menu_options (menu_id, role_id, label, emoji, description) VALUES (?,?,?,?,?)",
                         (pid, o["role_id"], role_label, o["emoji"], o["description"]))


async def create(db, guild_id: int, f: dict, role_names: dict[int, str]) -> int:
    if await count(db, guild_id) >= MAX_PANELS:
        raise ValueError(f"A server can have at most {MAX_PANELS} panels.")
    pid = await db.execute("INSERT INTO role_menus (guild_id, title, description, max_roles) VALUES (?,?,?,?)",
                           (guild_id, f["title"], f["description"], f["max_roles"]))
    if f["options"]:
        await _replace_options(db, pid, _with_labels(f["options"], role_names))
    return pid


async def update(db, guild_id: int, pid: int, f: dict, role_names: dict[int, str]) -> None:
    await db.execute("UPDATE role_menus SET title=?, description=?, max_roles=? WHERE id=? AND guild_id=?",
                     (f["title"], f["description"], f["max_roles"], pid, guild_id))
    if f["options"] is not None:
        await _replace_options(db, pid, _with_labels(f["options"], role_names))


def _with_labels(options: list[dict], role_names: dict[int, str]) -> list[dict]:
    return [{**o, "label": (o["label"] or role_names.get(o["role_id"]) or str(o["role_id"]))[:LABEL_MAX]} for o in options]


async def delete(db, guild_id: int, pid: int) -> None:
    await db.execute("DELETE FROM role_menu_options WHERE menu_id=?", (pid,))
    await db.execute("DELETE FROM role_menus WHERE id=? AND guild_id=?", (pid, guild_id))


async def set_published(db, guild_id: int, pid: int, channel_id: int | None, message_id: int | None) -> None:
    await db.execute("UPDATE role_menus SET channel_id=?, message_id=? WHERE id=? AND guild_id=?",
                     (channel_id, message_id, pid, guild_id))


async def describe(bot, guild, row: dict) -> dict:
    """JSON shape for the dashboard: ids as strings, each option with whether members can actually use it."""
    protected = await selfservice._protected_ids(bot, guild)
    opts = []
    for o in await options_of(bot.db, row["id"]):
        role = guild.get_role(o["role_id"])
        why = await selfservice.role_block_reason(bot, guild, role, protected=protected)
        opts.append({"role_id": str(o["role_id"]), "role_name": role.name if role else None, "label": o["label"],
                     "emoji": o["emoji"], "description": o["description"], "usable": why is None, "problem": why})
    ch = guild.get_channel(row["channel_id"]) if row.get("channel_id") else None
    return {"id": str(row["id"]), "title": row["title"], "description": row["description"], "max_roles": row["max_roles"] or 0,
            "options": opts, "published": bool(row.get("channel_id") and row.get("message_id")),
            "channel_id": str(row["channel_id"]) if row.get("channel_id") else None, "channel_name": ch.name if ch else None,
            "message_id": str(row["message_id"]) if row.get("message_id") else None,
            "usable_options": sum(1 for x in opts if x["usable"])}


def snap(row: dict | None, options: list[dict] | None = None) -> dict | None:
    """Audit snapshot: ids/titles only, never anything a member typed."""
    if row is None:
        return None
    return {"id": row["id"], "title": row["title"], "max_roles": row["max_roles"] or 0,
            "roles": [str(o["role_id"]) for o in (options or [])],
            "channel_id": str(row["channel_id"]) if row.get("channel_id") else None}

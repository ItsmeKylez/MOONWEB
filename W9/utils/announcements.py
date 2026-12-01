"""Announcement Manager core (Feature 3).

Staff write an announcement (an embed + an optional mention), keep it as a draft, schedule it or send it now.
Pure SQL plus `deliver()` which talks to Discord through duck-typed objects (so tests can fake them).

States:  draft -> scheduled -> sending -> sent | failed.   scheduled -> draft (cancel schedule).   failed -> sending (retry).
  * `sent` is final (the Discord message is never edited or deleted from here).
  * A row is CLAIMED atomically before sending (token), so the 30 s scheduler and a manual "send now" can never both post it.
  * The scheduler reads the database, so a restart loses nothing. A schedule missed by more than MISSED_GRACE seconds
    (bot was down) is marked failed instead of posting something stale.
  * A row left in `sending` by a crash becomes `failed` ("may or may not have been posted"): it is never re-sent silently.
"""
from __future__ import annotations

import re
import secrets
import time

import config

TITLE_MAX = 256
BODY_MAX = 4000
IMAGE_MAX = 500
MAX_ROWS = 500                # per server (drafts + history): stops unbounded growth
MAX_SCHEDULED = 50
MAX_AHEAD = 365 * 86400
MIN_AHEAD = 30                # seconds: a schedule must be in the future
MISSED_GRACE = 3600
STUCK_AFTER = 300
PER_PAGE = 25
STATUSES = ("draft", "scheduled", "sending", "sent", "failed")
EDITABLE = ("draft", "scheduled", "failed")
MENTIONS = ("none", "everyone", "here", "role")
_HEX = re.compile(r"^#?([0-9a-fA-F]{6})$")
_FIELDS = ("title", "body", "color", "channel_id", "mention", "role_id", "image_url")


def uses_broad_mention(mention: str | None) -> bool:
    return mention in ("everyone", "here")


def clean(body: dict, current: dict | None = None) -> dict:
    """Validate the editable fields. With `current`, only keys present in `body` change (PUT merges). Raises ValueError."""
    if not isinstance(body, dict):
        raise ValueError("Send a JSON object.")
    out = {k: (current or {}).get(k) for k in _FIELDS} if current else {"title": "", "body": "", "color": config.COLOR_PRIMARY, "channel_id": None,
                                                                          "mention": "none", "role_id": None, "image_url": None}
    for k in ("title", "body"):
        if k in body:
            v = body[k]
            if v is None:
                v = ""
            if not isinstance(v, str):
                raise ValueError(f"{k.capitalize()} must be text.")
            v = v.strip()
            if len(v) > (TITLE_MAX if k == "title" else BODY_MAX):
                raise ValueError(f"{k.capitalize()} is too long (max {TITLE_MAX if k == 'title' else BODY_MAX} characters).")
            out[k] = v
    if "color" in body:
        c = body["color"]
        if isinstance(c, bool) or c is None or c == "":
            out["color"] = config.COLOR_PRIMARY
        elif isinstance(c, int) and 0 <= c <= 0xFFFFFF:
            out["color"] = c
        elif isinstance(c, str) and _HEX.match(c.strip()):
            out["color"] = int(_HEX.match(c.strip()).group(1), 16)
        else:
            raise ValueError("Colour must be a hex value like #5865F2.")
    if "channel_id" in body:
        c = body["channel_id"]
        if c in (None, ""):
            out["channel_id"] = None
        else:
            s = str(c).strip()
            if isinstance(c, bool) or not s.isdigit() or not 0 < int(s) < 2 ** 63:
                raise ValueError("Pick a valid channel.")
            out["channel_id"] = int(s)
    if "mention" in body:
        if body["mention"] not in MENTIONS:
            raise ValueError("Mention must be none, everyone, here or role.")
        out["mention"] = body["mention"]
    if "role_id" in body:
        r = body["role_id"]
        if r in (None, ""):
            out["role_id"] = None
        else:
            s = str(r).strip()
            if isinstance(r, bool) or not s.isdigit() or not 0 < int(s) < 2 ** 63:
                raise ValueError("Pick a valid role.")
            out["role_id"] = int(s)
    if "image_url" in body:
        u = body["image_url"]
        if u in (None, ""):
            out["image_url"] = None
        else:
            if not isinstance(u, str) or len(u.strip()) > IMAGE_MAX or not re.match(r"^https://[^\s<>\"']+$", u.strip()):
                raise ValueError("The image must be a link starting with https://.")
            out["image_url"] = u.strip()
    if out["mention"] == "role":
        if not out["role_id"]:
            raise ValueError("Choose which role to mention.")
    else:
        out["role_id"] = None
    if not out["title"] and not out["body"]:
        raise ValueError("Write a title or some text.")
    return out


async def create(db, guild_id: int, user_id: int, fields: dict) -> int:
    now = int(time.time())
    if await db.fetchval("SELECT COUNT(*) FROM announcements WHERE guild_id=?", (guild_id,), 0) >= MAX_ROWS:
        raise ValueError(f"This server already has {MAX_ROWS} announcements. Delete old ones first.")
    return await db.execute(
        "INSERT INTO announcements (guild_id,title,body,color,channel_id,mention,role_id,image_url,status,created_by,created_at,updated_by,updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,'draft',?,?,?,?)",
        (guild_id, fields["title"], fields["body"], fields["color"], fields["channel_id"], fields["mention"], fields["role_id"],
         fields["image_url"], user_id, now, user_id, now))


async def get(db, guild_id: int, aid: int) -> dict | None:
    return await db.fetchone("SELECT * FROM announcements WHERE guild_id=? AND id=?", (guild_id, aid))


async def counts(db, guild_id: int) -> dict:
    rows = await db.fetchall("SELECT status, COUNT(*) AS n FROM announcements WHERE guild_id=? GROUP BY status", (guild_id,))
    out = {s: 0 for s in STATUSES}
    out.update({r["status"]: r["n"] for r in rows})
    return out


async def list_(db, guild_id: int, status: str | None, page: int) -> tuple[list[dict], int]:
    where, params = "guild_id=?", [guild_id]
    if status:
        where += " AND status=?"; params.append(status)
    total = await db.fetchval(f"SELECT COUNT(*) FROM announcements WHERE {where}", tuple(params), 0)
    order = "CASE status WHEN 'scheduled' THEN 0 WHEN 'sending' THEN 1 ELSE 2 END, " \
            "CASE WHEN status='scheduled' THEN scheduled_at END ASC, COALESCE(sent_at, updated_at) DESC, id DESC"
    rows = await db.fetchall(f"SELECT * FROM announcements WHERE {where} ORDER BY {order} LIMIT ? OFFSET ?",
                             (*params, PER_PAGE, (page - 1) * PER_PAGE))
    return rows, total


async def update(db, guild_id: int, aid: int, user_id: int, fields: dict) -> bool:
    """Only draft / scheduled / failed rows can change. Returns False when the row is not editable (or gone)."""
    cur = await get(db, guild_id, aid)
    if not cur or cur["status"] not in EDITABLE:
        return False
    await db.execute(
        "UPDATE announcements SET title=?,body=?,color=?,channel_id=?,mention=?,role_id=?,image_url=?,updated_by=?,updated_at=? "
        "WHERE guild_id=? AND id=? AND status IN ('draft','scheduled','failed')",
        (fields["title"], fields["body"], fields["color"], fields["channel_id"], fields["mention"], fields["role_id"],
         fields["image_url"], user_id, int(time.time()), guild_id, aid))
    return True


def check_when(ts, now: int | None = None) -> int:
    now = now or int(time.time())
    if isinstance(ts, bool) or not isinstance(ts, int):
        raise ValueError("scheduled_at must be a Unix time in seconds.")
    if ts < now + MIN_AHEAD:
        raise ValueError("Pick a time at least a minute in the future.")
    if ts > now + MAX_AHEAD:
        raise ValueError("You can schedule at most one year ahead.")
    return ts


async def schedule(db, guild_id: int, aid: int, user_id: int, ts: int) -> str | None:
    """None = ok, else a plain-language reason."""
    cur = await get(db, guild_id, aid)
    if not cur:
        return "Announcement not found."
    if cur["status"] not in ("draft", "scheduled", "failed"):
        return "Only a draft, scheduled or failed announcement can be scheduled."
    if cur["status"] != "scheduled" and await db.fetchval("SELECT COUNT(*) FROM announcements WHERE guild_id=? AND status='scheduled'", (guild_id,), 0) >= MAX_SCHEDULED:
        return f"At most {MAX_SCHEDULED} announcements can be scheduled at once."
    await db.execute("UPDATE announcements SET status='scheduled', scheduled_at=?, last_error=NULL, updated_by=?, updated_at=? "
                     "WHERE guild_id=? AND id=? AND status IN ('draft','scheduled','failed')", (ts, user_id, int(time.time()), guild_id, aid))
    return None


async def unschedule(db, guild_id: int, aid: int, user_id: int) -> bool:
    cur = await get(db, guild_id, aid)
    if not cur or cur["status"] != "scheduled":
        return False
    await db.execute("UPDATE announcements SET status='draft', scheduled_at=NULL, updated_by=?, updated_at=? WHERE guild_id=? AND id=? AND status='scheduled'",
                     (user_id, int(time.time()), guild_id, aid))
    return True


async def delete(db, guild_id: int, aid: int) -> str | None:
    cur = await get(db, guild_id, aid)
    if not cur:
        return "Announcement not found."
    if cur["status"] in ("scheduled", "sending"):
        return "Cancel the schedule first." if cur["status"] == "scheduled" else "It is being sent right now."
    await db.execute("DELETE FROM announcements WHERE guild_id=? AND id=? AND status NOT IN ('scheduled','sending')", (guild_id, aid))
    return None


async def claim(db, guild_id: int, aid: int) -> dict | None:
    """Atomically take a row for sending. Returns the row, or None when someone else has it / it is not sendable."""
    token = secrets.token_hex(8)
    await db.execute("UPDATE announcements SET status='sending', claim=?, claimed_at=? WHERE guild_id=? AND id=? AND status IN ('draft','scheduled','failed')",
                     (token, int(time.time()), guild_id, aid))
    row = await get(db, guild_id, aid)
    return row if row and row["status"] == "sending" and row["claim"] == token else None


async def finish(db, row: dict, ok: bool, *, message_id: int | None = None, error: str | None = None) -> None:
    now = int(time.time())
    if ok:
        await db.execute("UPDATE announcements SET status='sent', sent_at=?, message_id=?, last_error=NULL, claim=NULL WHERE id=? AND claim=?",
                         (now, message_id, row["id"], row["claim"]))
    else:
        await db.execute("UPDATE announcements SET status='failed', last_error=?, claim=NULL, scheduled_at=NULL WHERE id=? AND claim=?",
                         ((error or "Unknown error")[:300], row["id"], row["claim"]))


async def due(db, now: int | None = None) -> list[dict]:
    return await db.fetchall("SELECT * FROM announcements WHERE status='scheduled' AND scheduled_at<=? ORDER BY scheduled_at ASC LIMIT 20", (now or int(time.time()),))


async def recover_stuck(db, now: int | None = None) -> int:
    now = now or int(time.time())
    rows = await db.fetchall("SELECT id FROM announcements WHERE status='sending' AND claimed_at<?", (now - STUCK_AFTER,))
    for r in rows:
        await db.execute("UPDATE announcements SET status='failed', claim=NULL, scheduled_at=NULL, "
                         "last_error='Sending was interrupted. It may or may not have been posted: check the channel before retrying.' WHERE id=? AND status='sending'", (r["id"],))
    return len(rows)


# ---------------------------------------------------------------- Discord side
def mention_text(row: dict) -> str:
    return {"everyone": "@everyone", "here": "@here"}.get(row["mention"], f"<@&{row['role_id']}>" if row["mention"] == "role" and row["role_id"] else "")


def target_problem(guild, row: dict) -> str | None:
    """Why this announcement can't be posted right now (channel, bot permissions, role), or None. Duck-typed."""
    ch = guild.get_channel(row["channel_id"]) if row.get("channel_id") else None
    if ch is None or not callable(getattr(ch, "send", None)):
        return "Choose a text channel of this server."
    perms = ch.permissions_for(guild.me)
    missing = [n for n, ok in (("View Channel", perms.view_channel), ("Send Messages", perms.send_messages), ("Embed Links", perms.embed_links)) if not ok]
    if missing:
        return f"The bot needs these permissions in #{ch.name}: {', '.join(missing)}."
    if row["mention"] in ("everyone", "here") and not perms.mention_everyone:
        return f"The bot needs the Mention Everyone permission in #{ch.name} for this mention."
    if row["mention"] == "role":
        role = guild.get_role(row["role_id"]) if row.get("role_id") else None
        if role is None:
            return "The role to mention no longer exists."
        if role.is_default() or getattr(role, "managed", False):
            return "That role can't be mentioned."
        if not role.mentionable and not perms.mention_everyone:
            return f"{role.name} isn't mentionable and the bot can't mention every role in #{ch.name}."
    return None


def build_embed(row: dict):
    import discord
    e = discord.Embed(title=row["title"] or None, description=row["body"] or None, color=row["color"])
    if row.get("image_url"):
        e.set_image(url=row["image_url"])
    return e


async def deliver(bot, row: dict) -> tuple[bool, str | None, int | None]:
    """Post a CLAIMED row. Returns (ok, error, message_id). Never raises for Discord problems."""
    import discord
    guild = bot.get_guild(row["guild_id"])
    if guild is None:
        return False, "The bot is no longer in that server.", None
    problem = target_problem(guild, row)
    if problem:
        return False, problem, None
    ch = guild.get_channel(row["channel_id"])
    m = row["mention"]
    allowed = discord.AllowedMentions(everyone=m in ("everyone", "here"), roles=[discord.Object(id=row["role_id"])] if m == "role" else False, users=False)
    try:
        msg = await ch.send(content=mention_text(row) or None, embed=build_embed(row), allowed_mentions=allowed)
    except discord.Forbidden:
        return False, "Discord refused: the bot can't post in that channel.", None
    except discord.HTTPException as exc:
        return False, f"Discord error: {getattr(exc, 'text', None) or exc}"[:300], None
    return True, None, msg.id

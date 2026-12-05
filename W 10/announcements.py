"""Announcement Manager core (Feature 3).

Staff write an announcement (an embed + an optional mention), keep it as a draft, schedule it or send it now.
Pure SQL plus `deliver()` which talks to Discord through duck-typed objects (so tests can fake them).

States:  draft -> scheduled -> sending -> sent | failed.   scheduled -> draft (cancel schedule).   failed -> sending (retry).
  * `sent` is final (the Discord message is never edited or deleted from here).
  * A row is CLAIMED atomically before sending (token), so the 30 s scheduler and a manual "send now" can never both post it.
  * The scheduler reads the database, so a restart loses nothing. A schedule missed by more than MISSED_GRACE seconds
    (bot was down) is marked failed instead of posting something stale.
  * A row left in `sending` by a crash becomes `failed` ("may or may not have been posted"): it is never re-sent silently.

Multi-channel (Stage 3): one announcement can go to up to MAX_CHANNELS channels. Each channel has a row in
`announcement_targets` (pending|sending|sent|failed, message id, error). `announcements.channel_id` mirrors the FIRST channel, and an
announcement with no target rows is a legacy single-channel row (targets are created the first time it is sent). The announcement is
`sent` only when EVERY channel was posted; otherwise it is `failed` with a per-channel breakdown. A retry posts ONLY to the channels
that are not `sent`, so nothing is posted twice, and a channel that was already posted to cannot be removed from the list.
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
MAX_CHANNELS = 10             # channels per announcement
TARGET_STATUSES = ("pending", "sending", "sent", "failed")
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


def _chan_id(c) -> int:
    s = str(c).strip() if c is not None else ""
    if isinstance(c, bool) or not s.isdigit() or not 0 < int(s) < 2 ** 63:
        raise ValueError("Pick a valid channel.")
    return int(s)


def clean(body: dict, current: dict | None = None) -> dict:
    """Validate the editable fields. With `current`, only keys present in `body` change (PUT merges). Raises ValueError."""
    if not isinstance(body, dict):
        raise ValueError("Send a JSON object.")
    out = {k: (current or {}).get(k) for k in _FIELDS} if current else {"title": "", "body": "", "color": config.COLOR_PRIMARY, "channel_id": None,
                                                                          "channel_ids": [], "mention": "none", "role_id": None, "image_url": None}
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
    if "channel_ids" in body:
        v = body["channel_ids"]
        if v is None:
            v = []
        if not isinstance(v, list):
            raise ValueError("Channels must be a list.")
        ids: list[int] = []
        for c in v:
            ids.append(_chan_id(c))
        ids = list(dict.fromkeys(ids))
        if len(ids) > MAX_CHANNELS:
            raise ValueError(f"Pick at most {MAX_CHANNELS} channels.")
        out["channel_ids"] = ids
    elif "channel_id" in body:
        c = body["channel_id"]
        out["channel_ids"] = [] if c in (None, "") else [_chan_id(c)]
    else:
        cur = current or {}
        out["channel_ids"] = list(cur.get("channel_ids") or ([cur["channel_id"]] if cur.get("channel_id") else []))
    out["channel_id"] = out["channel_ids"][0] if out["channel_ids"] else None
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
    aid = await db.execute(
        "INSERT INTO announcements (guild_id,title,body,color,channel_id,mention,role_id,image_url,status,created_by,created_at,updated_by,updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,'draft',?,?,?,?)",
        (guild_id, fields["title"], fields["body"], fields["color"], fields["channel_id"], fields["mention"], fields["role_id"],
         fields["image_url"], user_id, now, user_id, now))
    await set_targets(db, guild_id, aid, fields.get("channel_ids") or ([fields["channel_id"]] if fields["channel_id"] else []))
    return aid


# ---------------------------------------------------------------- per-channel targets
async def targets(db, aid: int) -> list[dict]:
    return await db.fetchall("SELECT * FROM announcement_targets WHERE announcement_id=? ORDER BY position, id", (aid,))


async def targets_for(db, aids: list[int]) -> dict[int, list[dict]]:
    out: dict[int, list[dict]] = {a: [] for a in aids}
    if aids:
        rows = await db.fetchall(f"SELECT * FROM announcement_targets WHERE announcement_id IN ({','.join('?' * len(aids))}) ORDER BY position, id", tuple(aids))
        for r in rows:
            out[r["announcement_id"]].append(r)
    return out


def view_targets(row: dict, tgts: list[dict]) -> list[dict]:
    """What to SHOW: the real rows, or one synthetic row for a legacy single-channel announcement (no target rows yet)."""
    if tgts:
        return tgts
    if not row.get("channel_id"):
        return []
    st = {"sent": "sent", "failed": "failed", "sending": "sending"}.get(row["status"], "pending")
    return [{"channel_id": row["channel_id"], "status": st, "message_id": row.get("message_id") if st == "sent" else None,
             "error": row.get("last_error") if st == "failed" else None, "sent_at": row.get("sent_at") if st == "sent" else None}]


async def channel_ids_of(db, row: dict) -> list[int]:
    t = await targets(db, row["id"])
    return [x["channel_id"] for x in t] if t else ([row["channel_id"]] if row.get("channel_id") else [])


async def set_targets(db, guild_id: int, aid: int, channel_ids: list[int]) -> None:
    """Make the target rows equal `channel_ids`. Channels already `sent` can't be removed (raises ValueError BEFORE any write)."""
    now_t = await targets(db, aid)
    keep = set(channel_ids)
    for t in now_t:
        if t["status"] == "sent" and t["channel_id"] not in keep:
            raise ValueError("A channel this announcement was already posted in can't be removed from the list.")
    have = {t["channel_id"] for t in now_t}
    for t in now_t:
        if t["channel_id"] not in keep:
            await db.execute("DELETE FROM announcement_targets WHERE id=? AND status!='sent'", (t["id"],))
    for pos, c in enumerate(channel_ids):
        if c not in have:
            await db.execute("INSERT OR IGNORE INTO announcement_targets (announcement_id,guild_id,channel_id,status,position) VALUES (?,?,?,'pending',?)", (aid, guild_id, c, pos))
        else:
            await db.execute("UPDATE announcement_targets SET position=? WHERE announcement_id=? AND channel_id=?", (pos, aid, c))
    first = channel_ids[0] if channel_ids else None
    await db.execute("UPDATE announcements SET channel_id=? WHERE id=? AND guild_id=?", (first, aid, guild_id))


async def ensure_targets(db, row: dict) -> list[dict]:
    """Legacy single-channel rows get their target row the first time they are sent."""
    t = await targets(db, row["id"])
    if not t and row.get("channel_id"):
        await db.execute("INSERT OR IGNORE INTO announcement_targets (announcement_id,guild_id,channel_id,status) VALUES (?,?,?,'pending')",
                         (row["id"], row["guild_id"], row["channel_id"]))
        t = await targets(db, row["id"])
    return t


async def fail_targets(db, row: dict, error: str) -> None:
    """Mark every channel that is not `sent` as failed with `error` (used when nothing could be tried: bot offline, guild gone)."""
    await ensure_targets(db, row)
    await db.execute("UPDATE announcement_targets SET status='failed', error=?, attempted_at=? WHERE announcement_id=? AND status!='sent'",
                     (error[:300], int(time.time()), row["id"]))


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
    chans = fields.get("channel_ids")
    if chans is None:
        chans = [fields["channel_id"]] if fields["channel_id"] else []
    if not await targets(db, aid) and cur.get("channel_id") and cur["channel_id"] in chans:
        await ensure_targets(db, cur)                        # a legacy row keeps its (maybe already sent) channel row
    await set_targets(db, guild_id, aid, chans)              # raises ValueError BEFORE the text changes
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
    await db.execute("DELETE FROM announcement_targets WHERE announcement_id=? AND NOT EXISTS (SELECT 1 FROM announcements WHERE id=?)", (aid, aid))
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
        await db.execute("UPDATE announcement_targets SET status='failed', attempted_at=?, "
                         "error='Sending was interrupted. It may or may not have been posted: check the channel before retrying.' WHERE announcement_id=? AND status='sending'",
                         (now, r["id"]))
    return len(rows)


# ---------------------------------------------------------------- Discord side
def mention_text(row: dict) -> str:
    return {"everyone": "@everyone", "here": "@here"}.get(row["mention"], f"<@&{row['role_id']}>" if row["mention"] == "role" and row["role_id"] else "")


def channel_problem(guild, channel_id, row: dict) -> str | None:
    """Why this announcement can't be posted in ONE channel right now (channel, bot permissions, role), or None. Duck-typed."""
    ch = guild.get_channel(channel_id) if channel_id else None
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


def target_problem(guild, row: dict) -> str | None:
    """Single-channel form (the row's first channel). Kept for old callers."""
    return channel_problem(guild, row.get("channel_id"), row)


def target_problems(guild, row: dict, channel_ids: list[int]) -> list[str]:
    """Problems for every selected channel (empty list = all fine). No channel at all is a problem."""
    if not channel_ids:
        return ["Choose a text channel of this server."]
    return [p for p in (channel_problem(guild, c, row) for c in channel_ids) if p]


def build_embed(row: dict):
    import discord
    e = discord.Embed(title=row["title"] or None, description=row["body"] or None, color=row["color"])
    if row.get("image_url"):
        e.set_image(url=row["image_url"])
    return e


def _chan_label(guild, cid) -> str:
    ch = guild.get_channel(cid) if guild else None
    return f"#{ch.name}" if ch else f"channel {cid}"


async def deliver(bot, row: dict) -> tuple[bool, str | None, int | None]:
    """Post a CLAIMED row to every channel that is not yet `sent`. Returns (all_ok, error, first_message_id). Never raises for Discord problems.
    One channel failing does not stop the others; each channel's result is stored in `announcement_targets`."""
    import discord
    db = bot.db
    tg = await ensure_targets(db, row)
    guild = bot.get_guild(row["guild_id"])
    if guild is None:
        err = "The bot is no longer in that server."
        await fail_targets(db, row, err)
        return False, err, None
    if not tg:
        return False, "Choose a text channel of this server.", None
    m = row["mention"]
    allowed = discord.AllowedMentions(everyone=m in ("everyone", "here"), roles=[discord.Object(id=row["role_id"])] if m == "role" else False, users=False)
    for t in tg:
        if t["status"] == "sent":
            continue                                           # never posted twice
        problem = channel_problem(guild, t["channel_id"], row)
        if problem:
            await _mark(db, t, "failed", error=problem)
            continue
        ch = guild.get_channel(t["channel_id"])
        await _mark(db, t, "sending")
        try:
            msg = await ch.send(content=mention_text(row) or None, embed=build_embed(row), allowed_mentions=allowed)
        except discord.Forbidden:
            await _mark(db, t, "failed", error="Discord refused: the bot can't post in that channel.")
        except discord.HTTPException as exc:
            await _mark(db, t, "failed", error=f"Discord error: {getattr(exc, 'text', None) or exc}"[:300])
        else:
            await _mark(db, t, "sent", message_id=msg.id)
    final = await targets(db, row["id"])
    bad = [t for t in final if t["status"] != "sent"]
    first_mid = next((t["message_id"] for t in final if t["status"] == "sent" and t["message_id"]), None)
    if not bad:
        return True, None, first_mid
    if len(final) == 1:
        return False, bad[0]["error"] or "Unknown error", None
    ok_n = len(final) - len(bad)
    detail = "; ".join(f"{_chan_label(guild, t['channel_id'])}: {t['error'] or 'not sent'}" for t in bad)
    return False, f"Posted in {ok_n} of {len(final)} channels. {detail}"[:300], first_mid


async def _mark(db, t: dict, status: str, *, error: str | None = None, message_id: int | None = None) -> None:
    now = int(time.time())
    await db.execute("UPDATE announcement_targets SET status=?, error=?, message_id=COALESCE(?,message_id), attempted_at=?, "
                     "sent_at=CASE WHEN ?='sent' THEN ? ELSE sent_at END WHERE id=?",
                     (status, error[:300] if error else None, message_id, now, status, now, t["id"]))

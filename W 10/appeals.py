"""Sanction appeals system.

Flow:
  1. The sanctioned user (via the DM button or /appeal) submits their appeal.
  2. It lands in the "apelaciones" log channel (or "moderacion" if there is none) and in
     /appeals list.
  3. Staff accept or deny it. Accepting UNDOES the sanction (unbans,
     removes the timeout or deletes the warning) and generates a normal case.
  4. The user receives a DM with the decision.

Rules: disabled by default, one appeal per case, only the sanctioned user
can appeal, configurable time window, at most MAX_PENDING pending
per user and nobody can resolve their own appeal.
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
import time

import discord

import config
from . import embeds, helpers, modlog

log = logging.getLogger("bot.appeals")

APPEALABLE = modlog.APPEALABLE
MIN_REASON = 10
MAX_REASON = 1000
MAX_NOTE = 500
MAX_PENDING = 3
MAX_WINDOW_DAYS = 365
STATUS_LABELS = {"pending": "Pending", "accepted": "Accepted", "denied": "Denied"}

_decide_lock = asyncio.Lock()


async def get_config(bot, guild_id: int) -> dict:
    return await bot.db.get("appeal_config", guild_id)


async def get_appeal(bot, guild_id: int, appeal_id: int) -> dict | None:
    return await bot.db.fetchone(
        "SELECT * FROM appeals WHERE id=? AND guild_id=?", (appeal_id, guild_id))


async def _log(bot, guild: discord.Guild, embed: discord.Embed) -> None:
    channels = await bot.db.get_log_channels(guild.id)
    category = "apelaciones" if "apelaciones" in channels else "moderacion"
    await helpers.send_log(bot, guild, category, embed)


# ---------------------------------------------------------------------------
#  Sending
# ---------------------------------------------------------------------------
async def submit(bot, guild: discord.Guild, user, case_number: int,
                 reason: str) -> tuple[dict | None, str | None]:
    """Registers an appeal. Returns (row, None) or (None, reason)."""
    cfg = await get_config(bot, guild.id)
    if not cfg.get("enabled"):
        return None, "This server does not have appeals enabled."
    reason = (reason or "").strip()
    if len(reason) < MIN_REASON:
        return None, f"Explica tu apelacion con al menos {MIN_REASON} caracteres."
    reason = reason[:MAX_REASON]

    case = await modlog.get_case(bot, guild.id, case_number)
    if not case or case["user_id"] != user.id:
        # Same message in both cases: don't reveal other people's cases.
        return None, "That case doesn't exist under your name."
    if case["action"] not in APPEALABLE:
        return None, "That type of sanction cannot be appealed."
    days = cfg.get("window_days") or 0
    if days and int(time.time()) - (case["created_at"] or 0) > days * 86400:
        return None, f"Han pasado mas de {days} dia(s): ya no se puede apelar ese caso."
    if await bot.db.fetchone(
            "SELECT id FROM appeals WHERE guild_id=? AND case_number=?",
            (guild.id, case_number)):
        return None, "That case already has an appeal on record."
    pending = await bot.db.fetchval(
        "SELECT COUNT(*) FROM appeals WHERE guild_id=? AND user_id=? AND status='pending'",
        (guild.id, user.id), 0)
    if pending >= MAX_PENDING:
        return None, f"Ya tienes {MAX_PENDING} apelaciones pendientes. Espera a que las revisen."

    try:
        appeal_id = await bot.db.execute(
            "INSERT INTO appeals (guild_id, case_number, user_id, reason, status, created_at) "
            "VALUES (?,?,?,?, 'pending', ?)",
            (guild.id, case_number, user.id, reason, int(time.time())))
    except sqlite3.IntegrityError:
        return None, "That case already has an appeal on record."
    appeal = await get_appeal(bot, guild.id, appeal_id)

    label, emoji, _ = modlog.describe(case["action"])
    embed = embeds.base(f"📨 Nueva apelacion #{appeal_id} · Caso #{case_number}",
                        color=config.COLOR_INFO)
    embed.add_field(name="User", value=helpers.fmt_user(user), inline=False)
    embed.add_field(name="Sanction", value=f"{emoji} {label}", inline=True)
    embed.add_field(name="Moderator", value=f"<@{case['moderator_id']}>", inline=True)
    embed.add_field(name="Original reason", value=helpers.truncate(case["reason"], 500),
                    inline=False)
    embed.add_field(name="Appeal", value=helpers.truncate(reason, 1000), inline=False)
    embed.set_footer(text=f"/apelacion aceptar id:{appeal_id}  ·  /apelacion denegar id:{appeal_id}")
    await _log(bot, guild, embed)
    return appeal, None


# ---------------------------------------------------------------------------
#  Resolution
# ---------------------------------------------------------------------------
async def decide(bot, guild: discord.Guild, reviewer, appeal_id: int, accept: bool,
                 note: str | None = None) -> tuple[dict | None, str | None]:
    """Accepts or denies. Returns (result, None) or (None, reason)."""
    note = (note or "").strip()[:MAX_NOTE] or None
    async with _decide_lock:
        appeal = await get_appeal(bot, guild.id, appeal_id)
        if not appeal:
            return None, "That appeal doesn't exist in this server."
        if appeal["status"] != "pending":
            return None, f"Esa apelacion ya esta {STATUS_LABELS[appeal['status']].lower()}."
        if appeal["user_id"] == reviewer.id:
            return None, "You can't resolve your own appeal."
        status = "accepted" if accept else "denied"
        await bot.db.execute(
            "UPDATE appeals SET status=?, reviewed_by=?, reviewed_at=?, review_note=? "
            "WHERE id=? AND status='pending'",
            (status, reviewer.id, int(time.time()), note, appeal_id))

    revert_note = None
    if accept:
        revert_note = await _revert(bot, guild, reviewer, appeal)
        await bot.db.execute("UPDATE appeals SET revert_note=? WHERE id=?",
                             (revert_note, appeal_id))

    appeal = await get_appeal(bot, guild.id, appeal_id)
    await _notify_user(bot, guild, appeal)

    embed = embeds.base(
        f"{'✅' if accept else '❌'} Apelacion #{appeal_id} {STATUS_LABELS[status].lower()} "
        f"· Caso #{appeal['case_number']}",
        color=config.COLOR_OK if accept else config.COLOR_ERROR)
    embed.add_field(name="User", value=f"<@{appeal['user_id']}>", inline=True)
    embed.add_field(name="Reviewed by", value=helpers.fmt_user(reviewer), inline=False)
    if note:
        embed.add_field(name="Note", value=helpers.truncate(note, 500), inline=False)
    if revert_note:
        embed.add_field(name="Sanction undone", value=helpers.truncate(revert_note, 500),
                        inline=False)
    await _log(bot, guild, embed)
    return {"appeal": appeal, "revert_note": revert_note}, None


async def _revert(bot, guild: discord.Guild, reviewer, appeal: dict) -> str:
    """Undoes the sanction of the appealed case. Returns a sentence with the result."""
    case = await modlog.get_case(bot, guild.id, appeal["case_number"])
    if not case:
        return "The original case no longer exists; there is nothing to undo."
    action, user_id = case["action"], case["user_id"]
    reason = f"Apelacion #{appeal['id']} aceptada (caso #{case['number']})"

    try:
        if action in ("ban", "tempban"):
            try:
                await guild.unban(discord.Object(id=user_id), reason=reason)
                text = "User unbanned."
            except discord.NotFound:
                text = "The user was no longer banned."
            await bot.db.execute(
                "DELETE FROM temp_actions WHERE guild_id=? AND user_id=? AND action='ban'",
                (guild.id, user_id))
            case_action = "unban"
        elif action == "timeout":
            member = guild.get_member(user_id)
            if member is not None and member.timed_out_until is not None:
                await member.timeout(None, reason=reason)
                text = "Timeout removed."
            else:
                text = "The timeout had already ended (or the user is not in the server)."
            case_action = "untimeout"
        elif action == "warn":
            warn = await bot.db.fetchone(
                "SELECT id FROM warns WHERE guild_id=? AND user_id=? AND moderator_id=? "
                "AND ABS(created_at-?)<=120 ORDER BY ABS(created_at-?) LIMIT 1",
                (guild.id, user_id, case["moderator_id"], case["created_at"],
                 case["created_at"]))
            if warn:
                await bot.db.execute("DELETE FROM warns WHERE id=?", (warn["id"],))
                text = f"Aviso #{warn['id']} eliminado."
            else:
                text = "I couldn't find the associated warning (it may have been deleted already)."
            case_action = "unwarn"
        else:
            return "This sanction is not automatically undone."
    except discord.Forbidden:
        return "I don't have permission to undo the sanction: do it by hand."
    except discord.HTTPException as exc:
        return f"Error de Discord al deshacerla ({exc}): hazlo a mano."

    target = guild.get_member(user_id) or bot.get_user(user_id)
    if target is None:
        try:
            target = await bot.fetch_user(user_id)
        except discord.HTTPException:
            target = None
    if target is not None:
        number = await modlog.create_case(bot, guild, case_action, target, reviewer,
                                          reason, notify=False)
        text += f" Caso #{number}."
    return text


async def _notify_user(bot, guild: discord.Guild, appeal: dict) -> None:
    accepted = appeal["status"] == "accepted"
    user = bot.get_user(appeal["user_id"])
    if user is None:
        try:
            user = await bot.fetch_user(appeal["user_id"])
        except discord.HTTPException:
            return
    embed = embeds.base(
        f"Tu apelacion en {guild.name} ha sido {STATUS_LABELS[appeal['status']].lower()}",
        color=config.COLOR_OK if accepted else config.COLOR_ERROR)
    embed.add_field(name="Case", value=f"#{appeal['case_number']}", inline=True)
    if appeal.get("review_note"):
        embed.add_field(name="Staff message",
                        value=helpers.truncate(appeal["review_note"], 500), inline=False)
    if accepted:
        embed.add_field(name="Result", value="The sanction has been removed.", inline=False)
    await helpers.try_dm(user, embed=embed)

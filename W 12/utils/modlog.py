"""Sanction log.

All of the bot's sanctions (manual, from anti-spam or from anti-nuke) go
through here, so they always generate a numbered case, a notice in the
moderation channel and a DM to the sanctioned user.
"""

from __future__ import annotations

import time

import discord

import config
from . import embeds, helpers
from .time_parser import human_duration

ACTIONS = {
    "ban":        ("Ban", config.E_HAMMER, config.COLOR_ERROR),
    "tempban":    ("Temporary ban", config.E_HAMMER, config.COLOR_ERROR),
    "softban":    ("Softban", config.E_HAMMER, config.COLOR_MOD),
    "unban":      ("Unban", config.E_OK, config.COLOR_OK),
    "kick":       ("Kick", config.E_BOOT, config.COLOR_MOD),
    "timeout":    ("Timeout", config.E_MUTE, config.COLOR_WARN),
    "untimeout":  ("Timeout ended", config.E_OK, config.COLOR_OK),
    "warn":       ("Warning", config.E_WARN, config.COLOR_WARN),
    "unwarn":     ("Warning removed", config.E_OK, config.COLOR_OK),
    "quarantine": ("Quarantine", config.E_SHIELD, config.COLOR_SECURITY),
    "unquarantine": ("Quarantine ended", config.E_OK, config.COLOR_OK),
    "strip":      ("Roles removed", config.E_SHIELD, config.COLOR_SECURITY),
    "purge":      ("Message purge", config.E_TRASH, config.COLOR_MOD),
    "voice_disconnect": ("Voice disconnect", config.E_VOICE, config.COLOR_MOD),
}

# Actions that have a status (active / expired / reverted / ended) and the action
# that undoes them. A kick, a warning or a voice disconnect have NO status.
STATEFUL = ("ban", "tempban", "timeout")
REVERTED_BY = {"unban": ("ban", "tempban"), "untimeout": ("timeout",)}
SOURCE_LABELS = {"audit": "Discord audit log",
                 "dashboard": "Web panel"}


# Sanctions the sanctioned user can appeal (see utils/appeals.py).
APPEALABLE = frozenset({"ban", "tempban", "timeout", "warn"})


def describe(action: str) -> tuple[str, str, int]:
    return ACTIONS.get(action, (action.capitalize(), config.E_INFO, config.COLOR_MOD))


async def mark_resolved(bot, guild_id: int, user_id: int, actions: tuple[str, ...],
                        status: str, by_case: int | None = None,
                        when: int | None = None) -> None:
    """Closes that user's active sanctions (status = reverted | ended | expired)."""
    marks = ",".join("?" * len(actions))
    await bot.db.execute(
        f"UPDATE cases SET status=?, resolved_at=?, resolved_by_case=? "
        f"WHERE guild_id=? AND user_id=? AND action IN ({marks}) AND status='active'",
        (status, when or int(time.time()), by_case, guild_id, user_id, *actions))


def _name(user) -> str | None:
    """Name stored as a copy: useful when the user is no longer in the server."""
    if user is None or not (hasattr(user, "display_avatar") or hasattr(user, "name")):
        return None
    return str(user)[:100]


async def create_case(bot, guild: discord.Guild, action: str,
                      target: discord.abc.User, moderator: discord.abc.User | None,
                      reason: str | None = None, duration: int | None = None,
                      notify: bool = True, *, source: str = "bot",
                      ends_at: int | None = None, audit_entry_id: int | None = None,
                      channel=None, force_dm: bool | None = None) -> int:
    """Creates the case, posts it to the moderation log and notifies the user.

    moderator=None means it could not be identified: moderator_id=0 is stored
    and 'Unknown / unavailable' is shown.
    source: 'bot' (command / automatic), 'audit' (detected in the audit log) or
    'dashboard' (web panel). ends_at: end of the timeout / temporary ban.
    """
    reason = (reason or "No reason given")[:900]
    now = int(time.time())
    if ends_at is None and duration and action in ("timeout", "tempban"):
        ends_at = now + duration
    status = "active" if action in STATEFUL else None
    mod_id = moderator.id if moderator is not None else 0
    mod_name = _name(moderator) if moderator is not None else helpers.UNKNOWN_ACTOR
    number = await bot.db.next_counter(guild.id, "case_counter")
    await bot.db.execute(
        "INSERT INTO cases (guild_id, number, action, user_id, moderator_id, reason, "
        "duration, created_at, source, status, ends_at, audit_entry_id, target_name, "
        "moderator_name, channel_id, channel_name) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (guild.id, number, action, target.id, mod_id, reason, duration, now, source,
         status, ends_at, audit_entry_id, _name(target), mod_name,
         getattr(channel, "id", None), (getattr(channel, "name", None) or None)))

    # Keeps the status of earlier sanctions consistent.
    for reverter, kinds in REVERTED_BY.items():
        if action == reverter:
            await mark_resolved(bot, guild.id, target.id, kinds, "reverted", number, now)
    if action == "unban":
        await bot.db.execute(
            "DELETE FROM temp_actions WHERE guild_id=? AND user_id=? AND action='ban'",
            (guild.id, target.id))
    if action in STATEFUL:      # a new sanction replaces the previous one of the same type
        same = ("timeout",) if action == "timeout" else ("ban", "tempban")
        await bot.db.execute(
            f"UPDATE cases SET status='ended', resolved_at=? WHERE guild_id=? AND user_id=? "
            f"AND action IN ({','.join('?' * len(same))}) AND status='active' AND number<?",
            (now, guild.id, target.id, *same, number))

    label, emoji, color = describe(action)
    embed = embeds.base(f"{emoji} {label} · Caso #{number}", color=color)
    embed.add_field(name="User", value=helpers.fmt_actor(target), inline=False)
    embed.add_field(name="Moderator", value=helpers.fmt_actor(moderator), inline=False)
    if action == "ban":
        embed.add_field(name="Duration", value="Permanent", inline=True)
    elif duration:
        embed.add_field(name="Duration", value=human_duration(duration), inline=True)
    if action in ("timeout", "tempban") and ends_at:
        embed.add_field(name="Ends", value=f"<t:{ends_at}:F> (<t:{ends_at}:R>)", inline=True)
    if channel is not None:
        mention = getattr(channel, "mention", None)
        shown = f"`{getattr(channel, 'name', None) or channel.id}`"
        embed.add_field(name="Voice channel",
                        value=f"{mention} ({shown})" if mention else shown, inline=True)
    embed.add_field(name="Reason", value=helpers.truncate(reason, 900), inline=False)
    if source in SOURCE_LABELS:
        embed.add_field(name="Source", value=SOURCE_LABELS[source], inline=False)
    embed.add_field(name="Date", value=f"<t:{now}:F>", inline=True)
    avatar = getattr(target, "display_avatar", None)
    if avatar is not None:
        embed.set_thumbnail(url=avatar.url)
    await helpers.send_log(bot, guild, "moderacion", embed)

    if notify and moderator is not None:
        cfg = await bot.db.get("guild_config", guild.id)
        # force_dm (Moderation V2 dashboard toggle): True/False overrides the server setting; None = use it.
        if (cfg.get("dm_on_punish") if force_dm is None else force_dm):
            view = None
            if action in APPEALABLE:
                appeal_cfg = await bot.db.get("appeal_config", guild.id)
                if appeal_cfg.get("enabled"):
                    # The button is handled by cogs/appeals.py (persistent DynamicItem).
                    view = discord.ui.View(timeout=None)
                    view.add_item(discord.ui.Button(
                        label="Appeal this case", emoji="📨",
                        style=discord.ButtonStyle.secondary,
                        custom_id=f"appeal:{guild.id}:{number}"))
            await _notify(guild, target, label, reason, duration, color, view)
    return number


async def _notify(guild: discord.Guild, target: discord.abc.User, label: str,
                  reason: str, duration: int | None, color: int,
                  view: discord.ui.View | None = None) -> None:
    embed = embeds.base(f"{label} en {guild.name}", color=color)
    embed.add_field(name="Reason", value=helpers.truncate(reason, 900), inline=False)
    if duration:
        embed.add_field(name="Duration", value=human_duration(duration), inline=True)
    embed.set_footer(text=guild.name, icon_url=guild.icon.url if guild.icon else None)
    kwargs = {"embed": embed}
    if view is not None:
        embed.add_field(name="Think this is a mistake?",
                        value="Press the button to send an appeal to the staff.",
                        inline=False)
        kwargs["view"] = view
    await helpers.try_dm(target, **kwargs)


async def get_case(bot, guild_id: int, number: int) -> dict | None:
    return await bot.db.fetchone(
        "SELECT * FROM cases WHERE guild_id=? AND number=?", (guild_id, number)
    )


async def user_history(bot, guild_id: int, user_id: int, limit: int = 100) -> list[dict]:
    return await bot.db.fetchall(
        "SELECT * FROM cases WHERE guild_id=? AND user_id=? ORDER BY number DESC LIMIT ?",
        (guild_id, user_id, limit),
    )

"""Functions shared by all the cogs."""

from __future__ import annotations

import asyncio
import datetime as _dt
import re
from typing import Iterable

import discord

import config

INVITE_RE = re.compile(r"(discord\.(gg|io|me|li)|discordapp\.com/invite|discord\.com/invite)/[a-zA-Z0-9\-]+", re.I)
URL_RE = re.compile(r"https?://[^\s]+", re.I)
CUSTOM_EMOJI_RE = re.compile(r"<a?:\w+:\d+>")
UNICODE_EMOJI_RE = re.compile(
    "[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF]"
)
# Combining diacritical marks -> "zalgo" text
ZALGO_RE = re.compile("[̀-ͯ҉]")
# Zero-width spaces and direction marks, used to sneak words past the filter
INVISIBLE_RE = re.compile("[​-‏‪-‮⁠-⁯﻿]")


# --- Formatting ------------------------------------------------------------
UNKNOWN_ACTOR = "Unknown / unavailable"


def fmt_user(user: discord.abc.User | None) -> str:
    if user is None:
        return "unknown"
    return f"{user.mention} (`{user}` · `{user.id}`)"


def fmt_actor(user) -> str:
    """Like fmt_user, but 'Unknown / unavailable' if it could not be identified
    (or it is a nameless discord.Object): an author is never invented."""
    if user is None or not getattr(user, "id", 0):
        return UNKNOWN_ACTOR
    if not hasattr(user, "mention"):
        return f"<@{user.id}> (`{user.id}`)"
    return fmt_user(user)


def truncate(text: str | None, limit: int = 1000) -> str:
    if not text:
        return "*empty*"
    text = str(text)
    return text if len(text) <= limit else text[: limit - 3] + "..."


def code_block(text: str, lang: str = "") -> str:
    return f"```{lang}\n{truncate(text, 1900)}\n```"


def ts(dt: _dt.datetime | None, style: str = "R") -> str:
    """Discord dynamic timestamp (<t:123:R>)."""
    if dt is None:
        return "unknown"
    return f"<t:{int(dt.timestamp())}:{style}>"


def progress_bar(done: int, total: int, size: int = 18) -> str:
    if total <= 0:
        return "▱" * size
    filled = int(size * done / total)
    return "▰" * filled + "▱" * (size - filled)


def chunk(items: list, size: int) -> Iterable[list]:
    for i in range(0, len(items), size):
        yield items[i: i + size]


# --- Logs ------------------------------------------------------------------
def log_channel_candidates(channels: dict, category: str) -> list[int]:
    """Channel IDs to try, in order, for a category or subcategory.

    Value 0 on a subcategory = muted (it is not sent anywhere).
    """
    own = channels.get(category)
    sub = config.LOG_SUBCATEGORIES.get(category)
    if sub is None:
        return [own] if own else []
    if own == 0:
        return []
    parent = channels.get(sub[0])
    return [c for c in (own, parent) if c]


async def send_log(bot, guild: discord.Guild, category: str,
                   embed: discord.Embed, file: discord.File | None = None,
                   content: str | None = None,
                   allowed_mentions: discord.AllowedMentions | None = None
                   ) -> discord.Message | None:
    """Sends an embed to that category's log channel, if configured.

    The bot disables mentions globally, so alerts that do
    need to ping must pass their own allowed_mentions."""
    if guild is None:
        return None
    channels = await bot.db.get_log_channels(guild.id)
    # A subcategory uses its own channel and, if it does not exist or cannot be used,
    # its parent category's (see config.LOG_SUBCATEGORIES).
    for channel_id in log_channel_candidates(channels, category):
        channel = guild.get_channel(channel_id)
        if channel is None or not isinstance(channel, discord.TextChannel):
            continue
        perms = channel.permissions_for(guild.me)
        if not (perms.send_messages and perms.embed_links):
            continue
        try:
            return await channel.send(content=content, embed=embed, file=file,
                                      allowed_mentions=allowed_mentions or
                                      discord.AllowedMentions.none())
        except (discord.Forbidden, discord.HTTPException):
            continue
    return None


async def is_ignored(bot, guild_id: int, channel: discord.abc.GuildChannel | None,
                     member: discord.Member | None) -> bool:
    """True if the channel, the user or any of their roles is in that
    server's ignore list."""
    data = await bot.db.get_ignored(guild_id)
    if channel is not None:
        if channel.id in data["channel"]:
            return True
        parent = getattr(channel, "category_id", None)
        if parent and parent in data["channel"]:
            return True
    if member is not None:
        if member.id in data["user"]:
            return True
        if data["role"] and any(r.id in data["role"] for r in getattr(member, "roles", [])):
            return True
    return False


# --- Audit log -------------------------------------------------------------
async def find_audit(guild: discord.Guild, action: discord.AuditLogAction,
                     target_id: int | None = None, within: int = 20,
                     delay: float = 1.2) -> discord.AuditLogEntry | None:
    """Looks in the audit log for who did something.

    Discord's audit log arrives late, so we wait a moment
    before querying it.  If the bot lacks the permission, we return None and
    the caller simply records 'unknown'.
    """
    if not guild.me.guild_permissions.view_audit_log:
        return None
    if delay:
        await asyncio.sleep(delay)
    now = discord.utils.utcnow()
    try:
        async for entry in guild.audit_logs(limit=10, action=action):
            if (now - entry.created_at).total_seconds() > within:
                continue
            if target_id is not None:
                tid = getattr(entry.target, "id", entry.target)
                if tid != target_id:
                    continue
            return entry
    except (discord.Forbidden, discord.HTTPException):
        return None
    return None


# --- Hierarchy and permissions ---------------------------------------------
def hierarchy_problem(guild: discord.Guild, actor: discord.Member,
                      target: discord.Member) -> str | None:
    """Key of the reason why `actor` cannot act on `target`, or None.

    'self' | 'owner' | 'bot' | 'actor_rank' | 'bot_rank'. Also checks that
    the bot itself is able to do it. A single place for commands and the web panel."""
    if target.id == actor.id:
        return "self"
    if target.id == guild.owner_id:
        return "owner"
    if target.id == guild.me.id:
        return "bot"
    if actor.id != guild.owner_id and target.top_role >= actor.top_role:
        return "actor_rank"
    if target.top_role >= guild.me.top_role:
        return "bot_rank"
    return None


_HIERARCHY_ES = {
    "self": "You can't sanction yourself.",
    "owner": "The server owner can't be sanctioned.",
    "bot": "I won't sanction myself.",
    "actor_rank": "That user has a role equal to or higher than yours.",
    "bot_rank": ("My role is below theirs. Move the bot's role up in "
                 "Server Settings > Roles."),
}


def can_act_on(guild: discord.Guild, actor: discord.Member,
               target: discord.Member) -> str | None:
    """Returns None if `actor` can sanction `target`, or the reason for
    the rejection.  Also checks that the bot itself is able to do it."""
    key = hierarchy_problem(guild, actor, target)
    return _HIERARCHY_ES[key] if key else None


async def is_staff(bot, member: discord.Member) -> bool:
    """Staff = permission to moderate messages, or the configured staff/admin role."""
    if member.guild_permissions.administrator or member.id == member.guild.owner_id:
        return True
    cfg = await bot.db.get("guild_config", member.guild.id)
    role_ids = {cfg.get("staff_role"), cfg.get("admin_role")} - {None}
    if role_ids and any(r.id in role_ids for r in member.roles):
        return True
    return member.guild_permissions.manage_messages or member.guild_permissions.moderate_members


async def is_admin(bot, member: discord.Member) -> bool:
    if member.guild_permissions.administrator or member.id == member.guild.owner_id:
        return True
    cfg = await bot.db.get("guild_config", member.guild.id)
    admin_role = cfg.get("admin_role")
    return bool(admin_role) and any(r.id == admin_role for r in member.roles)


# --- Safe sending ----------------------------------------------------------
async def try_dm(user: discord.abc.User, **kwargs) -> bool:
    """Tries to send a DM.  Returns False if the user has them closed."""
    try:
        await user.send(**kwargs)
        return True
    except (discord.Forbidden, discord.HTTPException, AttributeError):
        return False


async def safe_respond(interaction: discord.Interaction, **kwargs) -> None:
    """Replies to an interaction whether or not it had already been deferred."""
    try:
        if interaction.response.is_done():
            await interaction.followup.send(**kwargs)
        else:
            await interaction.response.send_message(**kwargs)
    except discord.HTTPException:
        pass


# --- Text analysis (used by anti-spam) -------------------------------------
def count_emojis(text: str) -> int:
    return len(CUSTOM_EMOJI_RE.findall(text)) + len(UNICODE_EMOJI_RE.findall(text))


def caps_ratio(text: str) -> float:
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return 0.0
    return sum(1 for c in letters if c.isupper()) / len(letters)


def normalize(text: str) -> str:
    """Strips separators and replaces numbers with letters to detect
    evasions like  'p-a-l-4-b-r-a'  in the word filter."""
    text = INVISIBLE_RE.sub("", text.lower())
    text = re.sub(r"[\s\.\-_\*|~`'\"]+", "", text)
    table = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s",
                           "7": "t", "8": "b", "@": "a", "$": "s", "!": "i"})
    return text.translate(table)


def similarity(a: str, b: str) -> float:
    """Quick similarity between two strings (0..1) with no external dependencies."""
    a, b = a.lower(), b.lower()
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    shorter, longer = (a, b) if len(a) <= len(b) else (b, a)
    matches = sum(1 for i, ch in enumerate(shorter) if i < len(longer) and longer[i] == ch)
    return matches / len(longer)


def has_dangerous_permissions(perms: discord.Permissions) -> list[str]:
    return [p for p in config.DANGEROUS_PERMISSIONS if getattr(perms, p, False)]

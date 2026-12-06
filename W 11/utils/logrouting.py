"""Log routing by subcategory (Stage 4B / Feature 02).

Each subcategory (config.LOG_SUBCATEGORIES) can have its own channel. Without its
own channel it inherits its parent category's; with value 0 it is muted.
The data lives in the already existing log_channels table (no migration).
"""

from __future__ import annotations

import discord

import config

MUTED = 0


def describe(channels: dict, key: str) -> str:
    """Text with the effective destination of a category or subcategory."""
    own = channels.get(key)
    sub = config.LOG_SUBCATEGORIES.get(key)
    if sub is None:
        return f"<#{own}>" if own else "not configured"
    if own == MUTED and key in channels:
        return "🔇 muted"
    if own:
        return f"<#{own}>"
    parent = channels.get(sub[0])
    return f"↳ <#{parent}> (inherits from **{sub[0]}**)" if parent else "not configured"


def check_channel(channel: discord.TextChannel, me: discord.Member) -> str | None:
    """None if the bot can write embeds there; otherwise, the reason."""
    perms = channel.permissions_for(me)
    missing = [n for n, ok in (("View channel", perms.view_channel),
                               ("Send messages", perms.send_messages),
                               ("Embed links", perms.embed_links)) if not ok]
    return f"Me faltan permisos en {channel.mention}: {', '.join(missing)}." if missing else None


async def assign(bot, guild_id: int, key: str, channel_id: int | None) -> bool:
    """channel_id: id = own channel, None = inherit (deletes), MUTED = mute."""
    if key not in config.LOG_SUBCATEGORIES:
        return False
    await bot.db.set_log_channel(guild_id, key, channel_id)
    return True


def lines(channels: dict) -> list[str]:
    out = []
    for parent, desc in config.LOG_CATEGORIES.items():
        out.append(f"**{parent}** — {describe(channels, parent)}")
        for key, (p, sdesc) in config.LOG_SUBCATEGORIES.items():
            if p == parent:
                out.append(f"  `{key}` — {describe(channels, key)}\n  *{sdesc}*")
    return out

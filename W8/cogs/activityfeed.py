"""Records the server-structure events the Activity Feed needs (channels, roles, invites). Observation only:
independent listeners that never change what other cogs do. Member / voice / message events are already stored by
cogs/membertrack.py, cases by the moderation cogs and tickets by cogs/tickets.py; the feed reads those directly."""
from __future__ import annotations

import logging

import discord
from discord.ext import commands, tasks

from utils import activityfeed as feed

log = logging.getLogger("bot.activityfeed")


class ActivityFeed(commands.Cog, name="Actividad"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.prune_loop.start()

    async def cog_unload(self) -> None:
        self.prune_loop.cancel()

    async def _rec(self, guild_id: int, kind: str, **kw) -> None:
        try:
            await feed.record(self.bot.db, guild_id, kind, **kw)
        except Exception:
            log.exception("No se pudo guardar el evento %s", kind)

    @commands.Cog.listener()
    async def on_guild_channel_create(self, channel) -> None:
        await self._rec(channel.guild.id, "channel_create", subject_id=channel.id, subject_name=channel.name,
                        data={"type": str(getattr(channel, "type", "")), "category": getattr(getattr(channel, "category", None), "name", None)})

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel) -> None:
        await self._rec(channel.guild.id, "channel_delete", subject_id=channel.id, subject_name=channel.name,
                        data={"type": str(getattr(channel, "type", ""))})

    @commands.Cog.listener()
    async def on_guild_channel_update(self, before, after) -> None:
        changes = feed.channel_changes(before, after)
        if changes:
            await self._rec(after.guild.id, "channel_update", subject_id=after.id, subject_name=after.name, data={"changes": changes})

    @commands.Cog.listener()
    async def on_guild_role_create(self, role) -> None:
        await self._rec(role.guild.id, "role_create", subject_id=role.id, subject_name=role.name)

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role) -> None:
        await self._rec(role.guild.id, "role_delete", subject_id=role.id, subject_name=role.name)

    @commands.Cog.listener()
    async def on_guild_role_update(self, before, after) -> None:
        changes = feed.role_changes(before, after)
        if changes:
            await self._rec(after.guild.id, "role_update", subject_id=after.id, subject_name=after.name, data={"changes": changes})

    @commands.Cog.listener()
    async def on_invite_create(self, invite) -> None:
        if invite.guild is None:
            return
        inviter = getattr(invite, "inviter", None)
        await self._rec(invite.guild.id, "invite_create", subject_name=invite.code, actor_id=inviter.id if inviter else None,
                        data={"channel": getattr(invite.channel, "name", None), "max_uses": invite.max_uses})

    @commands.Cog.listener()
    async def on_invite_delete(self, invite) -> None:
        if invite.guild is None:
            return
        await self._rec(invite.guild.id, "invite_delete", subject_name=invite.code)

    @tasks.loop(hours=24)
    async def prune_loop(self) -> None:
        try:
            n = await feed.prune(self.bot.db)
            if n:
                log.info("activity_events: %s old rows removed", n)
        except Exception:
            log.exception("activity_events prune failed")

    @prune_loop.before_loop
    async def _ready(self) -> None:
        await self.bot.wait_until_ready()


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ActivityFeed(bot))

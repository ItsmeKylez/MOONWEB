"""Persists member events for the Moderation V2 member timeline (Phase 2a).

Observation only: independent listeners (they do not change what cogs/logs.py does) that write small
rows to `member_events`. No message TEXT is stored here. Joins + invite attribution are written from
cogs/logs.py because the invite counters live there. Kicks/bans/timeouts/warnings are already in `cases`.
Respects the same ignore list as the log channels for message and voice events.
"""
from __future__ import annotations

import logging

import discord
from discord.ext import commands, tasks

from utils import helpers, membertrack

log = logging.getLogger("bot.membertrack")


class MemberTrack(commands.Cog, name="Seguimiento"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.prune_loop.start()

    async def cog_unload(self) -> None:
        self.prune_loop.cancel()

    async def _rec(self, guild_id: int, user_id: int, kind: str, **kw) -> None:
        try:
            await membertrack.record_event(self.bot.db, guild_id, user_id, kind, **kw)
        except Exception:
            log.exception("No se pudo guardar el evento %s de %s", kind, user_id)

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member) -> None:
        roles = [r.id for r in member.roles if not r.is_default()]
        await self._rec(member.guild.id, member.id, "leave",
                        data={"roles": roles[:25], "bot": bool(member.bot)} if roles or member.bot else None)

    @commands.Cog.listener()
    async def on_member_update(self, before: discord.Member, after: discord.Member) -> None:
        g = after.guild.id
        if before.nick != after.nick:
            await self._rec(g, after.id, "nickname", data={"old": before.nick, "new": after.nick})
        if before.roles != after.roles:
            b, a = {r.id for r in before.roles}, {r.id for r in after.roles}
            names = {r.id: r.name for r in list(before.roles) + list(after.roles)}
            for rid in sorted(a - b):
                await self._rec(g, after.id, "role_add", data={"role_id": rid, "role": names.get(rid)})
            for rid in sorted(b - a):
                await self._rec(g, after.id, "role_remove", data={"role_id": rid, "role": names.get(rid)})
            cfg = await self.bot.db.get("guild_config", g)
            vr = cfg.get("verified_role")
            if vr and vr in (a - b):
                await self._rec(g, after.id, "verified", data={"role_id": vr})

    @commands.Cog.listener()
    async def on_voice_state_update(self, member: discord.Member, before: discord.VoiceState,
                                    after: discord.VoiceState) -> None:
        if before.channel == after.channel:
            return
        if await helpers.is_ignored(self.bot, member.guild.id, after.channel or before.channel, member):
            return
        g = member.guild.id
        if before.channel is None:
            await self._rec(g, member.id, "voice_join", channel_id=after.channel.id)
        elif after.channel is None:
            await self._rec(g, member.id, "voice_leave", channel_id=before.channel.id)
        else:
            await self._rec(g, member.id, "voice_move", channel_id=after.channel.id,
                            data={"from": before.channel.id})

    @commands.Cog.listener()
    async def on_message_delete(self, message: discord.Message) -> None:
        if message.guild is None or message.author.bot:
            return
        if await helpers.is_ignored(self.bot, message.guild.id, message.channel, message.author):
            return
        await self._rec(message.guild.id, message.author.id, "message_delete", channel_id=message.channel.id,
                        data={"message_id": message.id, "attachments": len(message.attachments)})

    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message) -> None:
        if after.guild is None or after.author.bot or before.content == after.content:
            return
        if await helpers.is_ignored(self.bot, after.guild.id, after.channel, after.author):
            return
        await self._rec(after.guild.id, after.author.id, "message_edit", channel_id=after.channel.id,
                        data={"message_id": after.id})

    @tasks.loop(hours=24)
    async def prune_loop(self) -> None:
        try:
            n = await membertrack.prune(self.bot.db)
            if n:
                log.info("member_events: %s old voice/message rows removed", n)
        except Exception:
            log.exception("member_events prune failed")

    @prune_loop.before_loop
    async def _ready(self) -> None:
        await self.bot.wait_until_ready()


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(MemberTrack(bot))

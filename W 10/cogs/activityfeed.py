"""Records the server-structure events the Activity Feed needs (channels, roles, invites). Observation only:
independent listeners that never change what other cogs do. Member / voice / message events are already stored by
cogs/membertrack.py, cases by the moderation cogs and tickets by cogs/tickets.py; the feed reads those directly."""
from __future__ import annotations

import asyncio
import logging
import time

import discord
from discord.ext import commands, tasks

from utils import activityactor as actor
from utils import activityfeed as feed

log = logging.getLogger("bot.activityfeed")


class ActivityFeed(commands.Cog, name="Actividad"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.prune_loop.start()

    @property
    def _tasks(self) -> set:                     # lazy: also works when a test builds the cog without __init__
        return self.__dict__.setdefault("_tasks_", set())

    @property
    def _gate(self) -> asyncio.Semaphore:       # at most 3 audit-log lookups at once
        return self.__dict__.setdefault("_gate_", asyncio.Semaphore(3))

    async def cog_unload(self) -> None:
        self.prune_loop.cancel()
        for t in list(self._tasks):
            t.cancel()

    async def _rec(self, guild_id: int, kind: str, **kw) -> int | None:
        try:
            return await feed.record(self.bot.db, guild_id, kind, **kw)
        except Exception:
            log.exception("No se pudo guardar el evento %s", kind)
            return None

    # --- who did it (Stage 4): background, best effort, never raises into the bot -------------------------------
    MAX_PENDING = 40

    def _later(self, coro) -> None:
        """Runs an attribution in the background. Over the cap the actor simply stays unknown."""
        if len(self._tasks) >= self.MAX_PENDING:
            coro.close()
            return
        t = asyncio.ensure_future(coro)
        self._tasks.add(t)
        t.add_done_callback(self._tasks.discard)

    async def _attribute(self, guild, action: str, match, apply) -> None:
        try:
            async with self._gate:
                who, _status = await actor.find_actor(guild, action, match)
            if who is not None:
                await apply(who)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("actor lookup failed (%s)", action)

    def _attr_row(self, guild, action: str, target_id: int, row_id: int | None) -> None:
        if row_id is None:
            return
        self._later(self._attribute(guild, action, actor.match_target(target_id, actor.now_utc()),
                                    lambda who: actor.set_activity_actor(self.bot.db, row_id, who)))

    @commands.Cog.listener()
    async def on_guild_channel_create(self, channel) -> None:
        rid = await self._rec(channel.guild.id, "channel_create", subject_id=channel.id, subject_name=channel.name,
                              data={"type": str(getattr(channel, "type", "")), "category": getattr(getattr(channel, "category", None), "name", None)})
        self._attr_row(channel.guild, "channel_create", channel.id, rid)

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel) -> None:
        rid = await self._rec(channel.guild.id, "channel_delete", subject_id=channel.id, subject_name=channel.name,
                              data={"type": str(getattr(channel, "type", ""))})
        self._attr_row(channel.guild, "channel_delete", channel.id, rid)

    @commands.Cog.listener()
    async def on_guild_channel_update(self, before, after) -> None:
        changes = feed.channel_changes(before, after)
        if changes:
            rid = await self._rec(after.guild.id, "channel_update", subject_id=after.id, subject_name=after.name, data={"changes": changes})
            self._attr_row(after.guild, "channel_update", after.id, rid)

    @commands.Cog.listener()
    async def on_guild_role_create(self, role) -> None:
        rid = await self._rec(role.guild.id, "role_create", subject_id=role.id, subject_name=role.name)
        self._attr_row(role.guild, "role_create", role.id, rid)

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role) -> None:
        rid = await self._rec(role.guild.id, "role_delete", subject_id=role.id, subject_name=role.name)
        self._attr_row(role.guild, "role_delete", role.id, rid)

    @commands.Cog.listener()
    async def on_guild_role_update(self, before, after) -> None:
        changes = feed.role_changes(before, after)
        if changes:
            rid = await self._rec(after.guild.id, "role_update", subject_id=after.id, subject_name=after.name, data={"changes": changes})
            self._attr_row(after.guild, "role_update", after.id, rid)

    @commands.Cog.listener()
    async def on_member_update(self, before, after) -> None:
        """Who changed a member's roles / nickname. The rows themselves are written by cogs/membertrack.py; this listener
        only fills their empty `actor_id` afterwards (independent listener, membertrack is untouched)."""
        try:
            guild, uid, when, since = after.guild, after.id, actor.now_utc(), int(time.time()) - 5
            if before.nick != after.nick:
                self._later(self._attribute(
                    guild, "member_update", actor.match_nick(uid, after.nick, when),
                    lambda who, n=after.nick: actor.set_member_event_actor(self.bot.db, guild.id, uid, "nickname", since, who, new_nick=n)))
            if before.roles != after.roles:
                b, a = {r.id for r in before.roles}, {r.id for r in after.roles}
                for rid, added in [(r, True) for r in sorted(a - b)] + [(r, False) for r in sorted(b - a)]:
                    self._later(self._attribute(
                        guild, "member_role_update", actor.match_member_role(uid, rid, added, when),
                        lambda who, rid=rid, added=added: actor.set_member_event_actor(
                            self.bot.db, guild.id, uid, "role_add" if added else "role_remove", since, who, role_id=rid)))
        except Exception:
            log.exception("could not schedule member actor lookup")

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

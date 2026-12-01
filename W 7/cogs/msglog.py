"""Records messages for the Moderation V2 Message Manager (Phase 4). OFF unless a server's admin enables it.

Independent listeners (they change nothing in cogs/logs.py / cogs/membertrack.py). Bots and webhooks are skipped;
the existing ignore list (channels / roles / users) is respected. Edits and deletions only update rows that were
already recorded: history is never invented. Failures are logged and can never break other listeners.
"""
from __future__ import annotations

import logging

import discord
from discord.ext import commands, tasks

from utils import helpers, msglog

log = logging.getLogger("bot.msglog")


class MsgLog(commands.Cog, name="Mensajes"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.prune_loop.start()

    async def cog_unload(self) -> None:
        self.prune_loop.cancel()

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.guild is None or message.author.bot or getattr(message, "webhook_id", None):
            return
        try:
            if not await msglog.is_enabled(self.bot.db, message.guild.id):
                return
            if await helpers.is_ignored(self.bot, message.guild.id, message.channel, message.author):
                return
            await msglog.record_message(
                self.bot.db, message.guild.id, message.channel.id, message.id, message.author.id,
                getattr(message.author, "display_name", None) or message.author.name, message.content,
                msglog.clean_attachments(message.attachments), int(message.created_at.timestamp()))
        except Exception:
            log.exception("could not record message %s", getattr(message, "id", "?"))

    @commands.Cog.listener()
    async def on_raw_message_edit(self, payload: discord.RawMessageUpdateEvent) -> None:
        if payload.guild_id is None:
            return
        data = payload.data or {}
        if "content" not in data:                 # embed-only update (link preview): the text didn't change
            return
        try:
            if await msglog.is_enabled(self.bot.db, payload.guild_id):
                await msglog.record_edit(self.bot.db, payload.guild_id, payload.message_id, data.get("content"))
        except Exception:
            log.exception("could not record edit of %s", payload.message_id)

    @commands.Cog.listener()
    async def on_raw_message_delete(self, payload: discord.RawMessageDeleteEvent) -> None:
        if payload.guild_id is None:
            return
        try:
            await msglog.mark_deleted(self.bot.db, payload.guild_id, [payload.message_id])
        except Exception:
            log.exception("could not mark %s deleted", payload.message_id)

    @commands.Cog.listener()
    async def on_raw_bulk_message_delete(self, payload: discord.RawBulkMessageDeleteEvent) -> None:
        if payload.guild_id is None:
            return
        try:
            await msglog.mark_deleted(self.bot.db, payload.guild_id, list(payload.message_ids))
        except Exception:
            log.exception("could not mark bulk deletion")

    @tasks.loop(hours=6)
    async def prune_loop(self) -> None:
        try:
            n = await msglog.prune(self.bot.db)
            if n:
                log.info("messages_log: %s expired messages removed", n)
        except Exception:
            log.exception("messages_log prune failed")

    @prune_loop.before_loop
    async def _ready(self) -> None:
        await self.bot.wait_until_ready()


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(MsgLog(bot))

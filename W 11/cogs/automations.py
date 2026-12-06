"""Automations (Feature 6, stage 6B): connects the automation engine to member events.
Rules are created/enabled only from the dashboard API by admins; with no enabled rule this cog does nothing but a cheap COUNT per event."""
from __future__ import annotations

import logging

from discord.ext import commands, tasks

from utils import automation, automation_exec, membertrack

log = logging.getLogger("bot.automation")


class Automations(commands.Cog, name="Automatizaciones"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._hook = automation_exec.make_hook(bot)
        membertrack.EVENT_HOOKS.append(self._hook)
        self.prune_loop.start()

    async def cog_unload(self) -> None:
        if self._hook in membertrack.EVENT_HOOKS:
            membertrack.EVENT_HOOKS.remove(self._hook)
        self.prune_loop.cancel()
        automation.reset_guard()

    @tasks.loop(hours=6)
    async def prune_loop(self) -> None:
        try:
            await automation.prune_runs(self.bot.db)
        except Exception:
            log.exception("automation run prune failed")

    @prune_loop.before_loop
    async def _wait(self) -> None:
        await self.bot.wait_until_ready()


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Automations(bot))

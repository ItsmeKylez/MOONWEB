"""Zyn Music commands (Stage 2). Logic lives in utils/musicmanager.py; this file only talks to Discord.

Needs: MUSIC_SECRET_KEY, LAVALINK_URI (+ LAVALINK_PASSWORD) and `wavelink` installed. Without them the commands answer
"not configured" and the rest of the bot is unaffected. NOT tested against live Discord / Lavalink.
"""
from __future__ import annotations

import asyncio
import logging
import os

import discord
from discord import app_commands
from discord.ext import commands

from utils import embeds, helpers
from utils.checks import admin_only
from utils.musicbackend import lavalink_nodes
from utils.musicmanager import MusicManager
from utils.musicmonitor import HealthMonitor
from utils.musicpool import MODES
from utils.musicrunner import MusicRunner

log = logging.getLogger("bot.music")


def _fmt_ms(ms: int) -> str:
    s = max(0, int(ms // 1000))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


class Music(commands.Cog, name="Musica"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.runner = self.manager = self.monitor = None
        self._boot: asyncio.Task | None = None

    async def cog_load(self) -> None:
        nodes = lavalink_nodes()
        if not nodes:
            log.info("Music disabled: LAVALINK_URI / LAVALINK_NODES is not set")
            return
        self.runner = MusicRunner(self.bot.music_pool, nodes)
        self.manager = MusicManager(self.bot.music_pool, self.runner)
        self.runner.manager = self.manager
        self.monitor = HealthMonitor(self.bot.music_pool, self.manager)
        self.bot.music_manager, self.bot.music_runner, self.bot.music_monitor = self.manager, self.runner, self.monitor
        self._boot = asyncio.create_task(self._start())

    async def _start(self) -> None:
        await self.bot.wait_until_ready()
        await self.manager.recover()
        if self.runner.available:
            self.monitor.start()
            await self.runner.start_all()
        else:
            log.warning("Music: wavelink is not installed; music bots stay offline")

    async def cog_unload(self) -> None:
        if self._boot:
            self._boot.cancel()
        if self.monitor:
            self.monitor.stop()
        if self.runner:
            await self.runner.shutdown()

    # -- helpers -------------------------------------------------------------
    async def _ready(self, interaction: discord.Interaction) -> bool:
        if self.manager is None or not self.runner.available:
            await interaction.response.send_message(
                embed=embeds.error("Music is not configured on this bot yet (admins: see .env.example)."), ephemeral=True)
            return False
        return True

    async def _session_for(self, interaction: discord.Interaction):
        """The session of the voice channel the member is in (never another server's)."""
        ch = interaction.user.voice.channel if interaction.user.voice else None
        if ch is None:
            await interaction.response.send_message(embed=embeds.error("Join a voice channel first."), ephemeral=True)
            return None
        s = self.manager.find(interaction.guild.id, ch.id)
        if s is None:
            await interaction.response.send_message(
                embed=embeds.error("There is no music playing in your voice channel."), ephemeral=True)
        return s

    async def _may_control(self, interaction: discord.Interaction) -> bool:
        cfg = await self.bot.music_pool.get_settings(interaction.guild.id)
        role = cfg["dj_role_id"]
        if not role or any(r.id == role for r in interaction.user.roles) or await helpers.is_admin(self.bot, interaction.user):
            return True
        await interaction.response.send_message(embed=embeds.error("You need the DJ role to control music."), ephemeral=True)
        return False

    music = app_commands.Group(name="music", description="Music player.", guild_only=True)

    @music.command(name="play", description="Play a song or link (a free music bot joins your voice channel).")
    @app_commands.describe(query="Song name or link", bot="Admins only: pick a specific music bot by name")
    async def play(self, interaction: discord.Interaction, query: str, bot: str | None = None) -> None:
        if not await self._ready(interaction) or not await self._may_control(interaction):
            return
        ch = interaction.user.voice.channel if interaction.user.voice else None
        if ch is None:
            return await interaction.response.send_message(embed=embeds.error("Join a voice channel first."), ephemeral=True)
        bot_id = None
        if bot:
            if not await helpers.is_admin(self.bot, interaction.user):
                return await interaction.response.send_message(
                    embed=embeds.error("Only administrators can choose the music bot."), ephemeral=True)
            match = next((b for b in await self.bot.music_pool.list_bots() if b["name"].lower() == bot.lower()), None)
            if not match:
                return await interaction.response.send_message(embed=embeds.error("No music bot with that name."), ephemeral=True)
            bot_id = match["id"]
        await interaction.response.defer()
        res, err = await self.manager.play(interaction.guild.id, ch.id, interaction.user.id, query, bot_id)
        if err:
            return await interaction.followup.send(embed=embeds.error(err))
        first = res["first"]
        name = next((b["name"] for b in await self.bot.music_pool.list_bots() if b["id"] == res["bot_id"]), "music bot")
        desc = (f"Now playing **{first['title']}**" if res["started"] else f"Queued **{res['added']}** track(s)") + f" on **{name}**"
        if res["dropped"]:
            desc += f"\n{res['dropped']} track(s) did not fit in the queue."
        await interaction.followup.send(embed=embeds.ok(desc))

    async def _control(self, interaction, action) -> None:
        if not await self._ready(interaction) or not await self._may_control(interaction):
            return
        s = await self._session_for(interaction)
        if s is None:
            return
        ok, err = await action(s)
        await interaction.response.send_message(embed=embeds.ok("Done.") if ok else embeds.error(err), ephemeral=not ok)

    @music.command(name="skip", description="Skip the current track.")
    async def skip(self, interaction: discord.Interaction) -> None:
        await self._control(interaction, lambda s: self.manager.skip(s.id, interaction.guild.id))

    @music.command(name="stop", description="Stop and clear the queue (leaves unless the server is set to 24/7).")
    async def stop(self, interaction: discord.Interaction) -> None:
        await self._control(interaction, lambda s: self.manager.stop(s.id, interaction.guild.id))

    @music.command(name="pause", description="Pause playback.")
    async def pause(self, interaction: discord.Interaction) -> None:
        await self._control(interaction, lambda s: self.manager.pause(s.id, interaction.guild.id, True))

    @music.command(name="resume", description="Resume playback.")
    async def resume(self, interaction: discord.Interaction) -> None:
        await self._control(interaction, lambda s: self.manager.pause(s.id, interaction.guild.id, False))

    @music.command(name="volume", description="Set the volume (0-100).")
    async def volume(self, interaction: discord.Interaction, level: app_commands.Range[int, 0, 100]) -> None:
        await self._control(interaction, lambda s: self.manager.set_volume(s.id, interaction.guild.id, level))

    @music.command(name="loop", description="Repeat mode.")
    @app_commands.choices(mode=[app_commands.Choice(name=m, value=m) for m in ("off", "track", "queue")])
    async def loop(self, interaction: discord.Interaction, mode: app_commands.Choice[str]) -> None:
        async def act(s):
            return (s.queue.set_loop(mode.value), None if s.queue.loop == mode.value else "Invalid mode.")
        await self._control(interaction, act)

    @music.command(name="queue", description="Show the queue of your voice channel.")
    async def queue(self, interaction: discord.Interaction) -> None:
        if not await self._ready(interaction):
            return
        s = await self._session_for(interaction)
        if s is None:
            return
        snap = s.queue.snapshot(10)
        lines = [f"**Now:** {snap['current']['title']}" if snap["current"] else "**Now:** nothing"]
        lines += [f"`{i}.` {t['title']} ({_fmt_ms(t['length_ms'])})" for i, t in enumerate(snap["upcoming"], 1)]
        if snap["length"] > 10:
            lines.append(f"... and {snap['length'] - 10} more")
        e = embeds.info("\n".join(lines), title="Queue")
        e.set_footer(text=f"Loop: {snap['loop']} | Volume: {s.volume}")
        await interaction.response.send_message(embed=e)

    @music.command(name="idle", description="(Admin) Idle behaviour of the music bot in this server.")
    @app_commands.describe(mode="A always connected, B 24/7 + autoplay, C leave after the timeout, D automatic",
                           timeout="Seconds before leaving (modes C and D, 10-86400)")
    @app_commands.choices(mode=[app_commands.Choice(name=n, value=v) for v, n in MODES.items()])
    @admin_only()
    async def idle(self, interaction: discord.Interaction, mode: app_commands.Choice[str],
                   timeout: int | None = None) -> None:
        changes = {"idle_mode": mode.value}
        if timeout is not None:
            changes["idle_timeout"] = timeout
        cfg, err = await self.bot.music_pool.update_settings(interaction.guild.id, **changes)
        if err:
            return await interaction.response.send_message(embed=embeds.error(err), ephemeral=True)
        await interaction.response.send_message(embed=embeds.ok(
            f"Idle mode: **{MODES[cfg['idle_mode']]}** | timeout: **{cfg['idle_timeout']} s** | autoplay: "
            f"**{'on' if cfg['autoplay'] else 'off'}**"), ephemeral=True)

    @music.command(name="bots", description="(Admin) Music bot pool status and invite links.")
    @admin_only()
    async def bots(self, interaction: discord.Interaction) -> None:
        bots = await self.bot.music_pool.list_bots()
        cap = await self.bot.music_pool.capacity()
        if not bots:
            return await interaction.response.send_message(embed=embeds.info("No music bots in the pool yet."), ephemeral=True)
        icon = {"available": "\U0001f7e2", "occupied": "\U0001f535", "offline": "\u26aa", "disabled": "\u26d4"}
        lines = []
        for b in bots[:20]:
            here = " (in this server)" if self.runner and self.runner.in_guild(b["id"], interaction.guild.id) else ""
            lines.append(f"{icon.get(b['availability'], '')} **{b['name']}** - {b['availability']}{here}")
        e = embeds.info("\n".join(lines), title="Music bots")
        e.set_footer(text=f"{cap['configured']} configured | {cap['online']} online | {cap['active_sessions']}/{cap['max_active']} sessions")
        await interaction.response.send_message(embed=e, ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Music(bot))

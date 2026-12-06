"""Bot entry point.

    python bot.py

Requires a .env file next to this file (copy .env.example).
"""

from __future__ import annotations

import logging
import os
import sys
import traceback

import discord
from discord.ext import commands
from dotenv import load_dotenv

from database import Database
from utils.musicpool import MusicPool
from utils.logger import setup_logging

load_dotenv()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
DB_PATH = os.path.join(DATA_DIR, "bot.db")

EXTENSIONS = (
    "cogs.errors",
    "cogs.config_cog",
    "cogs.moderation",
    "cogs.escalation",
    "cogs.warnexpiry",
    "cogs.casemgmt",
    "cogs.eventlogs",
    "cogs.logrouting",
    "cogs.evidence",
    "cogs.appeals",
    "cogs.modreports",
    "cogs.logs",
    "cogs.membertrack",
    "cogs.automations",
    "cogs.activityfeed",
    "cogs.announcements",
    "cogs.msglog",
    "cogs.antinuke",
    "cogs.antiraid",
    "cogs.antispam",
    "cogs.tickets",
    "cogs.backups",
    "cogs.welcome",
    "cogs.verification",
    "cogs.levels",
    "cogs.rolemenu",
    "cogs.utility",
    "cogs.tasks_cog",
    "cogs.dashboard",
    "cogs.music",
)

log = logging.getLogger("bot")


class SecurityBot(commands.Bot):
    def __init__(self) -> None:
        intents = discord.Intents.default()
        intents.members = True           # joins/leaves, roles, nicknames
        intents.message_content = True   # anti-spam and word filter

        super().__init__(
            command_prefix=commands.when_mentioned_or(os.getenv("PREFIX", "!")),
            intents=intents,
            help_command=None,
            case_insensitive=True,
            allowed_mentions=discord.AllowedMentions(
                everyone=False, roles=False, users=True, replied_user=False
            ),
            activity=discord.Activity(
                type=discord.ActivityType.watching, name="the server's security"
            ),
            status=discord.Status.online,
        )

        self.db = Database(DB_PATH)
        self.start_time = discord.utils.utcnow()
        self.owner_id = int(os.getenv("OWNER_ID") or 0) or None
        self.dev_guild_id = int(os.getenv("DEV_GUILD_ID") or 0) or None

    # -- startup ------------------------------------------------------------
    async def setup_hook(self) -> None:
        os.makedirs(os.path.join(DATA_DIR, "logs"), exist_ok=True)
        os.makedirs(os.path.join(DATA_DIR, "transcripts"), exist_ok=True)
        os.makedirs(os.path.join(DATA_DIR, "backups"), exist_ok=True)

        await self.db.connect()
        self.music_pool = MusicPool(self.db)  # Zyn Music (Stage 1: storage only, no connections yet)
        log.info("Database ready at %s", DB_PATH)

        loaded = 0
        for extension in EXTENSIONS:
            try:
                await self.load_extension(extension)
                loaded += 1
            except Exception:
                log.error("Could not load %s\n%s", extension, traceback.format_exc())
        log.info("Cogs loaded: %s/%s", loaded, len(EXTENSIONS))

        try:
            if self.dev_guild_id:
                guild = discord.Object(id=self.dev_guild_id)
                self.tree.copy_global_to(guild=guild)
                synced = await self.tree.sync(guild=guild)
                log.info("%s commands synced to the test server", len(synced))
            else:
                synced = await self.tree.sync()
                log.info("%s commands synced globally", len(synced))
        except discord.HTTPException:
            log.error("Failed to sync commands\n%s", traceback.format_exc())

    async def on_ready(self) -> None:
        log.info("Connected as %s (%s)", self.user, self.user.id)
        log.info("Servers: %s | Members cached: %s",
                 len(self.guilds), sum(g.member_count or 0 for g in self.guilds))

    async def on_guild_join(self, guild: discord.Guild) -> None:
        # Create the config row so we don't have to check for it later.
        await self.db.get("guild_config", guild.id)
        log.info("Joined %s (%s)", guild.name, guild.id)

    async def close(self) -> None:
        await self.db.close()
        await super().close()

    # -- utilities ----------------------------------------------------------
    @property
    def uptime_seconds(self) -> int:
        return int((discord.utils.utcnow() - self.start_time).total_seconds())


bot = SecurityBot()


@bot.command(name="sync")
@commands.is_owner()
async def sync_command(ctx: commands.Context, scope: str = "guild") -> None:
    """Re-syncs the slash commands. Usage: !sync [guild|global|clear]"""
    if scope == "global":
        synced = await bot.tree.sync()
        await ctx.reply(f"{len(synced)} commands synced globally "
                        f"(may take up to 1 hour to appear).")
    elif scope == "clear":
        bot.tree.clear_commands(guild=ctx.guild)
        await bot.tree.sync(guild=ctx.guild)
        await ctx.reply("Commands for this server cleared.")
    else:
        bot.tree.copy_global_to(guild=ctx.guild)
        synced = await bot.tree.sync(guild=ctx.guild)
        await ctx.reply(f"{len(synced)} commands synced in this server.")


@bot.command(name="reload")
@commands.is_owner()
async def reload_command(ctx: commands.Context, extension: str) -> None:
    """Reloads a cog without restarting the bot. Usage: !reload cogs.tickets"""
    try:
        await bot.reload_extension(extension)
    except Exception as exc:
        await ctx.reply(f"Error: `{exc}`")
        return
    await ctx.reply(f"`{extension}` recargado.")


def main() -> None:
    setup_logging(os.path.join(DATA_DIR, "logs"))

    token = os.getenv("DISCORD_TOKEN")
    if not token:
        print("ERROR: DISCORD_TOKEN is missing. Copy .env.example to .env and fill it in.")
        sys.exit(1)

    try:
        bot.run(token, log_handler=None)
    except discord.LoginFailure:
        print("ERROR: the token is not valid. Generate a new one in the Developer Portal.")
        sys.exit(1)
    except discord.PrivilegedIntentsRequired:
        print("ERROR: enable SERVER MEMBERS INTENT and MESSAGE CONTENT INTENT in the "
              "Developer Portal > your application > Bot.")
        sys.exit(1)


if __name__ == "__main__":
    main()

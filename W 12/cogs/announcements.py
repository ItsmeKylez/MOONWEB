"""Announcement Manager (Feature 3): delivers SCHEDULED announcements. Sending now / drafting happens through the dashboard API.
Reads the database every 30 s, so schedules survive restarts. A schedule missed by more than MISSED_GRACE seconds is marked
failed instead of posting something stale."""
from __future__ import annotations

import logging
import time

from discord.ext import commands, tasks

from utils import announcements as ann, modauditlog

log = logging.getLogger("bot.announcements")


class Announcements(commands.Cog, name="Anuncios"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.deliver_loop.start()

    async def cog_unload(self) -> None:
        self.deliver_loop.cancel()

    @tasks.loop(seconds=30)
    async def deliver_loop(self) -> None:
        await self.run_once()

    @deliver_loop.before_loop
    async def _before(self) -> None:
        await self.bot.wait_until_ready()
        try:
            n = await ann.recover_stuck(self.bot.db)
            if n:
                log.warning("%s announcement(s) left in 'sending' were marked failed", n)
        except Exception:
            log.exception("announcement recovery failed")

    async def run_once(self, now: int | None = None) -> int:
        """Send what is due. Returns how many rows were processed. Never raises."""
        now = now or int(time.time())
        done = 0
        try:
            rows = await ann.due(self.bot.db, now)
        except Exception:
            log.exception("announcement scheduler query failed")
            return 0
        for r in rows:
            try:
                row = await ann.claim(self.bot.db, r["guild_id"], r["id"])
                if row is None:
                    continue                       # someone else (a manual send, another tick) has it
                if now - (r["scheduled_at"] or now) > ann.MISSED_GRACE:
                    ok, err, mid = False, "The bot was offline at the scheduled time, so this was not posted. Check it and send it again.", None
                    await ann.fail_targets(self.bot.db, row, err)
                else:
                    ok, err, mid = await ann.deliver(self.bot, row)
                await ann.finish(self.bot.db, row, ok, message_id=mid, error=err)
                done += 1
                try:
                    await modauditlog.record(self.bot.db, row["guild_id"], row["created_by"] or 0, "announcement_change", source="scheduler",
                                             reason=("Scheduled announcement sent" if ok else f"Scheduled announcement failed: {err}")[:300],
                                             new={"id": row["id"], "title": row["title"], "channel_id": str(row["channel_id"]) if row["channel_id"] else None,
                                                     "channel_ids": [str(c) for c in await ann.channel_ids_of(self.bot.db, row)], "status": "sent" if ok else "failed"})
                except Exception:
                    log.exception("audit write failed")
            except Exception:
                log.exception("announcement %s could not be processed", r.get("id"))
        return done


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Announcements(bot))

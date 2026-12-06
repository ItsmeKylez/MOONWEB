"""Automation executors + event dispatch (Feature 6, stage 6B). The ONLY place automations touch Discord.

Safety rules enforced here (the engine in utils/automation.py is pure):
  * roles go through utils/selfservice.role_block_reason for BOTH add and remove (no admin/staff/managed/@everyone/above-the-bot roles);
  * every change that will create a member event is marked with automation.mark_own BEFORE it happens (loop guard, no chains);
  * DMs: fixed rule text + a footer saying it is automatic, never mentions; closed DMs are a Skip, not a failure;
  * channel posts: allowed_mentions=none, the bot must be able to view + send there;
  * notes are written as the bot, prefixed with the rule name;
  * kick / ban / timeout / delete do not exist here.
"""
from __future__ import annotations

import asyncio
import logging
import time

import discord

from utils import automation as au, memberintel, selfservice, staffnotes, temproles

log = logging.getLogger("bot.automation")

TRIGGER_OF = {"join": "member_joined", "verified": "member_verified", "role_add": "role_added", "role_remove": "role_removed"}
RECENT = 300                      # seconds: older events (imports, back-fills) never trigger anything
FOOTER = "\n\n— Automatic message from {guild}"


async def check_references(bot, guild, clean: dict) -> str | None:
    """Server-side check of every role / channel a rule points at. None = fine, else a readable reason (used on save and on enable)."""
    def role_name(rid):
        r = guild.get_role(rid)
        return r.name if r else str(rid)
    t = clean["trigger"]
    if t.get("role_id") and guild.get_role(t["role_id"]) is None:
        return "The role in the trigger doesn't exist in this server."
    for c in clean["conditions"]:
        if "role_id" in c and guild.get_role(c["role_id"]) is None:
            return "A role used in a condition doesn't exist in this server."
    protected = await selfservice._protected_ids(bot, guild)
    for a in clean["actions"]:
        if a["type"] in ("add_role", "remove_role"):
            role = guild.get_role(a["role_id"])
            why = await selfservice.role_block_reason(bot, guild, role, protected=protected)
            if why:
                return f"Role {role_name(a['role_id'])} can't be used by an automation: {why}"
        elif a["type"] == "post_message":
            ch = guild.get_channel(a["channel_id"])
            if ch is None or not hasattr(ch, "send"):
                return "The channel for the message doesn't exist or isn't a text channel."
            perms = ch.permissions_for(guild.me)
            if not (getattr(perms, "view_channel", False) and getattr(perms, "send_messages", False)):
                return f"The bot can't send messages in #{getattr(ch, 'name', ch.id)}."
    return None


def make_executors(bot, guild, member) -> dict:
    db, gid = bot.db, guild.id

    async def _role(rule, a, event, add: bool):
        role = guild.get_role(a["role_id"])
        why = await selfservice.role_block_reason(bot, guild, role)
        if why:
            raise RuntimeError(f"Role {getattr(role, 'name', a['role_id'])} can't be used: {why}")
        has = role in member.roles
        if add == has:
            raise au.Skip("member already has the role" if add else "member doesn't have the role")
        au.mark_own(gid, member.id, "role_added" if add else "role_removed", role.id)
        if add:
            cfg = await db.get("guild_config", gid)
            if cfg.get("verified_role") == role.id:                       # giving the verification role also makes a 'verified' event
                au.mark_own(gid, member.id, "member_verified", role.id)
            await member.add_roles(role, reason=f"Automation: {rule['name']}"[:100])
            if a.get("duration_seconds"):
                await temproles.schedule(db, gid, member.id, role.id, int(time.time()) + a["duration_seconds"], bot.user.id)
        else:
            await member.remove_roles(role, reason=f"Automation: {rule['name']}"[:100])

    async def add_role(rule, a, event): await _role(rule, a, event, True)
    async def remove_role(rule, a, event): await _role(rule, a, event, False)

    async def send_dm(rule, a, event):
        try:
            await member.send(content=a["text"] + FOOTER.format(guild=guild.name), allowed_mentions=discord.AllowedMentions.none())
        except discord.Forbidden:
            raise au.Skip("the member has DMs closed")
        except discord.HTTPException as e:
            raise au.Skip(f"the DM could not be sent ({e})")

    async def post_message(rule, a, event):
        ch = guild.get_channel(a["channel_id"])
        if ch is None or not hasattr(ch, "send"):
            raise RuntimeError("The channel no longer exists.")
        perms = ch.permissions_for(guild.me)
        if not (getattr(perms, "view_channel", False) and getattr(perms, "send_messages", False)):
            raise RuntimeError(f"The bot can't send messages in #{getattr(ch, 'name', ch.id)}.")
        await ch.send(content=a["text"], allowed_mentions=discord.AllowedMentions.none())

    async def add_note(rule, a, event):
        note, err = await staffnotes.add(db, gid, member.id, bot.user.id, f"[Automation: {rule['name']}] {a['text']}")
        if err:
            raise RuntimeError(err)

    return {"add_role": add_role, "remove_role": remove_role, "send_dm": send_dm, "post_message": post_message, "add_note": add_note}


async def run_event(bot, guild_id: int, user_id: int, kind: str, event_id: int | None, data: dict | None, at: int | None = None, *, now: int | None = None) -> list[dict]:
    """Dispatch ONE stored member event (kind = join|verified|role_add|role_remove). Never raises."""
    try:
        now = now or int(time.time())
        trig = TRIGGER_OF.get(kind)
        data = data if isinstance(data, dict) else {}
        if not trig or data.get("bot") or (at is not None and now - at > RECENT):
            return []
        db = bot.db
        if not await db.fetchval("SELECT COUNT(*) FROM automations WHERE guild_id=? AND enabled=1", (guild_id,), 0):
            return []
        guild = bot.get_guild(guild_id)
        member = guild.get_member(user_id) if guild else None
        if member is None or getattr(member, "bot", False):
            return []
        rid = data.get("role_id")
        event = {"guild_id": guild_id, "user_id": user_id, "kind": trig, "role_id": int(rid) if str(rid or "").isdigit() else None, "key": str(event_id) if event_id else None}
        joined = getattr(member, "joined_at", None)
        facts = {"role_ids": {r.id for r in member.roles}, "account_created": memberintel.account_created(user_id),
                 "joined_at": int(joined.timestamp()) if joined else await memberintel.first_join_at(db, guild_id, user_id),
                 "invite_code": await db.fetchval("SELECT code FROM member_invites WHERE guild_id=? AND user_id=? ORDER BY id DESC LIMIT 1", (guild_id, user_id), None)}
        return await au.process_event(db, event, facts=facts, executors=make_executors(bot, guild, member), now=now)
    except Exception:                                                  # noqa: BLE001
        log.exception("automation dispatch failed")
        return []


def make_hook(bot):
    """Plain function for membertrack.EVENT_HOOKS: schedules the dispatch so event recording is never slowed down or broken."""
    def hook(db, guild_id, user_id, kind, event_id, data, at):
        if db is not bot.db:
            return
        task = asyncio.get_running_loop().create_task(run_event(bot, guild_id, user_id, kind, event_id, data, at))
        task.add_done_callback(lambda t: t.cancelled() or t.exception() is None or log.error("automation task error: %s", t.exception()))
    return hook

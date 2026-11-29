"""Shared moderation action executor (Moderation V2, Phase 3a).

One place that PERFORMS dashboard moderation actions. It re-uses what already exists
(`modlog.create_case`, `modactions.revoke_timeout`, `escalation.evaluate`, the `temp_actions`
table that `cogs/tasks_cog.py` already sweeps) and adds NO new Discord behaviour for the old
slash commands (they are untouched).

Flow used by the web layer:
    clean(action, body)        -> validated params (or an error string)
    preview(...)               -> per-target verdict, NOTHING is changed (bulk preview)
    execute(...)               -> re-checks every target, then acts; one result per target

Safety rules (enforced here, never only in the browser):
  * hierarchy: not yourself, not the server owner, not the bot, not equal/above your top role,
    not above the bot's top role (bot owner outside the server only gets the bot-side checks)
  * the bot's own Discord permission for that action
  * `actions.low` / `actions.high` staff tier (`modperms`), bulk always needs `actions.high`
  * at most MAX_BULK targets, duplicates removed, double clicks blocked (`_inflight`)
  * every attempt that changes something is written to the append-only `mod_audit`
The pure helpers (`clean`, `parse_ids`) need no Discord; the rest only uses duck-typed
guild / member objects so it can be tested with fakes.
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from datetime import timedelta

import discord

from . import helpers, modauditlog, modlog, modperms
from . import modactions
from .time_parser import human_duration, parse_duration

log = logging.getLogger("bot.modexec")

MAX_BULK = 25
MAX_REASON = modactions.MAX_REASON
MAX_TIMEOUT = 28 * 86400
MAX_LONG = 365 * 86400
MAX_NICK = 32


@dataclass(frozen=True)
class Spec:
    label: str
    cap: str                      # actions.low | actions.high
    target: str = "member"        # member | user (a ban may target someone who is not in the server)
    duration: str = "none"        # none | optional | required
    reason_required: bool = False
    param: str | None = None      # role | channel | nickname | delete_hours
    case: str | None = None       # case action created in `cases` (None = audit log only)
    audit: str = ""               # mod_audit action
    perm: str = ""                # bot permission needed (guild_permissions attribute)
    danger: bool = False
    help: str = ""


# The 19 actions of the Moderation Actions page.
SPECS: dict[str, Spec] = {
    "warn":             Spec("Warn", "actions.low", reason_required=True, case="warn", audit="warn",
                             help="Adds a warning (counts toward automatic escalation if enabled)."),
    "timeout":          Spec("Timeout", "actions.low", duration="required", case="timeout", audit="timeout",
                             perm="moderate_members", help="Member can't talk or join voice. Max 28 days."),
    "untimeout":        Spec("Remove timeout", "actions.low", audit="untimeout", perm="moderate_members",
                             help="Ends an active timeout."),
    "nickname_set":     Spec("Set nickname", "actions.low", param="nickname", audit="nickname_change",
                             perm="manage_nicknames", help="Changes the member's server nickname."),
    "nickname_reset":   Spec("Reset nickname", "actions.low", audit="nickname_change",
                             perm="manage_nicknames", help="Removes the member's server nickname."),
    "voice_disconnect": Spec("Disconnect from voice", "actions.low", case="voice_disconnect",
                             audit="voice_disconnect", perm="move_members",
                             help="Removes the member from their voice channel."),
    "voice_mute":       Spec("Server-mute in voice", "actions.low", audit="voice_mute", perm="mute_members",
                             help="Mutes the member in voice (they must be in a voice channel)."),
    "voice_unmute":     Spec("Remove voice mute", "actions.low", audit="voice_unmute", perm="mute_members",
                             help="Removes the server mute."),
    "voice_move":       Spec("Move to voice channel", "actions.low", param="channel", audit="voice_move",
                             perm="move_members", help="Moves the member to another voice channel."),
    "kick":             Spec("Kick", "actions.high", reason_required=True, case="kick", audit="kick",
                             perm="kick_members", danger=True, help="Removes the member; they can rejoin."),
    "ban":              Spec("Ban", "actions.high", target="user", reason_required=True, param="delete_hours",
                             case="ban", audit="ban", perm="ban_members", danger=True,
                             help="Permanent ban. Works with a user ID even if they are not in the server."),
    "tempban":          Spec("Temporary ban", "actions.high", target="user", duration="required",
                             reason_required=True, param="delete_hours", case="tempban", audit="tempban",
                             perm="ban_members", danger=True, help="Ban that is lifted automatically."),
    "softban":          Spec("Softban", "actions.high", reason_required=True, case="softban", audit="softban",
                             perm="ban_members", danger=True,
                             help="Ban + immediate unban to delete the last day of their messages."),
    "unban":            Spec("Unban", "actions.high", target="user", audit="unban", perm="ban_members",
                             help="Lifts a ban (by user ID)."),
    "quarantine":       Spec("Quarantine", "actions.high", duration="optional", reason_required=True,
                             case="quarantine", audit="quarantine", perm="manage_roles",
                             help="Gives the configured quarantine role (optionally for a limited time)."),
    "unquarantine":     Spec("Remove quarantine", "actions.high", audit="unquarantine", perm="manage_roles",
                             help="Removes the quarantine role."),
    "role_add":         Spec("Add role", "actions.high", param="role", audit="role_change", perm="manage_roles",
                             help="Gives a role."),
    "role_remove":      Spec("Remove role", "actions.high", param="role", audit="role_change",
                             perm="manage_roles", help="Takes a role away."),
    "strip":            Spec("Remove all roles", "actions.high", reason_required=True, case="strip",
                             audit="role_change", perm="manage_roles", danger=True,
                             help="Removes every role the bot is able to remove. The list is saved in the audit log."),
}
assert len(SPECS) == 19


@dataclass
class Outcome:
    user_id: int
    name: str
    ok: bool
    code: str
    message: str
    case_number: int | None = None
    extra: dict = field(default_factory=dict)

    def out(self) -> dict:
        d = {"user_id": str(self.user_id), "name": self.name, "ok": self.ok, "code": self.code,
             "message": self.message, "case_number": self.case_number}
        if self.extra:
            d["extra"] = self.extra
        return d


# ---------------------------------------------------------------------------
#  Pure validation
# ---------------------------------------------------------------------------
def parse_ids(values) -> tuple[list[int], str | None]:
    """List of user IDs (strings or ints) -> (unique ints in order, error)."""
    if not isinstance(values, (list, tuple)) or not values:
        return [], "Choose at least one member."
    out: list[int] = []
    for v in values:
        s = str(v).strip()
        if not s.isdigit() or len(s) > 19 or int(s) <= 0:
            return [], f"“{s[:30]}” is not a valid user ID."
        if int(s) not in out:
            out.append(int(s))
    if len(out) > MAX_BULK:
        return [], f"At most {MAX_BULK} members at once."
    return out, None


def clean(action: str, body: dict) -> tuple[dict | None, str | None]:
    """Validates the non-target parameters. Returns (params, error)."""
    spec = SPECS.get(action)
    if spec is None:
        return None, "Unknown action."
    p: dict = {}
    reason, problem = modactions.clean_reason(body.get("reason"))
    if problem:
        return None, problem
    if spec.reason_required and not reason:
        return None, "A reason is required for this action."
    p["reason"] = reason
    p["notify"] = bool(body.get("notify", True))

    raw = body.get("duration")
    if spec.duration == "none":
        p["seconds"] = None
    else:
        text = str(raw).strip() if raw not in (None, "") else ""
        if not text:
            if spec.duration == "required":
                return None, "A duration is required (for example 30m, 12h or 7d)."
            p["seconds"] = None
        else:
            secs = parse_duration(text)
            if not secs:
                return None, "I don't understand that duration. Use for example 30m, 12h or 7d."
            limit = MAX_TIMEOUT if action == "timeout" else MAX_LONG
            if secs < 60:
                return None, "The duration must be at least 1 minute."
            if secs > limit:
                return None, ("Discord doesn't allow a timeout longer than 28 days."
                              if action == "timeout" else "The duration can't be longer than 365 days.")
            p["seconds"] = secs

    if spec.param == "role":
        r = str(body.get("role_id") or "").strip()
        if not r.isdigit() or int(r) <= 0:
            return None, "Choose a role."
        p["role_id"] = int(r)
    elif spec.param == "channel":
        c = str(body.get("channel_id") or "").strip()
        if not c.isdigit() or int(c) <= 0:
            return None, "Choose a voice channel."
        p["channel_id"] = int(c)
    elif spec.param == "nickname":
        nick = body.get("nickname")
        if not isinstance(nick, str) or not nick.strip():
            return None, "Type the new nickname."
        nick = nick.strip()
        if len(nick) > MAX_NICK:
            return None, f"A nickname can't be longer than {MAX_NICK} characters."
        p["nickname"] = nick
    elif spec.param == "delete_hours":
        try:
            h = int(body.get("delete_hours") or 0)
        except (TypeError, ValueError):
            return None, "Message deletion must be a number of hours (0-168)."
        if not 0 <= h <= 168:
            return None, "Message deletion must be between 0 and 168 hours."
        p["delete_hours"] = h
    return p, None


# ---------------------------------------------------------------------------
#  Lookups and checks
# ---------------------------------------------------------------------------
async def _member(guild, uid: int):
    m = guild.get_member(uid)
    if m is not None:
        return m
    fetch = getattr(guild, "fetch_member", None)
    if fetch is None:
        return None
    try:
        return await fetch(uid)
    except discord.HTTPException:
        return None


def _name(member, uid: int, bot=None) -> str:
    if member is not None:
        return str(getattr(member, "display_name", None) or getattr(member, "name", None) or uid)[:100]
    user = bot.get_user(uid) if bot is not None and hasattr(bot, "get_user") else None
    return str(user)[:100] if user is not None else f"User {uid}"


def _hierarchy(guild, actor, target) -> str | None:
    """Key of the hierarchy problem or None. Works for a Member actor and for the bot owner
    acting from outside the server (then only the bot-side checks apply)."""
    if getattr(actor, "id", None) == target.id:
        return "self"
    if target.id == guild.owner_id:
        return "owner"
    if target.id == guild.me.id:
        return "bot"
    if hasattr(actor, "top_role"):
        if actor.id != guild.owner_id and target.top_role >= actor.top_role:
            return "actor_rank"
    if target.top_role >= guild.me.top_role:
        return "bot_rank"
    return None


def _role_problem(guild, actor, role) -> str | None:
    if role is None:
        return "That role doesn't exist any more."
    if role.id == guild.id:
        return "@everyone can't be given or removed."
    if getattr(role, "managed", False):
        return "That role is managed by an integration and can't be assigned by hand."
    if role >= guild.me.top_role:
        return "That role is above the bot's highest role. Move the bot role up in Server Settings → Roles."
    if hasattr(actor, "top_role") and actor.id != guild.owner_id and role >= actor.top_role:
        return "That role is equal to or above your highest role."
    return None


async def _quarantine_role(bot, guild):
    cfg = await bot.db.get("guild_config", guild.id)
    rid = cfg.get("quarantine_role")
    return guild.get_role(rid) if rid else None


def _has_role(member, role) -> bool:
    return any(r.id == role.id for r in member.roles)


async def check(bot, guild, actor, action: str, uid: int, p: dict) -> tuple[str, str] | None:
    """None when the action can be tried on this target, else (code, plain-language reason).
    Does not change anything (the only I/O is reading the member / one ban lookup)."""
    spec = SPECS[action]
    if getattr(actor, "id", None) == uid:
        return "hierarchy", "You can't use moderation actions on yourself."
    if spec.perm and not getattr(guild.me.guild_permissions, spec.perm, False):
        nice = spec.perm.replace("_", " ").title()
        return "bot_perms", f"The bot is missing the “{nice}” permission."
    member = await _member(guild, uid)

    if spec.target == "member" and member is None:
        return "not_in_server", "That member is not in the server."
    if member is not None:
        key = _hierarchy(guild, actor, member)
        if key:
            return "hierarchy", modactions.HIERARCHY_EN[key]
    elif action in ("ban", "tempban") and uid == guild.owner_id:
        return "hierarchy", modactions.HIERARCHY_EN["owner"]

    if action in ("ban", "tempban") and member is None and hasattr(guild, "fetch_ban"):
        try:
            await guild.fetch_ban(discord.Object(id=uid))
            return "not_active", "That user is already banned."
        except discord.NotFound:
            pass
        except discord.HTTPException:
            pass
    if action == "unban":
        if hasattr(guild, "fetch_ban"):
            try:
                await guild.fetch_ban(discord.Object(id=uid))
            except discord.NotFound:
                return "not_active", "That user is not banned."
            except discord.HTTPException:
                pass
    if action == "timeout" and getattr(getattr(member, "guild_permissions", None), "administrator", False):
        return "hierarchy", "Discord doesn't allow timing out members with the Administrator permission."
    if action == "untimeout":
        until = getattr(member, "timed_out_until", None)
        if until is None or until.timestamp() <= time.time():
            return "not_active", "That member is not timed out."
    if action == "nickname_reset" and not getattr(member, "nick", None):
        return "no_change", "That member has no nickname set."
    if action == "nickname_set" and getattr(member, "nick", None) == p.get("nickname"):
        return "no_change", "That is already their nickname."
    if action in ("voice_disconnect", "voice_mute", "voice_move"):
        voice = getattr(member, "voice", None)
        if voice is None or getattr(voice, "channel", None) is None:
            return "not_in_voice", "That member is not in a voice channel."
    if action == "voice_mute" and getattr(member.voice, "mute", False):
        return "no_change", "That member is already server-muted."
    if action == "voice_unmute":
        voice = getattr(member, "voice", None)
        if voice is None or not getattr(voice, "mute", False):
            return "no_change", "That member is not server-muted."
    if action == "voice_move":
        ch = guild.get_channel(p["channel_id"])
        if ch is None or not hasattr(ch, "bitrate"):
            return "invalid", "Choose a voice or stage channel of this server."
        if member.voice.channel.id == ch.id:
            return "no_change", "That member is already in that channel."
    if action in ("role_add", "role_remove"):
        role = guild.get_role(p["role_id"])
        problem = _role_problem(guild, actor, role)
        if problem:
            return "hierarchy", problem
        if action == "role_add" and _has_role(member, role):
            return "no_change", "That member already has the role."
        if action == "role_remove" and not _has_role(member, role):
            return "no_change", "That member doesn't have the role."
    if action in ("quarantine", "unquarantine"):
        role = await _quarantine_role(bot, guild)
        if role is None:
            return "not_configured", ("No quarantine role is configured (Settings → General → "
                                      "Quarantine role), or it no longer exists.")
        problem = _role_problem(guild, actor, role)
        if problem:
            return "hierarchy", problem
        if action == "quarantine" and _has_role(member, role):
            return "no_change", "That member is already quarantined."
        if action == "unquarantine" and not _has_role(member, role):
            return "not_active", "That member is not quarantined."
    if action == "strip" and not _strippable(guild, member):
        return "no_change", "That member has no roles the bot can remove."
    return None


def _strippable(guild, member) -> list:
    return [r for r in member.roles
            if r.id != guild.id and not getattr(r, "managed", False) and r < guild.me.top_role]


# ---------------------------------------------------------------------------
#  Preview (changes nothing)
# ---------------------------------------------------------------------------
async def preview(bot, guild, actor, action: str, ids: list[int], p: dict) -> dict:
    spec = SPECS[action]
    rows = []
    for uid in ids:
        member = await _member(guild, uid)
        problem = await check(bot, guild, actor, action, uid, p)
        rows.append({"user_id": str(uid), "name": _name(member, uid, bot), "in_server": member is not None,
                     "ok": problem is None, "code": problem[0] if problem else "ok",
                     "message": problem[1] if problem else "Will be applied."})
    cfg = await bot.db.get("guild_config", guild.id)
    return {"action": action, "label": spec.label, "danger": spec.danger, "bulk": len(ids) > 1,
            "targets": rows, "will_apply": sum(r["ok"] for r in rows),
            "will_skip": sum(not r["ok"] for r in rows),
            "dm": {"server_setting": bool(cfg.get("dm_on_punish")), "requested": p.get("notify", True),
                   "note": ("Members are DM'd only when “DM members when punished” is on in Settings; "
                            "this switch can only turn the message off.")},
            "duration": human_duration(p["seconds"]) if p.get("seconds") else None}


# ---------------------------------------------------------------------------
#  Execution
# ---------------------------------------------------------------------------
def _fail(uid, name, code, message) -> Outcome:
    return Outcome(uid, name, False, code, message)


def _audit_reason(actor, reason) -> str:
    return f"Panel web: {actor} ({actor.id}) · {reason or 'no reason'}"[:512]


async def _void(bot, guild_id: int, number: int, why: str) -> None:
    """The case was created before the Discord call and that call failed: void it so the history is honest."""
    try:
        await bot.db.execute(
            "UPDATE cases SET voided_at=?, voided_by=0, void_reason=? WHERE guild_id=? AND number=?",
            (int(time.time()), why[:200], guild_id, number))
        await bot.db.execute(
            "UPDATE cases SET status='ended', resolved_at=? WHERE guild_id=? AND number=? AND status='active'",
            (int(time.time()), guild_id, number))
    except Exception:
        log.exception("could not void case %s", number)


async def _case(bot, guild, p, action, target, actor, **kw) -> int:
    return await modlog.create_case(bot, guild, action, target, actor, p.get("reason"), p.get("seconds"),
                                    notify=p.get("notify", True), source="dashboard", **kw)


async def _do(bot, guild, actor, action: str, uid: int, p: dict) -> Outcome:
    """Performs one action on one target. `check()` has already passed."""
    spec = SPECS[action]
    member = await _member(guild, uid)
    name = _name(member, uid, bot)
    reason = _audit_reason(actor, p.get("reason"))
    target = member or discord.Object(id=uid)
    try:
        # ---- reversals: reuse the exact code the buttons and slash commands already use
        if action == "untimeout":
            res = await modactions.revoke_timeout(bot, guild, member, actor, p.get("reason"),
                                                  source="dashboard", check_hierarchy=hasattr(actor, "top_role"),
                                                  notify=p.get("notify", True))
            return Outcome(uid, name, res.ok, res.code, res.message, res.case_number)
        if action == "unban":
            res = await modactions.revoke_ban(bot, guild, uid, actor, p.get("reason"), source="dashboard")
            return Outcome(uid, name, res.ok, res.code, res.message, res.case_number)

        if action == "warn":
            warn_id = await bot.db.execute(
                "INSERT INTO warns (guild_id, user_id, moderator_id, reason, created_at) VALUES (?,?,?,?,?)",
                (guild.id, uid, actor.id, (p["reason"] or "")[:900], int(time.time())))
            number = await _case(bot, guild, p, "warn", member, actor)
            from . import warnexpiry
            total = await warnexpiry.count_active(bot, guild.id, uid)
            extra = {"active_warnings": total}
            try:
                from . import escalation
                outcome = await escalation.evaluate(bot, guild, member, warn_id)
            except Exception:
                log.exception("escalation failed for %s", uid)
                outcome = None
            if outcome:
                extra["escalation"] = {"status": outcome.get("status"), "text": outcome.get("text"),
                                       "case": outcome.get("case"), "detail": outcome.get("detail")}
            return Outcome(uid, name, True, "ok", f"Warned. Now has {total} active warning(s).", number, extra)

        if action == "timeout":
            await member.timeout(timedelta(seconds=p["seconds"]), reason=reason)
            number = await _case(bot, guild, p, "timeout", member, actor)
            return Outcome(uid, name, True, "ok", f"Timed out for {human_duration(p['seconds'])}.", number)

        if action == "nickname_set":
            old = member.nick
            await member.edit(nick=p["nickname"], reason=reason)
            await _audit(bot, guild, actor, spec, uid, name, None, p, {"nick": old}, {"nick": p["nickname"]})
            return Outcome(uid, name, True, "ok", "Nickname changed.")
        if action == "nickname_reset":
            old = member.nick
            await member.edit(nick=None, reason=reason)
            await _audit(bot, guild, actor, spec, uid, name, None, p, {"nick": old}, {"nick": None})
            return Outcome(uid, name, True, "ok", "Nickname removed.")

        if action == "voice_disconnect":
            channel = member.voice.channel
            await member.move_to(None, reason=reason)
            number = await _case(bot, guild, p, "voice_disconnect", member, actor, channel=channel)
            return Outcome(uid, name, True, "ok", "Disconnected from voice.", number)
        if action in ("voice_mute", "voice_unmute"):
            await member.edit(mute=(action == "voice_mute"), reason=reason)
            await _audit(bot, guild, actor, spec, uid, name, None, p,
                         {"mute": action == "voice_unmute"}, {"mute": action == "voice_mute"})
            return Outcome(uid, name, True, "ok", "Server-muted." if action == "voice_mute" else "Mute removed.")
        if action == "voice_move":
            ch = guild.get_channel(p["channel_id"])
            old = member.voice.channel
            await member.move_to(ch, reason=reason)
            await _audit(bot, guild, actor, spec, uid, name, None, p, {"channel": str(old.id)},
                         {"channel": str(ch.id)})
            return Outcome(uid, name, True, "ok", f"Moved to {getattr(ch, 'name', 'the channel')}.")

        if action == "kick":
            number = await _case(bot, guild, p, "kick", member, actor)       # first: the DM can still be delivered
            try:
                await member.kick(reason=reason)
            except discord.HTTPException:
                await _void(bot, guild.id, number, "Kick failed on Discord")
                raise
            return Outcome(uid, name, True, "ok", "Kicked.", number)

        if action in ("ban", "tempban"):
            number = await _case(bot, guild, p, action, target, actor)
            try:
                await guild.ban(target, reason=reason, delete_message_seconds=p.get("delete_hours", 0) * 3600)
            except discord.HTTPException:
                await _void(bot, guild.id, number, "Ban failed on Discord")
                raise
            await bot.db.execute("DELETE FROM temp_actions WHERE guild_id=? AND user_id=? AND action='ban'",
                                 (guild.id, uid))
            msg = "Banned."
            if action == "tempban":
                await bot.db.execute(
                    "INSERT INTO temp_actions (guild_id, user_id, action, expires_at) VALUES (?,?,?,?)",
                    (guild.id, uid, "ban", int(time.time()) + p["seconds"]))
                msg = f"Banned for {human_duration(p['seconds'])}."
            return Outcome(uid, name, True, "ok", msg, number)

        if action == "softban":
            number = await _case(bot, guild, p, "softban", member, actor)
            try:
                await guild.ban(member, reason=reason, delete_message_seconds=86400)
            except discord.HTTPException:
                await _void(bot, guild.id, number, "Softban failed on Discord")
                raise
            try:
                await guild.unban(member, reason=reason)
            except discord.HTTPException as exc:
                # They ARE banned now. Say so instead of pretending it worked.
                await _void(bot, guild.id, number, "Unban half of the softban failed")
                again = await _case(bot, guild, {**p, "notify": False}, "ban", member, actor)
                return Outcome(uid, name, False, "discord_error",
                               f"Banned, but the automatic unban failed ({exc}). Unban them manually.", again)
            return Outcome(uid, name, True, "ok", "Softbanned (messages of the last day deleted).", number)

        if action == "quarantine":
            role = await _quarantine_role(bot, guild)
            await member.add_roles(role, reason=reason)
            await bot.db.execute("DELETE FROM temp_actions WHERE guild_id=? AND user_id=? AND action='quarantine'",
                                 (guild.id, uid))
            if p.get("seconds"):
                await bot.db.execute(
                    "INSERT INTO temp_actions (guild_id, user_id, action, expires_at) VALUES (?,?,?,?)",
                    (guild.id, uid, "quarantine", int(time.time()) + p["seconds"]))
            number = await _case(bot, guild, p, "quarantine", member, actor)
            return Outcome(uid, name, True, "ok", "Quarantined." + (
                f" Ends in {human_duration(p['seconds'])}." if p.get("seconds") else ""), number)
        if action == "unquarantine":
            role = await _quarantine_role(bot, guild)
            await member.remove_roles(role, reason=reason)
            await bot.db.execute("DELETE FROM temp_actions WHERE guild_id=? AND user_id=? AND action='quarantine'",
                                 (guild.id, uid))
            await _audit(bot, guild, actor, spec, uid, name, None, p, {"quarantined": True}, {"quarantined": False})
            return Outcome(uid, name, True, "ok", "Quarantine removed.")

        if action in ("role_add", "role_remove"):
            role = guild.get_role(p["role_id"])
            if action == "role_add":
                await member.add_roles(role, reason=reason)
            else:
                await member.remove_roles(role, reason=reason)
            await _audit(bot, guild, actor, spec, uid, name, None, p, None,
                         {"role": str(role.id), "role_name": role.name,
                          "change": "added" if action == "role_add" else "removed"})
            return Outcome(uid, name, True, "ok", f"Role {role.name} " + ("added." if action == "role_add" else "removed."))

        if action == "strip":
            roles = _strippable(guild, member)
            await member.remove_roles(*roles, reason=reason)
            number = await _case(bot, guild, p, "strip", member, actor)
            await _audit(bot, guild, actor, spec, uid, name, number, p,
                         {"roles": [{"id": str(r.id), "name": r.name} for r in roles]}, {"roles": []})
            return Outcome(uid, name, True, "ok", f"Removed {len(roles)} role(s).", number,
                           {"removed_roles": [r.name for r in roles]})
    except discord.Forbidden:
        return _fail(uid, name, "bot_perms", "Discord refused: the bot's role is too low or it lacks permission.")
    except discord.NotFound:
        return _fail(uid, name, "not_found", "Discord no longer finds that member or channel.")
    except discord.HTTPException as exc:
        log.warning("action %s failed on %s/%s: %s", action, guild.id, uid, exc)
        return _fail(uid, name, "discord_error", f"Discord returned an error: {exc}")
    return _fail(uid, name, "unsupported", "That action is not available.")


async def _audit(bot, guild, actor, spec: Spec, uid, name, case_number, p, previous, new) -> None:
    try:
        await modauditlog.record(bot.db, guild.id, actor.id, spec.audit, actor_name=str(actor)[:100],
                                 target_id=uid, target_name=name, case_number=case_number,
                                 reason=p.get("reason"), previous=previous, new=new)
    except Exception:                       # never break the action because of the log
        log.exception("mod_audit write failed (%s)", spec.audit)


async def execute(bot, guild, actor, action: str, ids: list[int], p: dict, *,
                  tier: str | None = None, overrides: dict | None = None,
                  pause: float = 0.25) -> list[Outcome]:
    """Re-checks EVERYTHING (never trusts the preview), then performs the action on each target."""
    spec = SPECS[action]
    results: list[Outcome] = []
    needed = "actions.high" if len(ids) > 1 else spec.cap          # bulk is always the higher level
    if not modperms.allowed(tier, needed, overrides):
        return [_fail(u, f"User {u}", "denied", "Your staff level doesn't allow this.") for u in ids]
    for i, uid in enumerate(ids):
        key = (guild.id, uid, "exec")
        if key in modactions._inflight:
            results.append(_fail(uid, f"User {uid}", "busy", "Another action on this member is still running."))
            continue
        modactions._inflight.add(key)
        try:
            problem = await check(bot, guild, actor, action, uid, p)
            if problem:
                member = await _member(guild, uid)
                results.append(_fail(uid, _name(member, uid, bot), problem[0], problem[1]))
                continue
            res = await _do(bot, guild, actor, action, uid, p)
            results.append(res)
            # Case-backed actions and the two reversals are audited here; the others audited inside _do.
            if res.ok and (spec.case or action in ("untimeout", "unban")) and action != "strip":
                await _audit(bot, guild, actor, spec, uid, res.name, res.case_number, p, None,
                             {"result": res.message})
        except Exception:
            log.exception("unexpected error in action %s on %s", action, uid)
            results.append(_fail(uid, f"User {uid}", "error", "Unexpected error. Nothing more was done for this member."))
        finally:
            modactions._inflight.discard(key)
        if pause and i < len(ids) - 1:
            await asyncio.sleep(pause)
    return results


async def resolve_actor(bot, guild, user_id: int):
    """Member for the dashboard user (fresh from Discord) or the bot owner as a plain user."""
    member = await _member(guild, user_id)
    if member is not None:
        return member
    if getattr(bot, "owner_id", None) and user_id == bot.owner_id:
        user = await modactions._resolve_user(bot, user_id)
        if user is not None:
            return user
    return None


def catalog(tier: str | None, overrides: dict | None = None) -> list[dict]:
    """Actions the staff level may run (the UI only offers these; the server re-checks anyway)."""
    out = []
    for name, s in SPECS.items():
        out.append({"action": name, "label": s.label, "cap": s.cap, "danger": s.danger, "help": s.help,
                    "needs_user_id": s.target == "user", "duration": s.duration,
                    "reason_required": s.reason_required, "param": s.param,
                    "dm": bool(s.case) or name in ("untimeout", "unban"),
                    "allowed": modperms.allowed(tier, s.cap, overrides)})
    return out

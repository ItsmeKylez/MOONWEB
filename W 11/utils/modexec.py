"""Shared moderation action executor (Moderation V2, Phase 3a).

ONE place that plans and performs member-targeted moderation actions from the dashboard. It reuses the existing
building blocks instead of re-implementing them: `modlog.create_case` (case + log + DM), `modactions.revoke_ban` /
`revoke_timeout` (unban / untimeout), `helpers.hierarchy_problem` (role hierarchy), `escalation.evaluate` (after a
warning), `modauditlog.record` (append-only moderator audit).

Flow for every request:   clean_request -> build_plan (dry run, NO side effects) -> execute (re-plans, then acts).
The browser never decides what is allowed: `execute` always re-checks permissions, hierarchy and state itself, so a
stale or hand-made preview cannot bypass anything.

The action list is a registry (`SPECS`). Adding / removing an action means editing that table only.
Dashboard-origin cases use source='dashboard'. Role / nickname changes only write to `mod_audit` (like the /rol
command, they never created cases).
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

import discord

from . import escalation, helpers, modactions, modauditlog, modlog, temproles, warnexpiry
from .time_parser import human_duration, parse_duration

log = logging.getLogger("bot.modexec")

MAX_TARGETS = 25
MAX_TIMEOUT = 28 * 86400            # Discord's own limit
MAX_TEMP = 365 * 86400
MAX_NICK = 32
MIN_REASON = 3
LOW, HIGH = "actions.low", "actions.high"     # capabilities (utils/modperms.py)
BULK_CAP = HIGH                                # running one action on 2+ members needs this as well

HIER_EN = {
    "self": "You can't target yourself.",
    "owner": "You can't act on the server owner.",
    "bot": "That is the bot itself.",
    "actor_rank": "That member's highest role is equal to or above yours.",
    "bot_rank": "The bot's role is below that member's highest role. Move the bot role up in Server Settings → Roles.",
}


@dataclass(frozen=True)
class Spec:
    key: str
    label: str
    group: str
    cap: str                       # capability needed (tier check is done by the web layer AND re-checked there)
    help: str
    reason: str = "required"       # required | optional | none
    duration: str = "none"         # none | required | optional
    params: tuple[str, ...] = ()   # extra inputs: delete_hours | role | nickname | warn_id
    bulk: bool = True
    member_required: bool = True
    bot_perm: str | None = None
    audit: str = ""                # mod_audit action name
    case: str | None = None        # case action created (None = audit log only)
    danger: bool = False           # UI asks for an extra-strong confirmation


SPECS: tuple[Spec, ...] = (
    Spec("warn", "Warn", "Warnings", LOW, "Adds a warning and a case. Escalation rules (if enabled) are evaluated afterwards.",
         audit="warn", case="warn"),
    Spec("unwarn", "Remove a warning", "Warnings", HIGH, "Deletes one specific warning of the member and records an 'unwarn' case.",
         reason="optional", params=("warn_id",), bulk=False, audit="warn_remove", case="unwarn"),
    Spec("timeout", "Timeout", "Timeouts", LOW, "Mutes the member for a set time (max 28 days).",
         duration="required", bot_perm="moderate_members", audit="timeout", case="timeout"),
    Spec("untimeout", "Remove timeout", "Timeouts", LOW, "Ends an active timeout now.",
         reason="optional", bot_perm="moderate_members", audit="untimeout", case="untimeout"),
    Spec("kick", "Kick", "Removal", HIGH, "Removes the member; they can rejoin with a new invite.",
         bot_perm="kick_members", audit="kick", case="kick", danger=True),
    Spec("ban", "Ban", "Removal", HIGH, "Permanent ban. Works on members who already left (by ID).",
         params=("delete_hours",), member_required=False, bot_perm="ban_members", audit="ban", case="ban", danger=True),
    Spec("tempban", "Temporary ban", "Removal", HIGH, "Ban that lifts itself after the duration.",
         duration="required", params=("delete_hours",), member_required=False, bot_perm="ban_members", audit="tempban",
         case="tempban", danger=True),
    Spec("softban", "Softban", "Removal", HIGH, "Bans and immediately unbans to delete the last day of their messages.",
         bot_perm="ban_members", audit="softban", case="softban", danger=True),
    Spec("unban", "Unban", "Removal", HIGH, "Lifts a ban (the member must be banned).",
         reason="optional", member_required=False, bot_perm="ban_members", audit="unban", case="unban"),
    Spec("quarantine", "Quarantine", "Quarantine", HIGH, "Gives the server's quarantine role (set in Config). Optional timer.",
         duration="optional", bot_perm="manage_roles", audit="quarantine", case="quarantine"),
    Spec("unquarantine", "Remove quarantine", "Quarantine", HIGH, "Takes the quarantine role back.",
         reason="optional", bot_perm="manage_roles", audit="unquarantine", case="unquarantine"),
    Spec("strip", "Remove all roles", "Roles & nicknames", HIGH, "Removes every role the bot and you are allowed to remove.",
         bot_perm="manage_roles", audit="role_change", case="strip", danger=True),
    Spec("role_add", "Add a role", "Roles & nicknames", HIGH, "Gives one role, for ever or for a set time (then the bot takes it back). Audit log only (no case).",
         reason="optional", duration="optional", params=("role",), bot_perm="manage_roles", audit="role_change"),
    Spec("role_remove", "Remove a role", "Roles & nicknames", HIGH, "Takes one role away. Audit log only (no case).",
         reason="optional", params=("role",), bot_perm="manage_roles", audit="role_change"),
    Spec("nickname", "Change nickname", "Roles & nicknames", LOW, "Sets a new nickname. Audit log only (no case).",
         reason="optional", params=("nickname",), bulk=False, bot_perm="manage_nicknames", audit="nickname_change"),
    Spec("nickname_reset", "Reset nickname", "Roles & nicknames", LOW, "Clears the nickname. Audit log only (no case).",
         reason="optional", bot_perm="manage_nicknames", audit="nickname_change"),
    Spec("voice_disconnect", "Disconnect from voice", "Voice", LOW, "Kicks the member out of their voice channel.",
         reason="optional", bot_perm="move_members", audit="voice_disconnect", case="voice_disconnect"),
)
BY_KEY = {s.key: s for s in SPECS}


def catalog_entry(s: Spec) -> dict:
    return {"key": s.key, "label": s.label, "group": s.group, "cap": s.cap, "help": s.help, "reason": s.reason,
            "duration": s.duration, "params": list(s.params), "bulk": s.bulk, "member_required": s.member_required,
            "danger": s.danger, "max_duration": MAX_TIMEOUT if s.key == "timeout" else MAX_TEMP}


# --------------------------------------------------------------------------------------------- request cleaning
def clean_request(spec: Spec, params: Any, reason: Any) -> tuple[dict, str | None, str | None]:
    """(clean params, reason, error). Never raises on bad browser input."""
    params = params if isinstance(params, dict) else {}
    why, problem = modactions.clean_reason(reason)
    if problem:
        return {}, None, problem
    if spec.reason == "required" and (why is None or len(why.strip()) < MIN_REASON):
        return {}, None, f"A reason is required for this action (at least {MIN_REASON} characters)."
    if spec.reason == "none":
        why = None
    out: dict[str, Any] = {}
    if spec.duration != "none":
        raw = params.get("duration")
        secs = None
        if isinstance(raw, bool):
            secs = None
        elif isinstance(raw, int) and raw > 0:
            secs = raw
        elif isinstance(raw, str) and raw.strip():
            secs = parse_duration(raw.strip())
            if secs is None:
                return {}, None, "I don't understand that duration. Use for example 30m, 12h or 7d."
        if secs is None and spec.duration == "required":
            return {}, None, "A duration is required for this action (for example 30m, 12h or 7d)."
        if secs is not None:
            limit = MAX_TIMEOUT if spec.key == "timeout" else MAX_TEMP
            if secs > limit:
                return {}, None, f"The duration can't be longer than {human_duration(limit)}."
            out["duration"] = int(secs)
    if "delete_hours" in spec.params:
        raw = params.get("delete_hours", 0)
        try:
            hours = int(raw or 0)
        except (TypeError, ValueError):
            return {}, None, "Hours of messages to delete must be a number from 0 to 168."
        if not 0 <= hours <= 168:
            return {}, None, "Hours of messages to delete must be a number from 0 to 168."
        out["delete_hours"] = hours
    if "role" in spec.params:
        raw = str(params.get("role") or "").strip()
        if not raw.isdigit() or len(raw) > 20:
            return {}, None, "Pick a role."
        out["role"] = int(raw)
    if "nickname" in spec.params:
        nick = params.get("nickname")
        nick = nick.strip() if isinstance(nick, str) else ""
        if not nick or len(nick) > MAX_NICK:
            return {}, None, f"The nickname must be 1 to {MAX_NICK} characters."
        out["nickname"] = nick
    if "warn_id" in spec.params:
        raw = str(params.get("warn_id") or "").strip()
        if not raw.isdigit() or len(raw) > 18:
            return {}, None, "Pick the warning to remove."
        out["warn_id"] = int(raw)
    return out, why, None


def clean_targets(raw: Any, spec: Spec) -> tuple[list[int], str | None]:
    if not isinstance(raw, list) or not raw:
        return [], "Pick at least one member."
    ids: list[int] = []
    for v in raw:
        s = str(v).strip()
        if not s.isdigit() or not 0 < len(s) <= 20 or int(s) <= 0:
            return [], f"'{s[:30]}' is not a valid user ID."
        if int(s) not in ids:
            ids.append(int(s))
    if len(ids) > MAX_TARGETS:
        return [], f"At most {MAX_TARGETS} members at a time."
    if len(ids) > 1 and not spec.bulk:
        return [], f"{spec.label} can only be done on one member at a time."
    return ids, None


# --------------------------------------------------------------------------------------------- actor + hierarchy
async def resolve_actor(bot, guild, user_id: int):
    """The Discord Member behind the dashboard session (fresh from Discord), or the bot owner as a plain user.
    The tier check is the web layer's job; this only finds who is acting so hierarchy can be checked."""
    member = guild.get_member(user_id)
    if member is None:
        try:
            member = await guild.fetch_member(user_id)
        except discord.HTTPException:
            member = None
    if member is not None:
        return member
    if bot.owner_id and user_id == bot.owner_id:
        return await modactions._resolve_user(bot, user_id)
    return None


def hierarchy_key(guild, actor, member) -> str | None:
    if hasattr(actor, "top_role"):
        return helpers.hierarchy_problem(guild, actor, member)
    if member.id == guild.owner_id:
        return "owner"
    if member.id == guild.me.id:
        return "bot"
    if member.top_role >= guild.me.top_role:
        return "bot_rank"
    return None


def _is_owner(guild, actor) -> bool:
    return actor.id == guild.owner_id


def _role_problem(guild, actor, role) -> str | None:
    if role is None:
        return "That role doesn't exist any more."
    if role.is_default():
        return "@everyone can't be added or removed."
    if role >= guild.me.top_role:
        return "That role is above the bot's role. Move the bot role up in Server Settings → Roles."
    if role.managed:
        return "That role is managed by an integration and can't be assigned by hand."
    if not _is_owner(guild, actor) and hasattr(actor, "top_role") and role >= actor.top_role:
        return "That role is equal to or above your own highest role."
    return None


# --------------------------------------------------------------------------------------------- plan (dry run)
@dataclass
class Target:
    user_id: int
    name: str
    ok: bool = True
    code: str = "ok"
    problem: str | None = None
    summary: str = ""
    member: Any = field(default=None, repr=False)

    def out(self) -> dict:
        return {"user_id": str(self.user_id), "name": self.name, "ok": self.ok, "code": self.code,
                "problem": self.problem, "summary": self.summary}


def _name_of(bot, guild, uid: int, member=None) -> str:
    m = member or guild.get_member(uid)
    if m is not None:
        return getattr(m, "display_name", None) or getattr(m, "name", None) or f"Unknown ({uid})"
    u = bot.get_user(uid)
    return getattr(u, "name", None) or f"Unknown ({uid})"


def _no(t: Target, code: str, problem: str) -> Target:
    t.ok, t.code, t.problem = False, code, problem
    return t


async def _quarantine_role(bot, guild):
    cfg = await bot.db.get("guild_config", guild.id)
    rid = cfg.get("quarantine_role")
    return guild.get_role(rid) if rid else None


async def _check_target(bot, guild, actor, spec: Spec, uid: int, p: dict) -> Target:
    member = guild.get_member(uid)
    t = Target(uid, _name_of(bot, guild, uid, member), member=member)
    key = spec.key
    if actor is not None and uid == actor.id:
        return _no(t, "hierarchy", HIER_EN["self"])
    if member is None:
        if spec.member_required:
            return _no(t, "not_in_server", "That user is not in the server.")
    else:
        h = hierarchy_key(guild, actor, member)
        if h:
            return _no(t, "hierarchy", HIER_EN[h])

    now = int(time.time())
    if key == "warn":
        t.summary = "Add a warning and open a case"
    elif key == "unwarn":
        row = await bot.db.fetchone("SELECT id, reason FROM warns WHERE id=? AND guild_id=? AND user_id=?",
                                    (p["warn_id"], guild.id, uid))
        if row is None:
            return _no(t, "not_found", "That warning doesn't exist for this member.")
        t.summary = f"Remove warning #{row['id']}"
    elif key == "timeout":
        if member.guild_permissions.administrator:
            return _no(t, "forbidden", "Discord doesn't allow timing out administrators.")
        t.summary = f"Timeout for {human_duration(p['duration'])}"
        until = getattr(member, "timed_out_until", None)
        if until is not None and until.timestamp() > now:
            t.summary += " (replaces the current timeout)"
    elif key == "untimeout":
        until = getattr(member, "timed_out_until", None)
        if until is None or until.timestamp() <= now:
            return _no(t, "not_active", "That member is not timed out.")
        t.summary = "End the timeout now"
    elif key == "kick":
        t.summary = "Kick from the server"
    elif key in ("ban", "tempban"):
        try:
            await guild.fetch_ban(discord.Object(id=uid))
            return _no(t, "not_active", "That user is already banned.")
        except discord.NotFound:
            pass
        except discord.HTTPException as exc:
            return _no(t, "discord_error", f"Couldn't check the ban list: {exc}")
        if member is None and await modactions._resolve_user(bot, uid) is None:
            return _no(t, "not_found", "No Discord user has that ID.")
        t.summary = ("Ban permanently" if key == "ban" else f"Ban for {human_duration(p['duration'])}")
        if p.get("delete_hours"):
            t.summary += f", delete {p['delete_hours']}h of messages"
    elif key == "softban":
        t.summary = "Ban + unban (deletes the last 24h of messages)"
    elif key == "unban":
        try:
            await guild.fetch_ban(discord.Object(id=uid))
        except discord.NotFound:
            return _no(t, "not_active", "That user is not banned.")
        except discord.HTTPException as exc:
            return _no(t, "discord_error", f"Couldn't check the ban list: {exc}")
        t.summary = "Lift the ban"
    elif key == "quarantine":
        role = await _quarantine_role(bot, guild)
        if role is None:
            return _no(t, "unsupported", "No quarantine role is set for this server (Config → quarantine role).")
        if role >= guild.me.top_role:
            return _no(t, "bot_rank", "The quarantine role is above the bot's role.")
        if role in member.roles:
            return _no(t, "not_active", "That member is already quarantined.")
        t.summary = "Give the quarantine role" + (f" for {human_duration(p['duration'])}" if p.get("duration") else " (no timer)")
    elif key == "unquarantine":
        role = await _quarantine_role(bot, guild)
        if role is None or role not in member.roles:
            return _no(t, "not_active", "That member is not quarantined.")
        t.summary = "Take the quarantine role back"
    elif key == "strip":
        mine = _removable(guild, actor, member)
        if not mine:
            return _no(t, "not_active", "That member has no roles you and the bot are allowed to remove.")
        t.summary = f"Remove {len(mine)} role(s)"
    elif key in ("role_add", "role_remove"):
        role = guild.get_role(p["role"])
        bad = _role_problem(guild, actor, role)
        if bad:
            return _no(t, "forbidden", bad)
        has = role in member.roles
        if key == "role_add" and has:
            return _no(t, "not_active", f"Already has {role.name}.")
        if key == "role_remove" and not has:
            return _no(t, "not_active", f"Doesn't have {role.name}.")
        t.summary = f"{'Add' if key == 'role_add' else 'Remove'} role {role.name}" + (f" for {human_duration(p['duration'])}" if key == "role_add" and p.get("duration") else "")
    elif key == "nickname":
        if member.nick == p["nickname"]:
            return _no(t, "not_active", "Already has that nickname.")
        t.summary = f"Set nickname to {p['nickname']}"
    elif key == "nickname_reset":
        if not member.nick:
            return _no(t, "not_active", "That member has no custom nickname.")
        t.summary = "Clear the nickname"
    elif key == "voice_disconnect":
        v = getattr(member, "voice", None)
        if v is None or getattr(v, "channel", None) is None:
            return _no(t, "not_active", "That member is not in a voice channel.")
        t.summary = f"Disconnect from {v.channel.name}"
    return t


def _removable(guild, actor, member) -> list:
    out = []
    for r in member.roles:
        if r.is_default() or r.managed or r >= guild.me.top_role:
            continue
        if not _is_owner(guild, actor) and hasattr(actor, "top_role") and r >= actor.top_role:
            continue
        out.append(r)
    return out


@dataclass
class Plan:
    spec: Spec
    params: dict
    reason: str | None
    targets: list[Target]
    error: str | None = None
    code: str = "ok"

    @property
    def eligible(self) -> list[Target]:
        return [t for t in self.targets if t.ok]

    def out(self) -> dict:
        return {"action": self.spec.key, "label": self.spec.label, "ok": self.error is None, "error": self.error,
                "code": self.code, "reason": self.reason, "params": {k: str(v) for k, v in self.params.items()},
                "targets": [t.out() for t in self.targets], "eligible": len(self.eligible),
                "skipped": len(self.targets) - len(self.eligible), "danger": self.spec.danger,
                "bulk": len(self.targets) > 1}


async def build_plan(bot, guild, actor, action: str, targets: Any, params: Any, reason: Any) -> Plan:
    """Dry run: validates everything and says what WOULD happen. No side effects."""
    spec = BY_KEY.get(action)
    if spec is None:
        return Plan(Spec("?", "?", "", LOW, ""), {}, None, [], "Unknown action.", "invalid")
    ids, err = clean_targets(targets, spec)
    if err:
        return Plan(spec, {}, None, [], err, "invalid")
    p, why, err = clean_request(spec, params, reason)
    if err:
        return Plan(spec, {}, None, [], err, "invalid")
    if actor is None:
        return Plan(spec, p, why, [], "Couldn't identify you in this server.", "denied")
    if spec.bot_perm and not getattr(guild.me.guild_permissions, spec.bot_perm, False):
        return Plan(spec, p, why, [], f"The bot is missing the “{spec.bot_perm.replace('_', ' ').title()}” permission in this server.",
                    "bot_perms")
    plan = Plan(spec, p, why, [])
    for uid in ids:
        plan.targets.append(await _check_target(bot, guild, actor, spec, uid, p))
    return plan


# --------------------------------------------------------------------------------------------- execution
@dataclass
class Outcome:
    ok: bool
    message: str
    case_number: int | None = None
    previous: Any = None
    new: Any = None
    warnings: list[str] = field(default_factory=list)


_inflight: set[tuple[int, int, str]] = set()


def _fail(message: str, **kw) -> Outcome:
    return Outcome(False, message, **kw)


async def _perform(bot, guild, actor, spec: Spec, t: Target, p: dict, reason: str | None, dm: bool | None) -> Outcome:
    m, uid, key = t.member, t.user_id, spec.key
    notify = dm is not False
    audit_reason = modactions._audit_reason(actor, reason, "dashboard")
    case = lambda action, target, duration=None, **kw: modlog.create_case(          # noqa: E731
        bot, guild, action, target, actor, reason, duration, notify=notify, source="dashboard", force_dm=dm, **kw)

    if key == "warn":
        warn_id = await bot.db.execute(
            "INSERT INTO warns (guild_id, user_id, moderator_id, reason, created_at) VALUES (?,?,?,?,?)",
            (guild.id, uid, actor.id, (reason or "")[:900], int(time.time())))
        total = await warnexpiry.count_active(bot, guild.id, uid)
        number = await case("warn", m)
        out = Outcome(True, f"Warned. {total} active warning(s). Case #{number}.", number, new={"warn_id": warn_id, "active_warnings": total})
        try:
            esc = await escalation.evaluate(bot, guild, m, warn_id)
        except Exception:
            log.exception("escalation failed for %s", uid)
            esc = None
        if esc:
            out.warnings.append(f"Automatic escalation: {esc.get('text') or esc.get('detail')} "
                                f"({'case #%s' % esc['case'] if esc.get('case') else esc.get('status')}).")
        return out
    if key == "unwarn":
        row = await bot.db.fetchone("SELECT * FROM warns WHERE id=? AND guild_id=? AND user_id=?", (p["warn_id"], guild.id, uid))
        if row is None:
            return _fail("That warning no longer exists.")
        await bot.db.execute("DELETE FROM warns WHERE id=? AND guild_id=?", (p["warn_id"], guild.id))
        number = await case("unwarn", m)
        return Outcome(True, f"Warning #{p['warn_id']} removed. Case #{number}.", number, previous=dict(row))
    if key == "timeout":
        await m.timeout(timedelta(seconds=p["duration"]), reason=audit_reason)
        number = await case("timeout", m, p["duration"])
        return Outcome(True, f"Timed out for {human_duration(p['duration'])}. Case #{number}.", number, new={"seconds": p["duration"]})
    if key == "untimeout":
        res = await modactions.revoke_timeout(bot, guild, m, actor, reason, source="dashboard", check_hierarchy=False, notify=notify)
        return Outcome(res.ok, res.message if not res.ok else f"Timeout removed. Case #{res.case_number}.", res.case_number)
    if key == "unban":
        res = await modactions.revoke_ban(bot, guild, uid, actor, reason, source="dashboard")
        return Outcome(res.ok, res.message if not res.ok else f"Unbanned. Case #{res.case_number}.", res.case_number)
    if key == "kick":
        number = await case("kick", m)                  # same order as /kick: the DM must go out before the member leaves
        try:
            await m.kick(reason=audit_reason)
        except (discord.Forbidden, discord.HTTPException) as exc:
            return _fail(f"Discord refused the kick ({exc}). Case #{number} was already recorded; void it on the Cases page.",
                         case_number=number)
        return Outcome(True, f"Kicked. Case #{number}.", number)
    if key in ("ban", "tempban"):
        target = m or await modactions._resolve_user(bot, uid) or discord.Object(id=uid)
        await guild.ban(target, reason=audit_reason, delete_message_seconds=p.get("delete_hours", 0) * 3600)
        if key == "tempban":
            await bot.db.execute("INSERT INTO temp_actions (guild_id, user_id, action, expires_at) VALUES (?,?,?,?)",
                                 (guild.id, uid, "ban", int(time.time()) + p["duration"]))
        number = await case(key, target, p.get("duration") if key == "tempban" else None)
        tail = f" Lifts in {human_duration(p['duration'])}." if key == "tempban" else ""
        return Outcome(True, f"Banned. Case #{number}.{tail}", number, new={"delete_hours": p.get("delete_hours", 0)})
    if key == "softban":
        await guild.ban(m, reason=f"softban · {audit_reason}", delete_message_seconds=86400)
        await guild.unban(m, reason="softban")
        number = await case("softban", m)
        return Outcome(True, f"Softbanned. Case #{number}.", number)
    if key == "quarantine":
        role = await _quarantine_role(bot, guild)
        await m.add_roles(role, reason=audit_reason)
        await bot.db.execute("DELETE FROM temp_actions WHERE guild_id=? AND user_id=? AND action='newmember'", (guild.id, uid))   # a staff quarantine replaces the new-member timer
        if p.get("duration"):
            await bot.db.execute("INSERT INTO temp_actions (guild_id, user_id, action, expires_at) VALUES (?,?,?,?)",
                                 (guild.id, uid, "quarantine", int(time.time()) + p["duration"]))
        number = await case("quarantine", m, p.get("duration"))
        return Outcome(True, f"Quarantined. Case #{number}.", number, new={"role": role.id, "seconds": p.get("duration")})
    if key == "unquarantine":
        role = await _quarantine_role(bot, guild)
        await m.remove_roles(role, reason=audit_reason)
        await bot.db.execute("DELETE FROM temp_actions WHERE guild_id=? AND user_id=? AND action IN ('quarantine','newmember')", (guild.id, uid))
        number = await case("unquarantine", m)
        return Outcome(True, f"Quarantine removed. Case #{number}.", number)
    if key == "strip":
        roles = _removable(guild, actor, m)
        if not roles:
            return _fail("Nothing left to remove.")
        await m.remove_roles(*roles, reason=audit_reason)
        number = await case("strip", m)
        return Outcome(True, f"Removed {len(roles)} role(s). Case #{number}.", number,
                       previous={"roles": [{"id": r.id, "name": r.name} for r in roles]})
    if key in ("role_add", "role_remove"):
        role = guild.get_role(p["role"])
        if key == "role_add":
            await m.add_roles(role, reason=audit_reason)
            if p.get("duration"):          # temporary role: the expiry loop (utils/temproles) takes it back; adding again restarts the timer
                await temproles.schedule(bot.db, guild.id, uid, role.id, int(time.time()) + p["duration"], actor.id)
        else:
            await m.remove_roles(role, reason=audit_reason)
            await temproles.cancel(bot.db, guild.id, uid, role.id)      # removed by hand: no timer left to fire
        tail = f" It will be removed in {human_duration(p['duration'])}." if key == "role_add" and p.get("duration") else ""
        return Outcome(True, f"{'Added' if key == 'role_add' else 'Removed'} {role.name}.{tail}",
                       new={"role": {"id": role.id, "name": role.name}, "change": "add" if key == "role_add" else "remove",
                            **({"seconds": p["duration"]} if key == "role_add" and p.get("duration") else {})})
    if key in ("nickname", "nickname_reset"):
        old = m.nick
        new = p["nickname"] if key == "nickname" else None
        await m.edit(nick=new, reason=audit_reason)
        return Outcome(True, "Nickname updated." if new else "Nickname cleared.", previous={"nickname": old}, new={"nickname": new})
    if key == "voice_disconnect":
        ch = m.voice.channel
        await m.move_to(None, reason=audit_reason)
        number = await case("voice_disconnect", m, channel=ch)
        return Outcome(True, f"Disconnected from {ch.name}. Case #{number}.", number, previous={"channel": {"id": ch.id, "name": ch.name}})
    return _fail("Unsupported action.")


async def execute(bot, guild, actor, action: str, targets: Any, params: Any, reason: Any, *, dm: bool | None = None,
                  confirm_count: int | None = None, delay: float = 0.4) -> dict:
    """Re-plans (never trusts a preview), then performs the eligible targets one by one. One failure never stops the rest.
    For 2+ members `confirm_count` must equal the number of eligible members, so a stale preview can't run."""
    plan = await build_plan(bot, guild, actor, action, targets, params, reason)
    if plan.error:
        return {"ok": False, "code": plan.code, "error": plan.error, "results": [], "summary": {"applied": 0, "failed": 0, "skipped": 0}}
    spec, eligible = plan.spec, plan.eligible
    if not eligible:
        return {"ok": False, "code": "nothing", "error": "None of the selected members can have this action applied.",
                "results": [dict(t.out(), applied=False, message=t.problem) for t in plan.targets],
                "summary": {"applied": 0, "failed": 0, "skipped": len(plan.targets)}}
    if len(plan.targets) > 1 and confirm_count != len(eligible):
        return {"ok": False, "code": "stale", "error": f"The list changed since the preview ({len(eligible)} member(s) can be actioned now). Preview again.",
                "results": [], "summary": {"applied": 0, "failed": 0, "skipped": 0}}
    results, applied, failed = [], 0, 0
    for i, t in enumerate(plan.targets):
        row = t.out()
        if not t.ok:
            row.update(applied=False, message=t.problem)
            results.append(row)
            continue
        key = (guild.id, t.user_id, spec.key)
        if key in _inflight:
            row.update(ok=False, applied=False, code="busy", message="That action is already being processed.")
            failed += 1
            results.append(row)
            continue
        _inflight.add(key)
        try:
            out = await _perform(bot, guild, actor, spec, t, plan.params, plan.reason, dm)
        except discord.Forbidden:
            out = _fail("Discord refused: the bot's role is too low or it lacks the permission.")
        except discord.HTTPException as exc:
            out = _fail(f"Discord returned an error: {exc}")
        except Exception:
            log.exception("%s failed for %s in %s", spec.key, t.user_id, guild.id)
            out = _fail("Unexpected error. Nothing else was changed for this member; check the bot log.")
        finally:
            _inflight.discard(key)
        if out.ok:
            applied += 1
            try:
                await modauditlog.record(bot.db, guild.id, actor.id, spec.audit, actor_name=str(actor)[:100], target_id=t.user_id,
                                         target_name=t.name, case_number=out.case_number, reason=plan.reason,
                                         previous=out.previous, new={"action": spec.key, **(out.new or {})}, source="dashboard")
            except Exception:
                log.exception("mod_audit write failed for %s", spec.key)
                out.warnings.append("The action happened but writing the moderator audit entry failed.")
        else:
            failed += 1
        row.update(applied=out.ok, message=out.message, case_number=out.case_number, warnings=out.warnings, ok=out.ok)
        results.append(row)
        if len(eligible) > 1 and delay and i < len(plan.targets) - 1:
            await asyncio.sleep(delay)
    return {"ok": failed == 0, "code": "ok" if failed == 0 else "partial", "error": None, "results": results,
            "summary": {"applied": applied, "failed": failed, "skipped": len(plan.targets) - len(eligible)}}

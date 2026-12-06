"""Moderation V2 API (Phase 1: foundation).

Mounted by web/server.py under /api/guilds/{gid}/mod/... . The middleware has already
resolved the caller's staff tier (request["tier"]); EVERY endpoint here still calls
`self.need(request, "<capability>")` so nothing depends on the browser hiding a button.
Numbers come from the real tables only. Things that don't exist yet are returned as null
(the UI says which phase adds them), never as 0 or invented values.
"""
from __future__ import annotations

import time
from typing import Any

import discord
from aiohttp import web

from utils import automation, automation_exec, memberexport, onboarding, automod, casemgmt, lockdown as lockdown_core, escalation, joinimport, memberintel, staffstats, modactions, modauditlog, modcases, modexec, modperms, msglog, msgmanage
from utils import appeals as appeals_core, memberreports, staffnotes, selfservice, activityfeed, announcements, rolepanels, roleaudit, temproles

DAY = 86400
PAGE = 25


class ModApi:
    def __init__(self, dash, api_error):
        self.d = dash                 # the Dashboard (gives us bot, helpers for users / cases)
        self.ApiError = api_error

    def register(self, router, g: str) -> None:
        router.add_get(g + "/mod/me", self.me)
        router.add_get(g + "/mod/activity", self.activity_list)
        router.add_get(g + "/mod/activity/summary", self.activity_summary)
        router.add_get(g + "/mod/announcements", self.ann_list)
        router.add_post(g + "/mod/announcements", self.ann_create)
        router.add_get(g + "/mod/announcements/{aid}", self.ann_get)
        router.add_put(g + "/mod/announcements/{aid}", self.ann_edit)
        router.add_post(g + "/mod/announcements/{aid}/schedule", self.ann_schedule)
        router.add_post(g + "/mod/announcements/{aid}/unschedule", self.ann_unschedule)
        router.add_post(g + "/mod/announcements/{aid}/send", self.ann_send)
        router.add_post(g + "/mod/announcements/{aid}/delete", self.ann_delete)
        router.add_get(g + "/mod/panels", self.pn_list)
        router.add_post(g + "/mod/panels", self.pn_create)
        router.add_get(g + "/mod/panels/{pid}", self.pn_get)
        router.add_put(g + "/mod/panels/{pid}", self.pn_edit)
        router.add_post(g + "/mod/panels/{pid}/publish", self.pn_publish)
        router.add_post(g + "/mod/panels/{pid}/unpublish", self.pn_unpublish)
        router.add_post(g + "/mod/panels/{pid}/delete", self.pn_delete)
        router.add_get(g + "/mod/roles", self.roles_overview)
        router.add_get(g + "/mod/roles/{rid}/members", self.roles_members)
        router.add_get(g + "/mod/temp-roles", self.temp_roles_list)
        router.add_post(g + "/mod/temp-roles/{tid}/cancel", self.temp_roles_cancel)
        router.add_get(g + "/mod/onboarding", self.onboarding_get)
        router.add_put(g + "/mod/onboarding", self.onboarding_put)
        router.add_get(g + "/mod/onboarding/progress", self.onboarding_progress)
        router.add_get(g + "/mod/automations", self.automations_list)                    # Feature 6 / 6B (API only, no UI yet)
        router.add_get(g + "/mod/automations/runs", self.automations_runs)
        router.add_post(g + "/mod/automations/preview", self.automations_preview)
        router.add_post(g + "/mod/automations", self.automations_create)
        router.add_put(g + "/mod/automations/{id}", self.automations_update)
        router.add_post(g + "/mod/automations/{id}/enable", self.automations_enable)
        router.add_post(g + "/mod/automations/{id}/disable", self.automations_disable)
        router.add_delete(g + "/mod/automations/{id}", self.automations_delete)
        router.add_get(g + "/mod/requests", self.requests_list)
        router.add_post(g + "/mod/requests/{rid}/handle", self.request_handle)
        router.add_get(g + "/mod/overview", self.overview)
        router.add_get(g + "/mod/audit", self.audit)
        router.add_get(g + "/mod/members", self.members)
        router.add_get(g + "/mod/members/export", self.members_export)      # BEFORE /mod/members/{uid}
        router.add_get(g + "/mod/members/{uid}", self.member)
        router.add_get(g + "/mod/actions", self.actions_catalog)
        router.add_get(g + "/mod/actions/context", self.actions_context)
        router.add_post(g + "/mod/actions/preview", self.actions_preview)
        router.add_post(g + "/mod/actions/execute", self.actions_execute)
        router.add_get(g + "/mod/cases", self.cases)
        router.add_get(g + "/mod/cases/export", self.cases_export)
        router.add_get(g + "/mod/cases/{number}", self.case_get)
        router.add_post(g + "/mod/cases/{number}/edit", self.case_edit)
        router.add_post(g + "/mod/cases/{number}/void", self.case_void)
        router.add_post(g + "/mod/cases/{number}/restore", self.case_restore)
        router.add_post(g + "/mod/cases/{number}/notes", self.case_note_add)
        router.add_get(g + "/mod/cases/{number}/evidence/{eid}", self.case_evidence_file)
        router.add_get(g + "/mod/warnings", self.warnings)
        router.add_delete(g + "/mod/warnings/{wid}", self.warning_remove)
        router.add_get(g + "/mod/escalation", self.escalation_get)
        router.add_put(g + "/mod/escalation", self.escalation_put)
        router.add_get(g + "/mod/messages", self.messages)
        router.add_put(g + "/mod/messages/settings", self.messages_settings_put)
        router.add_post(g + "/mod/messages/clear", self.messages_clear)
        router.add_post(g + "/mod/messages/preview", self.messages_preview)
        router.add_post(g + "/mod/messages/delete", self.messages_delete)
        router.add_post(g + "/mod/messages/preserve", self.messages_preserve)
        router.add_post(g + "/mod/messages/release", self.messages_release)
        router.add_get(g + "/mod/appeals", self.appeals_list)
        router.add_get(g + "/mod/appeals/{aid}", self.appeal_get)
        router.add_post(g + "/mod/appeals/{aid}/state", self.appeal_state)
        router.add_post(g + "/mod/appeals/{aid}/assign", self.appeal_assign)
        router.add_post(g + "/mod/appeals/{aid}/note", self.appeal_note)
        router.add_post(g + "/mod/appeals/{aid}/decide", self.appeal_decide)
        router.add_get(g + "/mod/notes", self.notes_list)
        router.add_post(g + "/mod/notes", self.note_add)
        router.add_post(g + "/mod/notes/{nid}/edit", self.note_edit)
        router.add_post(g + "/mod/notes/{nid}/delete", self.note_delete)
        router.add_get(g + "/mod/notes/{nid}/history", self.note_history)
        router.add_get(g + "/mod/permissions", self.perms_get)
        router.add_put(g + "/mod/permissions", self.perms_put)
        router.add_get(g + "/mod/staff", self.staff_activity)
        router.add_get(g + "/mod/automod", self.automod_get)
        router.add_put(g + "/mod/automod", self.automod_master)
        router.add_put(g + "/mod/automod/{rule}", self.automod_rule_put)
        router.add_delete(g + "/mod/automod/{rule}", self.automod_rule_reset)
        router.add_get(g + "/mod/lockdown", self.lockdown_get)
        router.add_post(g + "/mod/lockdown/lock", self.lockdown_lock)
        router.add_post(g + "/mod/lockdown/unlock", self.lockdown_unlock)
        router.add_put(g + "/mod/lockdown/slowmode", self.lockdown_slowmode)
        router.add_put(g + "/mod/lockdown/newmember", self.lockdown_newmember)
        router.add_post(g + "/mod/joinimport/preview", self.joinimport_preview)
        router.add_post(g + "/mod/joinimport/run", self.joinimport_run)

    # ------------------------------------------------------------------ staff activity (phase 6d)
    async def staff_activity(self, request: web.Request) -> web.Response:
        await self.need(request, "audit.view")
        guild = request["guild"]
        days = self._qint(request.query, "days", 30, 1, 365)
        since = int(time.time()) - days * 86400
        a = await staffstats.activity(self.d.bot, guild, since)
        ids = [r["id"] for r in a["moderators"]] + [u for u, _ in a["inactive"]]
        out = {"days": days, "since": since, "totals": a["totals"], "appeals": a["appeals"], "staff_count": a["staff_count"],
               "truncated": a["truncated"], "automated": a["automated"],
               "moderators": [{**r, "id": str(r["id"])} for r in a["moderators"]],
               "inactive": [{"id": str(u), "tier": t} for u, t in a["inactive"]],
               "users": self.d._users(guild, ids)}
        return web.json_response(out)


    # ------------------------------------------------------------------ Lockdown, slowmode, new members (phase 7b)
    @staticmethod
    def _lk_reason(body: dict, default: str) -> str:
        r = body.get("reason")
        if r is None or r == "":
            return default
        if not isinstance(r, str) or len(r.strip()) > 200:
            raise ValueError("The reason must be text of up to 200 characters.")
        return r.strip() or default

    def _lk_channel(self, guild, body: dict):
        raw = body.get("channel_id")
        try:
            cid = int(raw)
        except (TypeError, ValueError):
            raise self.ApiError(400, "Pick a channel.")
        ch = next((c for c in guild.text_channels if c.id == cid), None)
        if ch is None:
            raise self.ApiError(404, "That text channel doesn't exist in this server.")
        return ch

    async def _lockdown_view(self, guild, tier=None, ov=None) -> dict:
        db = self.d.bot.db
        st = await lockdown_core.status(db, guild.id)
        snap = {r["channel_id"]: r for r in st["channels"]}
        live = {c.id for c in guild.text_channels}
        me = guild.me
        chans = []
        for c in guild.text_channels:
            perms = c.permissions_for(me)
            chans.append({"id": str(c.id), "name": c.name, "slowmode": int(getattr(c, "slowmode_delay", 0) or 0),
                          "locked": c.id in snap, "prior": snap[c.id]["prior"] if c.id in snap else None,
                          "read_only": c.id not in snap and c.overwrites_for(guild.default_role).send_messages is False,
                          "can_lock": bool(perms.manage_roles), "can_slowmode": bool(getattr(perms, "manage_channels", False))})
        locked = [{"id": str(r["channel_id"]), "name": next((c.name for c in guild.text_channels if c.id == r["channel_id"]), None),
                   "prior": r["prior"], "locked_at": r["locked_at"]} for r in st["channels"]]
        raid_cfg = await db.get("antiraid_config", guild.id)
        cog = self.d.bot.get_cog("Anti-raid")
        nm = await lockdown_core.get_newmember(db, guild.id)
        gcfg = await db.get("guild_config", guild.id)
        role = guild.get_role(gcfg.get("quarantine_role")) if gcfg.get("quarantine_role") else None
        problem = None
        if role is None:
            problem = "No quarantine role is set for this server (Config → quarantine role)."
        elif me is not None and role >= me.top_role:
            problem = "The quarantine role is above the bot's highest role."
        by = st["by"]
        out = {"lockdown": {"active": st["active"], "locked_count": st["locked_count"], "since": st["since"],
                            "by": str(by) if by else None, "source": st["source"], "reason": st["reason"],
                            "missing_channels": sum(1 for r in st["channels"] if r["channel_id"] not in live)},
               "locked": locked, "channels": chans,
               "raid": {"enabled": bool(raid_cfg["enabled"]), "panic": bool(raid_cfg["panic"]), "lockdown_on_raid": bool(raid_cfg["lockdown"]),
                        "lockdown_minutes": raid_cfg["lockdown_minutes"], "active_now": bool(cog.raid_active(guild.id)) if cog is not None else False},
               "newmember": {**nm, "role_name": role.name if role else None, "problem": problem,
                             "updated_by": str(nm["updated_by"]) if nm["updated_by"] else None},
               "limits": {"slowmode_max": 21600, "minutes_min": lockdown_core.MIN_MINUTES, "minutes_max": lockdown_core.MAX_MINUTES, "reason_max": 200},
               "users": self.d._users(guild, [by] if by else [])}
        if tier is not None:
            out["can_use"] = modperms.allowed(tier, "lockdown.use", ov)
            out["can_manage"] = modperms.allowed(tier, "raid.manage", ov)
        return out

    async def _lockdown_reply(self, request, message: str, result: dict) -> web.Response:
        guild = request["guild"]
        ov = await modperms.get_overrides(self.d.bot.db, guild.id)
        return web.json_response({"message": message, "result": result, "view": await self._lockdown_view(guild, request["tier"], ov)})

    async def lockdown_get(self, request: web.Request) -> web.Response:
        tier = await self.need(request, "overview.view")
        guild = request["guild"]
        ov = await modperms.get_overrides(self.d.bot.db, guild.id)
        return web.json_response(await self._lockdown_view(guild, tier, ov))

    async def lockdown_lock(self, request: web.Request) -> web.Response:
        await self.need(request, "lockdown.use")
        guild, db, sess = request["guild"], self.d.bot.db, request["session"]
        body = await self.d._body(request)
        scope = body.get("scope")
        if scope not in ("server", "channel"):
            raise self.ApiError(400, 'scope must be "server" or "channel".')
        try:
            reason = self._lk_reason(body, "Dashboard lockdown" if scope == "server" else "Dashboard channel lock")
        except ValueError as e:
            raise self.ApiError(400, str(e))
        if scope == "server":
            if body.get("confirm") is not True:
                raise self.ApiError(400, "Confirm the lockdown first (confirm: true).")
            chans, target = list(guild.text_channels), None
        else:
            target = self._lk_channel(guild, body)
            chans = [target]
        res = await lockdown_core.lock(db, guild, chans, actor_id=sess["user_id"], source="dashboard", reason=f"{reason} · {sess.get('name') or sess['user_id']}")
        if scope == "channel" and not res["locked"]:
            why = ("Already locked." if res["already_locked"] else "@everyone already can't write there, so there is nothing to lock." if res["already_denied"]
                   else "The bot is missing Manage Roles in that channel." if res["no_permission"] else "Discord refused the change.")
            raise self.ApiError(409, why)
        if scope == "server" and not res["locked"] and not res["already_locked"] and not res["already_denied"]:
            raise self.ApiError(502, "No channel could be locked (the bot needs Manage Roles).")
        await self._audit(request, "server_lockdown" if scope == "server" else "channel_lock", reason=reason,
                          target_id=target.id if target else None, target_name=f"#{target.name}" if target else None, new=res)
        msg = (f"Locked {res['locked']} channel(s)." if scope == "server" else f"#{target.name} locked.")
        return await self._lockdown_reply(request, msg, res)

    async def lockdown_unlock(self, request: web.Request) -> web.Response:
        await self.need(request, "lockdown.use")
        guild, db, sess = request["guild"], self.d.bot.db, request["session"]
        body = await self.d._body(request)
        scope = body.get("scope")
        if scope not in ("server", "channel"):
            raise self.ApiError(400, 'scope must be "server" or "channel".')
        try:
            reason = self._lk_reason(body, "Dashboard unlock")
        except ValueError as e:
            raise self.ApiError(400, str(e))
        target = None
        if scope == "server":
            if body.get("confirm") is not True:
                raise self.ApiError(400, "Confirm the unlock first (confirm: true).")
            if not (await lockdown_core.status(db, guild.id))["active"]:
                raise self.ApiError(409, "Nothing is locked by the bot right now.")
            ids = None
        else:
            target = self._lk_channel(guild, body)
            if not any(r["channel_id"] == target.id for r in await lockdown_core.snapshots(db, guild.id)):
                raise self.ApiError(409, "That channel wasn't locked by the bot, so there is nothing to restore.")
            ids = [target.id]
        res = await lockdown_core.unlock(db, guild, channel_ids=ids, reason=f"{reason} · {sess.get('name') or sess['user_id']}")
        await self._audit(request, "server_unlock" if scope == "server" else "channel_unlock", reason=reason,
                          target_id=target.id if target else None, target_name=f"#{target.name}" if target else None, new=res)
        bits = [f"restored {res['restored']}"]
        if res["left_alone"]:
            bits.append(f"{res['left_alone']} left as someone changed them")
        if res["gone"]:
            bits.append(f"{res['gone']} deleted")
        if res["failed"] or res["no_permission"]:
            bits.append(f"{res['failed'] + res['no_permission']} could NOT be restored (still locked, press Unlock again after fixing permissions)")
        return await self._lockdown_reply(request, "Unlock done: " + ", ".join(bits) + ".", res)

    async def lockdown_slowmode(self, request: web.Request) -> web.Response:
        await self.need(request, "lockdown.use")
        guild, sess = request["guild"], request["session"]
        body = await self.d._body(request)
        ch = self._lk_channel(guild, body)
        try:
            secs = lockdown_core.slowmode_ok(body.get("seconds"))
            reason = self._lk_reason(body, "Dashboard slowmode")
        except ValueError as e:
            raise self.ApiError(400, str(e))
        if not getattr(ch.permissions_for(guild.me), "manage_channels", False):
            raise self.ApiError(400, "The bot is missing Manage Channels in that channel.")
        before = int(getattr(ch, "slowmode_delay", 0) or 0)
        if before == secs:
            raise self.ApiError(409, "That channel already has this slowmode.")
        try:
            await ch.edit(slowmode_delay=secs, reason=f"{reason} · {sess.get('name') or sess['user_id']}"[:400])
        except discord.HTTPException as e:
            raise self.ApiError(502, f"Discord refused the change: {getattr(e, 'text', None) or e}")
        await self._audit(request, "slowmode_change", reason=reason, target_id=ch.id, target_name=f"#{ch.name}",
                          previous={"seconds": before}, new={"seconds": secs})
        return await self._lockdown_reply(request, f"Slowmode in #{ch.name}: {secs}s." if secs else f"Slowmode in #{ch.name} turned off.", {"previous": before, "seconds": secs})

    async def lockdown_newmember(self, request: web.Request) -> web.Response:
        await self.need(request, "raid.manage")
        guild, db, sess = request["guild"], self.d.bot.db, request["session"]
        body = await self.d._body(request)
        try:
            enabled, minutes = lockdown_core.validate_newmember(body)
        except ValueError as e:
            raise self.ApiError(400, str(e))
        if enabled:
            v = await self._lockdown_view(guild)
            if v["newmember"]["problem"]:
                raise self.ApiError(400, v["newmember"]["problem"])
        before = await lockdown_core.get_newmember(db, guild.id)
        await lockdown_core.save_newmember(db, guild.id, enabled, minutes, sess["user_id"])
        keep = lambda d: {"enabled": d["enabled"], "minutes": d["minutes"]}
        if keep(before) != {"enabled": enabled, "minutes": minutes}:
            await self._audit(request, "newmember_restriction", reason="New-member restriction", previous=keep(before), new={"enabled": enabled, "minutes": minutes})
        return await self._lockdown_reply(request, "New-member restriction saved.", {"enabled": enabled, "minutes": minutes})

    # ------------------------------------------------------------------ AutoMod rules (phase 7a)
    async def _automod_view(self, guild, tier=None, ov=None) -> dict:
        from cogs.antispam import POINTS          # the engine's own table: single source of truth
        db = self.d.bot.db
        cfg = await db.get("antispam_config", guild.id)
        rules = await automod.get_rules(db, guild.id)
        items = []
        for key in automod.RULES:
            st = automod.public_state(key, cfg, rules.get(key))
            st["default_points"] = POINTS[key]
            items.append(st)
        week = int(time.time()) - 7 * DAY
        acted = await db.fetchval(
            "SELECT COUNT(*) FROM cases WHERE guild_id=? AND created_at>=? AND (reason LIKE 'Anti-spam:%' OR reason LIKE 'AutoMod rule:%')",
            (guild.id, week), 0)
        words = await db.fetchval("SELECT COUNT(*) FROM filtered_words WHERE guild_id=?", (guild.id,), 0)
        out = {"master": {"enabled": bool(cfg["enabled"]), "window_seconds": cfg["msg_window"], "delete_message": bool(cfg["delete_message"]),
                          "ladder": {k: cfg[k] for k in ("warn_at", "mute_at", "kick_at", "ban_at", "mute_minutes", "decay")}},
               "rules": items, "actions": [{"key": k, "label": v} for k, v in automod.ACTIONS.items()],
               "limits": {"points_min": automod.POINTS_MIN, "points_max": automod.POINTS_MAX, "max_exempt": automod.MAX_EXEMPT},
               "cases_7d": acted, "banned_words": words}
        if tier is not None:
            out["can_edit"] = modperms.allowed(tier, "automod.manage", ov)
        return out

    async def automod_get(self, request: web.Request) -> web.Response:
        tier = await self.need(request, "overview.view")
        guild = request["guild"]
        ov = await modperms.get_overrides(self.d.bot.db, guild.id)
        return web.json_response(await self._automod_view(guild, tier, ov))

    async def automod_master(self, request: web.Request) -> web.Response:
        """Master switch: the same `antispam_config.enabled` the Anti-spam page writes."""
        await self.need(request, "automod.manage")
        guild, db = request["guild"], self.d.bot.db
        body = await self.d._body(request)
        if set(body) != {"enabled"} or not isinstance(body["enabled"], bool):
            raise self.ApiError(400, "Send {\"enabled\": true or false}.")
        before = bool((await db.get("antispam_config", guild.id))["enabled"])
        if before != body["enabled"]:
            await db.set("antispam_config", guild.id, enabled=int(body["enabled"]))
            await self._audit(request, "automod_change", reason="AutoMod master switch",
                              previous={"enabled": before}, new={"enabled": body["enabled"]})
        return web.json_response(await self._automod_view(guild, request["tier"], await modperms.get_overrides(db, guild.id)))

    def _automod_key(self, request: web.Request) -> str:
        key = request.match_info.get("rule", "")
        if key not in automod.RULES:
            raise self.ApiError(404, "That rule doesn't exist.")
        return key

    async def automod_rule_put(self, request: web.Request) -> web.Response:
        await self.need(request, "automod.manage")
        guild, db, sess = request["guild"], self.d.bot.db, request["session"]
        key = self._automod_key(request)
        body = await self.d._body(request)
        cfg = await db.get("antispam_config", guild.id)
        try:
            vals = automod.validate(key, body, cfg)
        except ValueError as exc:
            raise self.ApiError(400, str(exc))
        rules = await automod.get_rules(db, guild.id)
        old = rules.get(key)
        # Exempt roles / log channel must exist in THIS server (IDs already stored are left alone: a role may have been deleted since).
        for rid in set(vals["exempt_roles"]) - set(old["exempt_roles"] if old else []):
            if guild.get_role(rid) is None:
                raise self.ApiError(400, "One of the exempt roles was not found in this server.")
        for cid in set(vals["exempt_channels"]) - set(old["exempt_channels"] if old else []):
            if guild.get_channel(cid) is None:
                raise self.ApiError(400, "One of the exempt channels or categories was not found in this server.")
        if vals["log_channel_id"] and (old is None or old["log_channel_id"] != vals["log_channel_id"]):
            ch = guild.get_channel(vals["log_channel_id"])
            if not isinstance(ch, discord.TextChannel):
                raise self.ApiError(400, "The log channel was not found in this server (it must be a text channel).")
            perms = ch.permissions_for(guild.me)
            if not (perms.send_messages and perms.embed_links):
                raise self.ApiError(400, f"The bot can't send embeds in #{ch.name}. Give it Send Messages and Embed Links there first.")
        before = automod.effective_state(key, cfg, old)
        await automod.save_rule(db, guild.id, key, vals, sess["user_id"])
        after = automod.effective_state(key, cfg, (await automod.get_rules(db, guild.id)).get(key))
        keep = lambda e: {k: e[k] for k in ("enabled", "threshold", "points", "action", "exempt_roles", "exempt_channels", "log_channel_id")}
        await self._audit(request, "automod_change", reason=f"AutoMod rule: {automod.RULES[key]['label']}", previous={"rule": key, **keep(before)}, new={"rule": key, **keep(after)})
        return web.json_response(await self._automod_view(guild, request["tier"], await modperms.get_overrides(db, guild.id)))

    async def automod_rule_reset(self, request: web.Request) -> web.Response:
        await self.need(request, "automod.manage")
        guild, db = request["guild"], self.d.bot.db
        key = self._automod_key(request)
        cfg = await db.get("antispam_config", guild.id)
        old = (await automod.get_rules(db, guild.id)).get(key)
        if old is None:
            raise self.ApiError(409, "This rule already follows the server-wide settings.")
        before = automod.effective_state(key, cfg, old)
        await automod.reset_rule(db, guild.id, key)
        keep = lambda e: {k: e[k] for k in ("enabled", "threshold", "points", "action", "exempt_roles", "exempt_channels", "log_channel_id")}
        await self._audit(request, "automod_change", reason=f"AutoMod rule reset: {automod.RULES[key]['label']}",
                          previous={"rule": key, **keep(before)}, new={"rule": key, **keep(automod.effective_state(key, cfg, None))})
        return web.json_response(await self._automod_view(guild, request["tier"], await modperms.get_overrides(db, guild.id)))

    # ------------------------------------------------------------------ old join history import
    def _ji_target(self, guild, body: dict):
        """Validate the chosen channel + scan size. Raises ApiError with a plain-language reason."""
        raw = str(body.get("channel_id") or "").strip()
        if not raw.isdigit() or len(raw) > 22:
            raise self.ApiError(400, "Choose the channel that holds the join log.")
        ch = guild.get_channel(int(raw))
        if ch is None or not callable(getattr(ch, "history", None)):
            raise self.ApiError(400, "That channel was not found in this server (or it is not a text channel).")
        perms = ch.permissions_for(guild.me)
        missing = [n for n, ok in (("View Channel", perms.view_channel), ("Read Message History", perms.read_message_history)) if not ok]
        if missing:
            raise self.ApiError(400, f"The bot needs these permissions in #{ch.name}: {', '.join(missing)}.")
        limit = joinimport.clamp_limit(body.get("limit"))
        if limit is None:
            raise self.ApiError(400, f"limit must be a whole number from 1 to {joinimport.MAX_LIMIT}.")
        return ch, limit

    async def _ji_plan(self, request, body):
        guild, db = request["guild"], self.d.bot.db
        ch, limit = self._ji_target(guild, body)
        try:
            scanned = await joinimport.scan(ch, self.d.bot.user.id, limit)
        except discord.Forbidden:
            raise self.ApiError(400, f"Discord refused to let the bot read #{ch.name}.")
        except discord.HTTPException:
            raise self.ApiError(502, "Discord did not answer while reading the channel. Try again in a moment.")
        return ch, limit, await joinimport.plan(db, guild.id, scanned)

    async def joinimport_preview(self, request: web.Request) -> web.Response:
        await self.need(request, "members.import")
        body = await self.d._body(request)
        ch, limit, p = await self._ji_plan(request, body)
        out = {k: v for k, v in p.items() if k != "items"}
        out.update({"channel": {"id": str(ch.id), "name": ch.name}, "limit": limit,
                    "sample": [joinimport.public_item(e) for e in p["items"][:joinimport.SAMPLE]],
                    "sample_size": min(len(p["items"]), joinimport.SAMPLE)})
        return web.json_response(out)

    async def joinimport_run(self, request: web.Request) -> web.Response:
        await self.need(request, "members.import")
        body = await self.d._body(request)
        if body.get("confirm") is not True:
            raise self.ApiError(400, "This needs an explicit confirmation.")
        want = body.get("confirm_count")
        if isinstance(want, bool) or not isinstance(want, int):
            raise self.ApiError(400, "Run the preview first and send its count as confirm_count.")
        ch, limit, p = await self._ji_plan(request, body)
        if p["importable"] == 0:
            raise self.ApiError(409, "There is nothing new to import from that channel.")
        if p["importable"] != want:
            raise self.ApiError(409, f"The channel changed since the preview: {p['importable']} joins would be imported, not {want}. Preview again.")
        n = await joinimport.apply(self.d.bot.db, request["guild"].id, p, ch.id)
        await self._audit(request, "join_import", reason=f"Imported old join history from #{ch.name}",
                          new={"channel_id": str(ch.id), "imported": n, "scanned": p["scanned"], "by_confidence": p["by_confidence"]})
        return web.json_response({"ok": True, "imported": n, "scanned": p["scanned"], "by_confidence": p["by_confidence"]})

    # ------------------------------------------------------------------ appeals (phase 5)
    def _aid(self, request: web.Request) -> int:
        v = request.match_info.get("aid", "")
        if not v.isdigit() or not 0 < int(v) < 2 ** 31:
            raise self.ApiError(400, "Invalid appeal ID.")
        return int(v)

    def _appeal_out(self, guild, a: dict) -> dict:
        def nm(uid):
            m = guild.get_member(uid) if uid else None
            u = m or (self.d.bot.get_user(uid) if uid else None)
            return (getattr(u, "display_name", None) or getattr(u, "name", None)) if u else None
        out = {k: a[k] for k in ("id", "case_number", "reason", "status", "state", "state_label", "created_at",
                                 "reviewed_at", "review_note", "revert_note", "wf_updated") if k in a}
        for k in ("user_id", "reviewed_by", "assigned_to"):
            out[k] = str(a[k]) if a.get(k) else None
            out[k.replace("_id", "").replace("reviewed_by", "reviewer").replace("assigned_to", "assignee") + "_name"] = nm(a.get(k))
        if "events" in a:
            out["events"] = [{"id": e["id"], "kind": e["kind"], "from": e["from_state"], "to": e["to_state"], "note": e["note"],
                              "actor_id": str(e["actor_id"]) if e["actor_id"] else None, "actor_name": nm(e["actor_id"]),
                              "created_at": e["created_at"]} for e in a["events"]]
        return out

    async def appeals_list(self, request: web.Request) -> web.Response:
        await self.need(request, "appeals.view")
        guild, db, q = request["guild"], self.d.bot.db, request.query
        num = lambda k: int(q[k]) if q.get(k, "").isdigit() and int(q[k]) < 2 ** 63 else None
        state = q.get("state") if q.get("state") in memberreports.STATES else None
        res = await memberreports.list_appeals(db, guild.id, state=state, user_id=num("user"), case_number=num("case"),
                                               assigned_to=num("assignee"), page=num("page") or 1)
        cfg = await db.fetchone("SELECT enabled, window_days FROM appeal_config WHERE guild_id=?", (guild.id,))
        return web.json_response({"items": [self._appeal_out(guild, a) for a in res["items"]], "total": res["total"],
                                  "page": res["page"], "per_page": res["per_page"], "page_size": res["per_page"],
                                  "users": self.d._users(guild, [int(i["user_id"]) for i in res["items"]] + [int(i["assigned_to"]) for i in res["items"] if i.get("assigned_to")]),
                                  "counts": await memberreports.counts(db, guild.id),
                                  "states": [{"key": k, "label": memberreports.LABELS[k]} for k in memberreports.STATES],
                                  "appeals_enabled": bool(cfg and cfg["enabled"]) if cfg else False})

    async def _appeal_or_404(self, request: web.Request) -> dict:
        a = await memberreports.get(self.d.bot.db, request["guild"].id, self._aid(request))
        if not a:
            raise self.ApiError(404, "That appeal doesn't exist in this server.")
        return a

    async def appeal_get(self, request: web.Request) -> web.Response:
        tier = await self.need(request, "appeals.view")
        a = await self._appeal_or_404(request)
        out = self._appeal_out(request["guild"], a)
        case = await self.d.bot.db.fetchone("SELECT number, action, reason, moderator_id, created_at FROM cases WHERE guild_id=? AND number=?",
                                            (request["guild"].id, a["case_number"]))
        out["users"] = self.d._users(request["guild"], [i for i in (a["user_id"], a.get("assigned_to"), a.get("reviewed_by")) if i]
                                     + [e["actor_id"] for e in a["events"] if e["actor_id"]])
        out["can"] = {c: modperms.allowed(tier, c, await modperms.get_overrides(self.d.bot.db, request["guild"].id)) for c in ("reports.handle", "appeals.decide")}
        out["case"] = ({"number": case["number"], "action": case["action"], "reason": case["reason"],
                        "moderator_id": str(case["moderator_id"]), "created_at": case["created_at"]} if case else None)
        return web.json_response(out)

    async def _appeal_result(self, request, action: str, a_before: dict, res, err, note=None):
        if err:
            raise self.ApiError(404 if "doesn't exist" in err else 400, err)
        await self._audit(request, action, target_id=a_before["user_id"], case_number=a_before["case_number"], reason=note,
                          previous={"appeal": a_before["id"], "state": a_before["state"]},
                          new={"appeal": a_before["id"], "state": res["state"], "assignee": res.get("assigned_to")})
        return web.json_response({"ok": True, "appeal": self._appeal_out(request["guild"], res)})

    async def appeal_state(self, request: web.Request) -> web.Response:
        await self.need(request, "reports.handle")
        a, body = await self._appeal_or_404(request), await self.d._body(request)
        note = body.get("note")
        res, err = await memberreports.set_state(self.d.bot.db, request["guild"].id, a["id"], str(body.get("state") or ""),
                                                 request["session"]["user_id"], note)
        return await self._appeal_result(request, "report_handle", a, res, err, memberreports.clean_note(note))

    async def appeal_assign(self, request: web.Request) -> web.Response:
        await self.need(request, "reports.handle")
        a, body = await self._appeal_or_404(request), await self.d._body(request)
        raw = body.get("assignee")
        if raw in (None, "", 0):
            asg = None
        elif isinstance(raw, (str, int)) and str(raw).isdigit():
            asg = int(raw)
            if not request["guild"].get_member(asg):
                raise self.ApiError(400, "The reviewer must be a member of this server.")
        else:
            raise self.ApiError(400, "Invalid reviewer.")
        res, err = await memberreports.assign(self.d.bot.db, request["guild"].id, a["id"], request["session"]["user_id"], asg)
        return await self._appeal_result(request, "report_handle", a, res, err)

    async def appeal_note(self, request: web.Request) -> web.Response:
        await self.need(request, "reports.handle")
        a, body = await self._appeal_or_404(request), await self.d._body(request)
        res, err = await memberreports.add_note(self.d.bot.db, request["guild"].id, a["id"], request["session"]["user_id"], body.get("note"))
        return await self._appeal_result(request, "report_handle", a, res, err, memberreports.clean_note(body.get("note")))

    async def appeal_decide(self, request: web.Request) -> web.Response:
        """Accept / deny through the ORIGINAL `utils.appeals.decide` (also undoes the sanction on accept)."""
        await self.need(request, "appeals.decide")
        guild, sess, db = request["guild"], request["session"], self.d.bot.db
        a, body = await self._appeal_or_404(request), await self.d._body(request)
        if body.get("decision") not in ("accept", "deny"):
            raise self.ApiError(400, "Decision must be accept or deny.")
        if body.get("confirm") is not True:
            raise self.ApiError(400, "Confirmation required.")
        note = memberreports.clean_note(body.get("note"), True)
        if not note:
            raise self.ApiError(400, "A note explaining the decision is required.")
        block = memberreports.decision_block(a, sess["user_id"])
        if block:
            raise self.ApiError(409, block)
        reviewer = await modexec.resolve_actor(self.d.bot, guild, sess["user_id"])
        if reviewer is None:
            raise self.ApiError(403, "You need to be a member of this server to decide appeals.")
        accept = body["decision"] == "accept"
        res, err = await appeals_core.decide(self.d.bot, guild, reviewer, a["id"], accept, note)
        if err:
            raise self.ApiError(409, err)
        await memberreports.log_decision(db, guild.id, a["id"], sess["user_id"], accept, note)
        after = await memberreports.get(db, guild.id, a["id"])
        await self._audit(request, "appeal_decision", target_id=a["user_id"], case_number=a["case_number"], reason=note,
                          previous={"appeal": a["id"], "state": a["state"]},
                          new={"appeal": a["id"], "state": after["state"], "sanction_undone": res.get("revert_note")})
        return web.json_response({"ok": True, "appeal": self._appeal_out(guild, after), "revert_note": res.get("revert_note")})

    # ------------------------------------------------------------------ staff notes (phase 6b)
    def _nid(self, request: web.Request) -> int:
        v = request.match_info.get("nid", "")
        if not v.isdigit() or not 0 < int(v) < 2 ** 31:
            raise self.ApiError(400, "Invalid note ID.")
        return int(v)

    @staticmethod
    def _note_out(n: dict) -> dict:
        return {"id": n["id"], "user_id": str(n["user_id"]), "author_id": str(n["author_id"]), "content": n["content"],
                "created_at": n["created_at"], "edited_at": n.get("edited_at")}

    async def _note_caps(self, request) -> tuple[bool, bool]:
        ov = await modperms.get_overrides(self.d.bot.db, request["guild"].id)
        return modperms.allowed(request["tier"], "notes.write", ov), modperms.allowed(request["tier"], "notes.manage", ov)

    async def notes_list(self, request: web.Request) -> web.Response:
        await self.need(request, "notes.view")
        guild, q = request["guild"], request.query
        num = lambda k: int(q[k]) if q.get(k, "").isdigit() and len(q[k]) <= 19 else None
        rows, total = await staffnotes.list_notes(self.d.bot.db, guild.id, q=(q.get("q") or "").strip() or None,
                                                  user_id=num("user"), author_id=num("author"), page=self._qint(q, "page", 1, 1, 100000))
        write, manage = await self._note_caps(request)
        me = request["session"]["user_id"]
        items = [{**self._note_out(n), "mine": n["author_id"] == me} for n in rows]
        return web.json_response({"items": items, "total": total, "page_size": staffnotes.PER_PAGE, "max_note": staffnotes.MAX_NOTE,
                                  "users": self.d._users(guild, [n["user_id"] for n in rows] + [n["author_id"] for n in rows]),
                                  "can": {"write": write, "manage": manage}})

    async def _target_known(self, guild, uid: int) -> bool:
        if guild.get_member(uid) or self.d.bot.get_user(uid):
            return True
        db = self.d.bot.db
        return bool(await db.fetchval("SELECT 1 FROM cases WHERE guild_id=? AND user_id=? LIMIT 1", (guild.id, uid), 0)
                    or await db.fetchval("SELECT 1 FROM notes WHERE guild_id=? AND user_id=? LIMIT 1", (guild.id, uid), 0))

    async def note_add(self, request: web.Request) -> web.Response:
        await self.need(request, "notes.write")
        guild, sess, body = request["guild"], request["session"], await self.d._body(request)
        raw = body.get("user_id")
        if not (isinstance(raw, (str, int)) and not isinstance(raw, bool) and str(raw).isdigit() and 0 < int(raw) < 2 ** 63):
            raise self.ApiError(400, "Enter the member's numeric Discord ID.")
        uid = int(raw)
        if not await self._target_known(guild, uid):
            raise self.ApiError(400, "That member isn't in this server and has no record here.")
        n, err = await staffnotes.add(self.d.bot.db, guild.id, uid, sess["user_id"], body.get("content"))
        if err:
            raise self.ApiError(400, err)
        await self._audit(request, "note_change", target_id=uid, reason="Note added", new={"note": n["id"], "action": "add", "content": n["content"]})
        return web.json_response({"ok": True, "note": self._note_out(n)})

    async def _note_gate(self, request, n: dict) -> None:
        if n["author_id"] != request["session"]["user_id"]:
            await self.need(request, "notes.manage")

    async def note_edit(self, request: web.Request) -> web.Response:
        await self.need(request, "notes.write")
        guild, sess, body = request["guild"], request["session"], await self.d._body(request)
        cur = await staffnotes.get(self.d.bot.db, guild.id, self._nid(request))
        if not cur:
            raise self.ApiError(404, "That note doesn't exist in this server.")
        await self._note_gate(request, cur)
        new, old, err = await staffnotes.edit(self.d.bot.db, guild.id, cur["id"], sess["user_id"], body.get("content"), body.get("reason"))
        if err:
            raise self.ApiError(400, err)
        await self._audit(request, "note_change", target_id=cur["user_id"], reason=staffnotes.clean(body.get("reason"), staffnotes.MAX_REASON),
                          previous={"note": cur["id"], "content": old["content"]}, new={"note": cur["id"], "action": "edit", "content": new["content"]})
        return web.json_response({"ok": True, "note": self._note_out(new)})

    async def note_delete(self, request: web.Request) -> web.Response:
        await self.need(request, "notes.write")
        guild, sess, body = request["guild"], request["session"], await self.d._body(request)
        cur = await staffnotes.get(self.d.bot.db, guild.id, self._nid(request))
        if not cur:
            raise self.ApiError(404, "That note doesn't exist in this server.")
        await self._note_gate(request, cur)
        if body.get("confirm") is not True:
            raise self.ApiError(400, "Confirmation required.")
        old, err = await staffnotes.delete(self.d.bot.db, guild.id, cur["id"], sess["user_id"], body.get("reason"))
        if err:
            raise self.ApiError(400, err)
        await self._audit(request, "note_change", target_id=cur["user_id"], reason=staffnotes.clean(body.get("reason"), staffnotes.MAX_REASON),
                          previous={"note": cur["id"], "content": old["content"], "author_id": str(old["author_id"])}, new={"note": cur["id"], "action": "delete"})
        return web.json_response({"ok": True})

    async def note_history(self, request: web.Request) -> web.Response:
        await self.need(request, "notes.manage")
        rows = await staffnotes.history(self.d.bot.db, request["guild"].id, self._nid(request))
        return web.json_response({"items": [{**r, "editor_id": str(r["editor_id"])} for r in rows]})

    # ------------------------------------------------------------------ permissions
    async def need(self, request: web.Request, cap: str) -> str:
        tier = request.get("tier")
        overrides = await modperms.get_overrides(self.d.bot.db, request["guild"].id)
        if not modperms.allowed(tier, cap, overrides):
            raise self.ApiError(403, "Your staff level doesn't allow this.")
        return tier

    async def me(self, request: web.Request) -> web.Response:
        db = self.d.bot.db
        ov = await modperms.get_overrides(db, request["guild"].id)
        tier = request["tier"]
        return web.json_response({"tier": tier, "tier_label": modperms.TIER_LABELS.get(tier, tier), "user_id": str(request["session"]["user_id"]),
                                  "caps": modperms.capabilities(tier, ov)})

    # ------------------------------------------------------------------ Announcement Manager (Feature 3)
    def _aid_of(self, request: web.Request) -> int:
        v = request.match_info.get("aid", "")
        if not v.isdigit() or not 0 < int(v) < 2 ** 31:
            raise self.ApiError(400, "Invalid announcement ID.")
        return int(v)

    async def _ann_row(self, request: web.Request) -> dict:
        row = await announcements.get(self.d.bot.db, request["guild"].id, self._aid_of(request))
        if row is None:
            raise self.ApiError(404, "Announcement not found.")
        return row

    def _ann_out(self, guild, r: dict, tgts: list[dict] | None = None) -> dict:
        ch = guild.get_channel(r["channel_id"]) if r.get("channel_id") else None
        role = guild.get_role(r["role_id"]) if r.get("role_id") else None
        out = {k: r[k] for k in ("id", "title", "body", "color", "mention", "image_url", "status", "scheduled_at", "sent_at", "last_error", "created_at", "updated_at")}
        for k in ("channel_id", "role_id", "message_id", "created_by", "updated_by"):
            out[k] = str(r[k]) if r.get(k) else None
        out["channel_name"] = ch.name if ch else None
        out["role_name"] = role.name if role else None
        out["editable"] = r["status"] in announcements.EDITABLE
        # Stage 3: per-channel delivery. `channel_id`/`channel_name` stay (first channel) for old clients.
        view = announcements.view_targets(r, tgts or [])
        out["channel_ids"] = [str(t["channel_id"]) for t in view]
        out["targets"] = [{"channel_id": str(t["channel_id"]), "channel_name": (guild.get_channel(t["channel_id"]).name if guild.get_channel(t["channel_id"]) else None),
                           "status": t["status"], "message_id": str(t["message_id"]) if t.get("message_id") else None,
                           "error": t.get("error"), "sent_at": t.get("sent_at")} for t in view]
        out["delivery"] = {"total": len(view), "sent": sum(1 for t in view if t["status"] == "sent"), "failed": sum(1 for t in view if t["status"] == "failed")}
        return out

    async def _ann_full(self, guild, r: dict) -> dict:
        return self._ann_out(guild, r, await announcements.targets(self.d.bot.db, r["id"]))

    def _ann_options(self, guild) -> dict:
        me = guild.me
        chans = []
        for c in guild.text_channels:
            p = c.permissions_for(me)
            chans.append({"id": str(c.id), "name": c.name, "can_send": bool(p.view_channel and p.send_messages and p.embed_links), "can_mention_everyone": bool(p.mention_everyone)})
        roles = [{"id": str(r.id), "name": r.name, "mentionable": bool(getattr(r, "mentionable", False))} for r in guild.roles if not r.is_default() and not getattr(r, "managed", False)]
        return {"channels": chans, "roles": roles}

    async def _ann_caps(self, request: web.Request) -> dict:
        ov = await modperms.get_overrides(self.d.bot.db, request["guild"].id)
        t = request["tier"]
        return {"manage": modperms.allowed(t, "announcements.manage", ov), "everyone": modperms.allowed(t, "announcements.everyone", ov)}

    async def _ann_check_fields(self, request: web.Request, f: dict, *, allow_unchanged: dict | None = None) -> None:
        """Server-side rules on a cleaned field set: broad mentions need their own capability; channel and role must exist here."""
        guild = request["guild"]
        if announcements.uses_broad_mention(f["mention"]) and not (await self._ann_caps(request))["everyone"]:
            raise self.ApiError(403, "Your staff level can't use @everyone or @here in announcements.")
        known = set(allow_unchanged.get("channel_ids") or []) if allow_unchanged else set()
        for cid in f.get("channel_ids") or ([f["channel_id"]] if f["channel_id"] else []):
            if cid not in known and not any(c.id == cid for c in guild.text_channels):
                raise self.ApiError(400, "That text channel doesn't exist in this server.")
        if f["role_id"] and (allow_unchanged is None or allow_unchanged.get("role_id") != f["role_id"]):
            r = guild.get_role(f["role_id"])
            if r is None or r.is_default() or getattr(r, "managed", False):
                raise self.ApiError(400, "That role can't be mentioned (it doesn't exist here, is @everyone, or is managed by a bot).")

    @staticmethod
    def _ann_snap(r: dict) -> dict:
        return {"id": r["id"], "title": r["title"], "channel_id": str(r["channel_id"]) if r.get("channel_id") else None,
                "channel_ids": [str(c) for c in (r.get("channel_ids") or ([r["channel_id"]] if r.get("channel_id") else []))],
                "mention": r["mention"], "status": r["status"], "scheduled_at": r.get("scheduled_at")}

    async def _ann_snapx(self, r: dict) -> dict:
        r = dict(r)
        r["channel_ids"] = await announcements.channel_ids_of(self.d.bot.db, r)
        return self._ann_snap(r)

    async def ann_list(self, request: web.Request) -> web.Response:
        await self.need(request, "announcements.view")
        guild, db, q = request["guild"], self.d.bot.db, request.query
        status = q.get("status") or None
        if status and status not in announcements.STATUSES:
            raise self.ApiError(400, "Unknown status.")
        rows, total = await announcements.list_(db, guild.id, status, self._qint(q, "page", 1, 1, 100000))
        caps = await self._ann_caps(request)
        tmap = await announcements.targets_for(db, [r["id"] for r in rows])
        out = {"items": [self._ann_out(guild, r, tmap.get(r["id"])) for r in rows], "total": total, "page_size": announcements.PER_PAGE,
               "counts": await announcements.counts(db, guild.id), "can": caps,
               "limits": {"title": announcements.TITLE_MAX, "body": announcements.BODY_MAX, "scheduled": announcements.MAX_SCHEDULED,
                              "channels": announcements.MAX_CHANNELS}}
        if caps["manage"]:
            out["options"] = self._ann_options(guild)
        out["users"] = self.d._users(guild, [r["created_by"] for r in rows])
        return web.json_response(out)

    async def ann_get(self, request: web.Request) -> web.Response:
        await self.need(request, "announcements.view")
        return web.json_response(await self._ann_full(request["guild"], await self._ann_row(request)))

    async def ann_create(self, request: web.Request) -> web.Response:
        await self.need(request, "announcements.manage")
        guild, db, sess = request["guild"], self.d.bot.db, request["session"]
        try:
            f = announcements.clean(await self.d._body(request))
        except ValueError as exc:
            raise self.ApiError(400, str(exc))
        await self._ann_check_fields(request, f)
        try:
            aid = await announcements.create(db, guild.id, sess["user_id"], f)
        except ValueError as exc:
            raise self.ApiError(409, str(exc))
        row = await announcements.get(db, guild.id, aid)
        await self._audit(request, "announcement_change", reason="Announcement created", new=await self._ann_snapx(row))
        return web.json_response(await self._ann_full(guild, row), status=201)

    async def ann_edit(self, request: web.Request) -> web.Response:
        await self.need(request, "announcements.manage")
        guild, db, sess = request["guild"], self.d.bot.db, request["session"]
        cur = await self._ann_row(request)
        if cur["status"] not in announcements.EDITABLE:
            raise self.ApiError(409, "A sent or sending announcement can't be edited.")
        cur["channel_ids"] = await announcements.channel_ids_of(db, cur)
        try:
            f = announcements.clean(await self.d._body(request), cur)
        except ValueError as exc:
            raise self.ApiError(400, str(exc))
        await self._ann_check_fields(request, f, allow_unchanged=cur)
        try:
            updated = await announcements.update(db, guild.id, cur["id"], sess["user_id"], f)
        except ValueError as exc:
            raise self.ApiError(409, str(exc))
        if not updated:
            raise self.ApiError(409, "It was sent or changed while you were editing. Reload it.")
        row = await announcements.get(db, guild.id, cur["id"])
        await self._audit(request, "announcement_change", reason="Announcement edited", previous=await self._ann_snapx(cur), new=await self._ann_snapx(row))
        return web.json_response(await self._ann_full(guild, row))

    async def _ann_ready(self, request: web.Request, row: dict) -> None:
        """Common checks before scheduling or sending: a broad mention needs its capability, and Discord must accept the post."""
        if announcements.uses_broad_mention(row["mention"]) and not (await self._ann_caps(request))["everyone"]:
            raise self.ApiError(403, "Your staff level can't send an announcement with @everyone or @here.")
        chans = await announcements.channel_ids_of(self.d.bot.db, row)
        sent = {t["channel_id"] for t in await announcements.targets(self.d.bot.db, row["id"]) if t["status"] == "sent"}
        todo = [c for c in chans if c not in sent]
        problems = announcements.target_problems(request["guild"], row, todo) if (todo or not sent) else []
        if problems:
            raise self.ApiError(400, problems[0] if len(problems) == 1 else f"{len(problems)} channels can't be posted in. " + " ".join(problems[:3]))

    async def ann_schedule(self, request: web.Request) -> web.Response:
        await self.need(request, "announcements.manage")
        guild, db, sess = request["guild"], self.d.bot.db, request["session"]
        row = await self._ann_row(request)
        body = await self.d._body(request)
        try:
            ts = announcements.check_when(body.get("scheduled_at"))
        except ValueError as exc:
            raise self.ApiError(400, str(exc))
        await self._ann_ready(request, row)
        why = await announcements.schedule(db, guild.id, row["id"], sess["user_id"], ts)
        if why:
            raise self.ApiError(409, why)
        new = await announcements.get(db, guild.id, row["id"])
        await self._audit(request, "announcement_change", reason="Announcement scheduled", previous=await self._ann_snapx(row), new=await self._ann_snapx(new))
        return web.json_response(await self._ann_full(guild, new))

    async def ann_unschedule(self, request: web.Request) -> web.Response:
        await self.need(request, "announcements.manage")
        guild, db, sess = request["guild"], self.d.bot.db, request["session"]
        row = await self._ann_row(request)
        if not await announcements.unschedule(db, guild.id, row["id"], sess["user_id"]):
            raise self.ApiError(409, "It isn't scheduled any more (it may already be sending).")
        new = await announcements.get(db, guild.id, row["id"])
        await self._audit(request, "announcement_change", reason="Schedule cancelled", previous=await self._ann_snapx(row), new=await self._ann_snapx(new))
        return web.json_response(await self._ann_full(guild, new))

    async def ann_send(self, request: web.Request) -> web.Response:
        await self.need(request, "announcements.manage")
        guild, db = request["guild"], self.d.bot.db
        row = await self._ann_row(request)
        if (await self.d._body(request)).get("confirm") is not True:
            raise self.ApiError(400, "Sending needs an explicit confirmation.")
        if row["status"] not in ("draft", "scheduled", "failed"):
            raise self.ApiError(409, "This announcement was already sent or is being sent.")
        await self._ann_ready(request, row)
        claimed = await announcements.claim(db, guild.id, row["id"])
        if claimed is None:
            raise self.ApiError(409, "Someone else is sending this announcement right now.")
        ok, err, mid = await announcements.deliver(self.d.bot, claimed)
        await announcements.finish(db, claimed, ok, message_id=mid, error=err)
        new = await announcements.get(db, guild.id, row["id"])
        await self._audit(request, "announcement_change", reason="Announcement sent now" if ok else f"Announcement failed: {err}"[:300],
                          previous=await self._ann_snapx(row), new=await self._ann_snapx(new))
        if not ok:
            raise self.ApiError(502, err or "Discord did not accept the message.")
        return web.json_response(await self._ann_full(guild, new))

    async def ann_delete(self, request: web.Request) -> web.Response:
        await self.need(request, "announcements.manage")
        guild, db = request["guild"], self.d.bot.db
        row = await self._ann_row(request)
        if (await self.d._body(request)).get("confirm") is not True:
            raise self.ApiError(400, "Deleting needs an explicit confirmation.")
        why = await announcements.delete(db, guild.id, row["id"])
        if why:
            raise self.ApiError(409, why)
        await self._audit(request, "announcement_change", reason="Announcement deleted (the Discord message, if any, is not touched)", previous=await self._ann_snapx(row))
        return web.json_response({"ok": True})

    # ------------------------------------------------------------------ Self-Service role panels editor (Feature 1 gap)
    async def _pn_row(self, request: web.Request) -> dict:
        try:
            pid = int(request.match_info.get("pid", ""))
        except (TypeError, ValueError):
            raise self.ApiError(404, "Panel not found.")
        row = await rolepanels.get(self.d.bot.db, request["guild"].id, pid)
        if row is None:
            raise self.ApiError(404, "Panel not found.")
        return row

    async def _pn_can_manage(self, request: web.Request) -> bool:
        ov = await modperms.get_overrides(self.d.bot.db, request["guild"].id)
        return modperms.allowed(request["tier"], "panels.manage", ov)

    async def _pn_picker(self, guild) -> dict:
        """Channels and roles for the editor. Roles carry the reason they can't be offered, so the UI can grey them out."""
        bot = self.d.bot
        protected = await selfservice._protected_ids(bot, guild)
        roles = []
        for r in guild.roles:
            if r.is_default():
                continue
            roles.append({"id": str(r.id), "name": r.name, "problem": await selfservice.role_block_reason(bot, guild, r, protected=protected)})
        me = guild.me
        chans = []
        for c in guild.text_channels:
            p = c.permissions_for(me)
            chans.append({"id": str(c.id), "name": c.name, "can_send": bool(p.view_channel and p.send_messages and p.embed_links)})
        return {"channels": chans, "roles": roles}

    async def pn_list(self, request: web.Request) -> web.Response:
        await self.need(request, "panels.view")
        guild, db = request["guild"], self.d.bot.db
        rows = await db.fetchall("SELECT * FROM role_menus WHERE guild_id=? ORDER BY id", (guild.id,))
        can = await self._pn_can_manage(request)
        out = {"items": [await rolepanels.describe(self.d.bot, guild, r) for r in rows], "can": {"manage": can},
               "limits": {"panels": rolepanels.MAX_PANELS, "options": rolepanels.MAX_OPTIONS, "title": rolepanels.TITLE_MAX,
                          "description": rolepanels.DESC_MAX, "label": rolepanels.LABEL_MAX}}
        if can:
            out["picker"] = await self._pn_picker(guild)
        return web.json_response(out)

    async def _ob_view(self, request: web.Request) -> dict:
        guild = request["guild"]
        ov = await modperms.get_overrides(self.d.bot.db, guild.id)
        out = await onboarding.describe(self.d.bot, guild)
        out["can"] = {"manage": modperms.allowed(request["tier"], "onboarding.manage", ov)}
        if out["can"]["manage"]:
            out["picker"] = await onboarding.picker(self.d.bot, guild)
        return out

    async def onboarding_get(self, request: web.Request) -> web.Response:
        """Member Management 4A: READ the onboarding roles (join, after verification). No writes."""
        await self.need(request, "onboarding.view")
        return web.json_response(await self._ob_view(request))

    async def onboarding_put(self, request: web.Request) -> web.Response:
        """Member Management 4A: change the onboarding role lists. Needs onboarding.manage (admin, locked); every role is checked server-side; audited."""
        await self.need(request, "onboarding.manage")
        body = await self.d._body(request)
        try:
            before, after = await onboarding.save(self.d.bot, request["guild"], body)
        except onboarding.OnboardingError as exc:
            raise self.ApiError(400, str(exc))
        if before != after:                                                      # saving the same lists again is not a change: nothing to audit
            await self._audit(request, "onboarding_change", reason="Onboarding roles changed", previous=before, new=after)
        return web.json_response(await self._ob_view(request))

    # ------------------------------------------------------------------ Automations (Feature 6, stage 6B)
    @staticmethod
    def _au_ids(defn: dict) -> dict:
        """Discord ids go out as STRINGS (JS can't hold 64-bit ints)."""
        d = {"version": defn.get("version"), "name": defn.get("name"), "trigger": dict(defn["trigger"]),
             "conditions": [dict(c) for c in defn.get("conditions", [])], "actions": [dict(a) for a in defn["actions"]]}
        for part in [d["trigger"], *d["conditions"], *d["actions"]]:
            for k in ("role_id", "channel_id"):
                if part.get(k) is not None:
                    part[k] = str(part[k])
        return d

    def _au_item(self, r: dict) -> dict:
        return {"id": r["id"], "name": r["name"], "enabled": bool(r["enabled"]), "definition": self._au_ids(r["definition"]),
                "consecutive_failures": r["consecutive_failures"], "disabled_reason": r["disabled_reason"],
                "created_by": str(r["created_by"]) if r["created_by"] else None, "created_at": r["created_at"], "updated_at": r["updated_at"]}

    def _au_rule_id(self, request: web.Request) -> int:
        try:
            return int(request.match_info["id"])
        except (KeyError, ValueError):
            raise self.ApiError(404, "That automation doesn't exist.")

    async def _au_one(self, request: web.Request, rid: int) -> dict:
        for r in await automation.list_rules(self.d.bot.db, request["guild"].id):
            if r["id"] == rid:
                return r
        raise self.ApiError(404, "That automation doesn't exist.")

    async def _au_picker(self, guild) -> dict:
        """Feature 6 / 6C: roles + channels for the builder (only sent to people who can manage rules). `problem` = why an ACTION may not use the role
        (same rule the server applies on save / enable); `can_send` = the bot can view and send there (what check_references needs)."""
        bot = self.d.bot
        protected = await selfservice._protected_ids(bot, guild)
        roles = [{"id": str(r.id), "name": r.name, "problem": await selfservice.role_block_reason(bot, guild, r, protected=protected)}
                 for r in guild.roles if not r.is_default()]
        chans = []
        for c in guild.text_channels:
            p = c.permissions_for(guild.me)
            chans.append({"id": str(c.id), "name": c.name, "can_send": bool(p.view_channel and p.send_messages)})
        return {"roles": roles, "channels": chans}

    async def automations_list(self, request: web.Request) -> web.Response:
        """Feature 6 / 6B: READ rules + the vocabulary. Needs automations.view."""
        await self.need(request, "automations.view")
        ov = await modperms.get_overrides(self.d.bot.db, request["guild"].id)
        rules = await automation.list_rules(self.d.bot.db, request["guild"].id)
        can_manage = modperms.allowed(request["tier"], "automations.manage", ov)
        extra = {"picker": await self._au_picker(request["guild"])} if can_manage else {}
        guild, names = request["guild"], {"roles": {}, "channels": {}}          # names of what the rules point at, so view-only staff can read a rule
        for r in rules:
            for part in [r["definition"]["trigger"], *r["definition"].get("conditions", []), *r["definition"]["actions"]]:
                if part.get("role_id") is not None and guild.get_role(part["role_id"]) is not None:
                    names["roles"][str(part["role_id"])] = guild.get_role(part["role_id"]).name
                if part.get("channel_id") is not None and guild.get_channel(part["channel_id"]) is not None:
                    names["channels"][str(part["channel_id"])] = guild.get_channel(part["channel_id"]).name
        return web.json_response({**extra, "names": names, "items": [self._au_item(r) for r in rules],
                                  "vocabulary": {"triggers": list(automation.TRIGGERS), "conditions": list(automation.CONDITIONS), "actions": list(automation.ACTIONS)},
                                  "limits": {"max_rules": automation.MAX_RULES, "max_actions": automation.MAX_ACTIONS, "max_conditions": automation.MAX_CONDITIONS,
                                             "max_text": automation.MAX_TEXT, "max_note": automation.MAX_NOTE, "max_name": automation.MAX_NAME, "rule_per_hour": automation.RULE_PER_HOUR, "guild_per_minute": automation.GUILD_PER_MINUTE,
                                             "auto_disable_after": automation.AUTO_DISABLE_AFTER},
                                  "can": {"manage": can_manage}})

    async def _au_save(self, request: web.Request, rule_id: int | None) -> web.Response:
        await self.need(request, "automations.manage")
        body = await self.d._body(request)
        guild, bot = request["guild"], self.d.bot
        try:
            clean = automation.validate(body)
            problem = await automation_exec.check_references(bot, guild, clean)
            if problem:
                raise automation.RuleError(problem)
            before = (await self._au_one(request, rule_id))["definition"] if rule_id else None
            rid = await automation.save_rule(bot.db, guild.id, clean, request["session"]["user_id"], rule_id=rule_id)
        except automation.RuleError as exc:
            raise self.ApiError(400, str(exc))
        await self._audit(request, "automation_change", reason="Automation " + ("edited" if rule_id else "created"),
                          previous=({"id": rid, "name": before["name"]} if before else None), new={"id": rid, "name": clean["name"], "trigger": clean["trigger"]["type"], "actions": [a["type"] for a in clean["actions"]], "enabled": False})
        return web.json_response(self._au_item(await self._au_one(request, rid)), status=200 if rule_id else 201)

    async def automations_create(self, request: web.Request) -> web.Response:
        return await self._au_save(request, None)

    async def automations_update(self, request: web.Request) -> web.Response:
        return await self._au_save(request, self._au_rule_id(request))

    async def automations_enable(self, request: web.Request) -> web.Response:
        await self.need(request, "automations.manage")
        rid = self._au_rule_id(request); rule = await self._au_one(request, rid)
        guild, bot = request["guild"], self.d.bot
        try:
            problem = await automation_exec.check_references(bot, guild, automation.validate(rule["definition"]))
            if problem:
                raise automation.RuleError(problem)
            await automation.set_enabled(bot.db, guild.id, rid, True)
        except automation.RuleError as exc:
            raise self.ApiError(400, str(exc))
        await self._audit(request, "automation_change", reason="Automation turned on", new={"id": rid, "name": rule["name"], "enabled": True},
                          previous={"id": rid, "name": rule["name"], "enabled": bool(rule["enabled"])})
        return web.json_response(self._au_item(await self._au_one(request, rid)))

    async def automations_disable(self, request: web.Request) -> web.Response:
        await self.need(request, "automations.manage")
        rid = self._au_rule_id(request); rule = await self._au_one(request, rid)
        await automation.set_enabled(self.d.bot.db, request["guild"].id, rid, False)
        await self._audit(request, "automation_change", reason="Automation turned off", new={"id": rid, "name": rule["name"], "enabled": False},
                          previous={"id": rid, "name": rule["name"], "enabled": bool(rule["enabled"])})
        return web.json_response(self._au_item(await self._au_one(request, rid)))

    async def automations_delete(self, request: web.Request) -> web.Response:
        await self.need(request, "automations.manage")
        rid = self._au_rule_id(request); rule = await self._au_one(request, rid)
        await automation.delete_rule(self.d.bot.db, request["guild"].id, rid)
        await self._audit(request, "automation_change", reason="Automation deleted", previous={"id": rid, "name": rule["name"], "enabled": bool(rule["enabled"])})
        return web.json_response({"ok": True})

    async def automations_preview(self, request: web.Request) -> web.Response:
        """READ-ONLY dry run of a rule (a body, saved or not) over the last days of stored events. Nothing is written or sent."""
        await self.need(request, "automations.view")
        body = await self.d._body(request)
        guild = request["guild"]
        days = body.pop("preview_days", 7) if isinstance(body, dict) else 7
        def roles_of(uid: int):
            m = guild.get_member(uid)
            return {r.id for r in m.roles} if m else None
        try:
            clean = automation.validate(body)
            p = await automation.preview(self.d.bot.db, guild.id, clean, days=days if isinstance(days, int) else 7, roles_of=roles_of)
        except automation.RuleError as exc:
            raise self.ApiError(400, str(exc))
        p["rule"] = self._au_ids(p["rule"])
        p["events"] = [{**e, "user_id": str(e["user_id"])} for e in p["events"]]
        problem = await automation_exec.check_references(self.d.bot, guild, clean)
        p["reference_problem"] = problem                                   # shown so the author can fix it BEFORE saving
        return web.json_response(p)

    async def automations_runs(self, request: web.Request) -> web.Response:
        """Feature 6 / 6D: READ-ONLY run history (needs automations.view). Filters: rule, status (ok|failed|rate_limited), page.
        Also returns every rule's health (`rules`), member names for the page, and 24 h counts. No message text is stored in runs."""
        await self.need(request, "automations.view")
        q = request.query
        try:
            page = int(q.get("page", 1))
            rule = int(q["rule"]) if q.get("rule") else None
        except ValueError:
            raise self.ApiError(400, "Bad page or rule.")
        if page < 1 or page > 100000 or (rule is not None and rule < 1):
            raise self.ApiError(400, "Bad page or rule.")
        status = (q.get("status") or "").strip()
        if status and status not in ("ok", "failed", "rate_limited"):
            raise self.ApiError(400, "Unknown status filter.")
        db, guild, size = self.d.bot.db, request["guild"], 25
        gid = guild.id
        where, params = "guild_id=?", [gid]
        if rule:
            where += " AND automation_id=?"; params.append(rule)
        if status:
            where += " AND status=?"; params.append(status)
        total = await db.fetchval(f"SELECT COUNT(*) FROM automation_runs WHERE {where}", tuple(params), 0)
        rows = await db.fetchall(f"SELECT id,automation_id,user_id,trigger,status,detail,created_at FROM automation_runs WHERE {where} ORDER BY id DESC LIMIT ? OFFSET ?", (*params, size, (page - 1) * size))
        names = {}
        for r in rows:
            uid = r["user_id"]
            r["user_id"] = str(uid) if uid else None
            m = guild.get_member(uid) if uid else None
            if m is not None:
                names[str(uid)] = getattr(m, "display_name", None) or getattr(m, "name", None) or str(uid)
        since = int(time.time()) - 86400
        counts = {"ok": 0, "failed": 0, "rate_limited": 0}
        for c in await db.fetchall("SELECT status, COUNT(*) AS n FROM automation_runs WHERE guild_id=? AND created_at>? GROUP BY status", (gid, since)):
            if c["status"] in counts:
                counts[c["status"]] = c["n"]
        rules = [{"id": r["id"], "name": r["name"], "enabled": bool(r["enabled"]), "consecutive_failures": r["consecutive_failures"], "disabled_reason": r["disabled_reason"]}
                 for r in await automation.list_rules(db, gid)]
        return web.json_response({"items": rows, "total": total, "page": page, "page_size": size, "names": names, "counts_24h": counts, "rules": rules,
                                  "auto_disable_after": automation.AUTO_DISABLE_AFTER})

    async def onboarding_progress(self, request: web.Request) -> web.Response:
        """Member Management 4C: READ-ONLY onboarding progress of the members in the server now (derived from live roles; nothing stored)."""
        await self.need(request, "onboarding.view")
        q = request.query
        flt = (q.get("filter") or "incomplete").strip()
        try:
            page = int(q.get("page") or 1)
        except ValueError:
            raise self.ApiError(400, "Invalid page.")
        if page < 1 or page > 100000:
            raise self.ApiError(400, "Invalid page.")
        try:
            return web.json_response(await onboarding.progress_overview(self.d.bot, request["guild"], flt, page, int(time.time())))
        except onboarding.OnboardingError as exc:
            raise self.ApiError(400, str(exc))

    async def roles_overview(self, request: web.Request) -> web.Response:
        """Role Management Center 5A: READ-ONLY roles + risk audit (no writes, nothing to audit-log)."""
        await self.need(request, "roles.view")
        return web.json_response(await roleaudit.build(self.d.bot, request["guild"]))

    async def temp_roles_list(self, request: web.Request) -> web.Response:
        """Role Management Center 5E-b: READ-ONLY list of pending temporary roles."""
        await self.need(request, "roles.view")
        return web.json_response(await temproles.list_active(self.d.bot, request["guild"]))

    async def temp_roles_cancel(self, request: web.Request) -> web.Response:
        """Role Management Center 5E-b: cancel ONE timer (the role stays on the member). Needs actions.high; audited."""
        await self.need(request, "actions.high")
        try:
            tid = int(request.match_info["tid"])
        except (KeyError, ValueError):
            raise self.ApiError(404, "Timer not found.")
        await self.d._body(request)
        sess = request["session"]
        row = await temproles.cancel_timer(self.d.bot, request["guild"], tid, sess["user_id"], sess.get("name"))
        if row is None:
            raise self.ApiError(404, "Timer not found.")
        return web.json_response({"ok": True, "id": tid})

    async def roles_members(self, request: web.Request) -> web.Response:
        """Role Management Center 5C-lite: READ-ONLY list of who holds one role (bot cache). No writes, nothing to audit-log."""
        await self.need(request, "roles.view")
        try:
            rid = int(request.match_info.get("rid", ""))
        except (TypeError, ValueError):
            raise self.ApiError(404, "Role not found.")
        try:
            page = int(request.query.get("page", "1"))
        except (TypeError, ValueError):
            raise self.ApiError(400, "Bad page number.")
        try:
            out = roleaudit.members_of(request["guild"], rid, request.query.get("q", ""), page)
        except LookupError as exc:
            raise self.ApiError(404, str(exc))
        except ValueError as exc:
            raise self.ApiError(400, str(exc))
        return web.json_response(out)

    async def pn_get(self, request: web.Request) -> web.Response:
        await self.need(request, "panels.view")
        return web.json_response(await rolepanels.describe(self.d.bot, request["guild"], await self._pn_row(request)))

    async def _pn_save(self, request: web.Request, cur: dict | None) -> tuple[int, dict]:
        guild, db = request["guild"], self.d.bot.db
        try:
            f = rolepanels.clean(await self.d._body(request), cur)
            if f["options"] is not None:
                have = {o["role_id"] for o in await rolepanels.options_of(db, cur["id"])} if cur else set()
                await rolepanels.check_options(self.d.bot, guild, f["options"], have)
        except ValueError as exc:
            raise self.ApiError(400, str(exc))
        names = {r.id: r.name for r in guild.roles}
        if cur is None:
            try:
                pid = await rolepanels.create(db, guild.id, f, names)
            except ValueError as exc:
                raise self.ApiError(409, str(exc))
        else:
            pid = cur["id"]
            await rolepanels.update(db, guild.id, pid, f, names)
        return pid, f

    async def pn_create(self, request: web.Request) -> web.Response:
        await self.need(request, "panels.manage")
        pid, _ = await self._pn_save(request, None)
        row = await rolepanels.get(self.d.bot.db, request["guild"].id, pid)
        await self._audit(request, "panel_change", reason="Role panel created", new=rolepanels.snap(row, await rolepanels.options_of(self.d.bot.db, pid)))
        return web.json_response(await rolepanels.describe(self.d.bot, request["guild"], row), status=201)

    async def pn_edit(self, request: web.Request) -> web.Response:
        await self.need(request, "panels.manage")
        cur = await self._pn_row(request)
        db = self.d.bot.db
        before = rolepanels.snap(cur, await rolepanels.options_of(db, cur["id"]))
        await self._pn_save(request, cur)
        row = await rolepanels.get(db, request["guild"].id, cur["id"])
        await self._audit(request, "panel_change", reason="Role panel edited (a published message is only updated when you publish again)",
                          previous=before, new=rolepanels.snap(row, await rolepanels.options_of(db, cur["id"])))
        return web.json_response(await rolepanels.describe(self.d.bot, request["guild"], row))

    def _pn_cog(self):
        cog = self.d.bot.get_cog("Roles")
        if cog is None or not hasattr(cog, "publish_menu"):
            raise self.ApiError(503, "The role menu module isn't loaded, so panels can't be published right now.")
        return cog

    async def pn_publish(self, request: web.Request) -> web.Response:
        await self.need(request, "panels.manage")
        guild, db = request["guild"], self.d.bot.db
        row = await self._pn_row(request)
        body = await self.d._body(request)
        if body.get("confirm") is not True:
            raise self.ApiError(400, "Publishing needs an explicit confirmation.")
        d = await rolepanels.describe(self.d.bot, guild, row)
        if not d["options"]:
            raise self.ApiError(400, "Add at least one role before publishing.")
        bad = [o for o in d["options"] if not o["usable"]]
        if bad:
            raise self.ApiError(400, "Remove or fix these roles first: " + ", ".join(f"{o['role_name'] or o['role_id']} ({o['problem']})" for o in bad[:5]))
        try:
            cid = int(str(body.get("channel_id") if body.get("channel_id") is not None else row.get("channel_id") or ""))
        except (TypeError, ValueError):
            raise self.ApiError(400, "Pick a channel to publish in.")
        chan = next((c for c in guild.text_channels if c.id == cid), None)
        if chan is None:
            raise self.ApiError(400, "That text channel doesn't exist in this server.")
        p = chan.permissions_for(guild.me)
        if not (p.view_channel and p.send_messages and p.embed_links):
            raise self.ApiError(400, "The bot can't send embeds in that channel.")
        cog = self._pn_cog()
        before = rolepanels.snap(row, await rolepanels.options_of(db, row["id"]))
        try:
            await cog.publish_menu(guild, row["id"], chan)
        except discord.Forbidden:
            raise self.ApiError(502, "Discord refused: the bot lacks permission in that channel.")
        except discord.HTTPException:
            raise self.ApiError(502, "Discord refused the post. Try again in a moment.")
        new = await rolepanels.get(db, guild.id, row["id"])
        await self._audit(request, "panel_change", reason="Role panel published", previous=before, new=rolepanels.snap(new, await rolepanels.options_of(db, row["id"])))
        return web.json_response(await rolepanels.describe(self.d.bot, guild, new))

    async def pn_unpublish(self, request: web.Request) -> web.Response:
        await self.need(request, "panels.manage")
        guild, db = request["guild"], self.d.bot.db
        row = await self._pn_row(request)
        if not (row.get("channel_id") and row.get("message_id")):
            raise self.ApiError(409, "This panel isn't published.")
        gone = await self._pn_cog().unpublish_menu(guild, row["id"])
        new = await rolepanels.get(db, guild.id, row["id"])
        await self._audit(request, "panel_change", reason="Role panel unpublished" + ("" if gone else " (Discord kept the old message; delete it by hand)"),
                          previous=rolepanels.snap(row), new=rolepanels.snap(new))
        out = await rolepanels.describe(self.d.bot, guild, new)
        out["message_removed"] = gone
        return web.json_response(out)

    async def pn_delete(self, request: web.Request) -> web.Response:
        await self.need(request, "panels.manage")
        guild, db = request["guild"], self.d.bot.db
        row = await self._pn_row(request)
        if (await self.d._body(request)).get("confirm") is not True:
            raise self.ApiError(400, "Deleting needs an explicit confirmation.")
        before = rolepanels.snap(row, await rolepanels.options_of(db, row["id"]))
        gone = True
        if row.get("channel_id") and row.get("message_id"):
            gone = await self._pn_cog().unpublish_menu(guild, row["id"])
        await rolepanels.delete(db, guild.id, row["id"])
        await self._audit(request, "panel_change", reason="Role panel deleted" + ("" if gone else " (Discord kept the old message; delete it by hand)"), previous=before)
        return web.json_response({"ok": True, "message_removed": gone})

    # ------------------------------------------------------------------ Server Activity Feed (Feature 2)
    def _names(self, guild, items: list[dict]) -> dict:
        """Display names for the ids the page shows (members, channels, roles); missing = absent, never invented."""
        users, chans, roles = {}, {}, {}
        for it in items:
            for key in ("user_id", "actor_id"):
                uid = it.get(key)
                if uid and uid not in users:
                    m = guild.get_member(int(uid))
                    users[uid] = m.display_name if m else None
            d = it.get("data") or {}
            cids = [it["ref"]] if it["category"] == "voice" and it.get("ref") else []
            cids += [d["from"]] if isinstance(d, dict) and isinstance(d.get("from"), int) else []
            if it["category"] == "messages" and it.get("ref"):
                cids.append(it["ref"])
            for cid in cids:
                if str(cid) not in chans:
                    c = guild.get_channel(int(cid))
                    chans[str(cid)] = c.name if c else None
        return {"users": users, "channels": chans, "roles": roles}

    async def activity_list(self, request: web.Request) -> web.Response:
        await self.need(request, "activity.view")
        q = request.query
        cats, err = activityfeed.parse_categories(q.get("categories"))
        if err:
            raise self.ApiError(400, err)
        before, e1 = activityfeed.parse_cursor(q.get("before"))
        after, e2 = activityfeed.parse_cursor(q.get("after"))
        if e1 or e2 or (before and after):
            raise self.ApiError(400, e1 or e2 or "Use either before or after.")
        user = None
        if q.get("user"):
            try:
                user = int(q["user"])
            except ValueError:
                raise self.ApiError(400, "Member ID must be a number.")
            if user <= 0 or user > 2**63 - 1:
                raise self.ApiError(400, "Member ID must be a number.")
        limit = self._qint(q, "limit", 50, 1, 100)
        data = await activityfeed.query(self.d.bot.db, request["guild"].id, categories=cats, user_id=user,
                                        before=before, after=after, limit=limit)
        data.update(self._names(request["guild"], data["items"]))
        data["category_labels"] = activityfeed.CATEGORY_LABELS
        # Stage 4: message text only for staff who may also search recorded messages (stricter than activity.view)
        overrides = await modperms.get_overrides(self.d.bot.db, request["guild"].id)
        data["can_message_text"] = modperms.allowed(request.get("tier"), "messages.view", overrides)
        if data["can_message_text"]:
            await activityfeed.attach_messages(self.d.bot.db, request["guild"].id, data["items"])
        return web.json_response(data)

    async def activity_summary(self, request: web.Request) -> web.Response:
        await self.need(request, "activity.view")
        data = await activityfeed.summary(self.d.bot.db, request["guild"].id)
        data["category_labels"] = activityfeed.CATEGORY_LABELS
        data["retention_days"] = activityfeed.ACTIVITY_DAYS
        return web.json_response(data)

    # ------------------------------------------------------------------ member requests (Self-Service panel)
    async def requests_list(self, request: web.Request) -> web.Response:
        await self.need(request, "requests.handle")
        status = request.query.get("status") or None
        if status and status not in selfservice.STATUSES:
            raise self.ApiError(400, "Unknown status.")
        page = self._qint(request.query, "page", 1, 1, 100000)
        data = await selfservice.staff_list(self.d.bot, request["guild"], status, page)
        users = {}
        for r in data["requests"]:
            for key in ("user_id", "handled_by"):
                uid = r.get(key)
                if uid and uid not in users:
                    m = request["guild"].get_member(int(uid))
                    users[uid] = m.display_name if m else None
        data["users"] = users
        return web.json_response(data)

    async def request_handle(self, request: web.Request) -> web.Response:
        await self.need(request, "requests.handle")
        try:
            rid = int(request.match_info["rid"])
        except (KeyError, ValueError):
            raise self.ApiError(404, "Request not found.")
        body = await self.d._body(request)
        guild, bot = request["guild"], self.d.bot
        before = await bot.db.fetchone("SELECT status FROM member_requests WHERE id=? AND guild_id=?", (rid, guild.id))
        row, err, status = await selfservice.staff_handle(
            bot, guild, request["session"]["user_id"], rid, body.get("decision"), body.get("response"))
        if err:
            raise self.ApiError(status, err)
        await modauditlog.record(
            bot.db, guild.id, request["session"]["user_id"], "request_handle",
            actor_name=request["session"].get("name"), target_id=int(row["user_id"]),
            reason=(row.get("response") or None), previous={"request": rid, "status": before["status"]},
            new={"request": rid, "status": row["status"], "kind": row["kind"], "role_id": row["role_id"]})
        row["dm_sent"] = await selfservice.notify(bot, guild, row)
        return web.json_response(row)

    # ------------------------------------------------------------------ overview
    @staticmethod
    def _qint(q, name: str, default: int, lo: int, hi: int) -> int:
        try:
            v = int(q.get(name, default))
        except (TypeError, ValueError):
            return default
        return max(lo, min(hi, v))

    async def overview(self, request: web.Request) -> web.Response:
        await self.need(request, "overview.view")
        guild, db = request["guild"], self.d.bot.db
        gid = guild.id
        now = int(time.time())
        tz = self._qint(request.query, "tz", 0, -14 * 60, 14 * 60)       # JS getTimezoneOffset (minutes, UTC - local)
        local = now - tz * 60
        day_start = local - local % DAY + tz * 60                        # local midnight, as UTC seconds
        week_start = now - 7 * DAY
        days = 14

        async def n(sql, *p):
            return await db.fetchval(sql, (gid, *p), 0)

        active = "status='active' AND (ends_at IS NULL OR ends_at>?)"
        bans = await n(f"SELECT COUNT(*) FROM cases WHERE guild_id=? AND action IN ('ban','tempban') AND {active}", now)
        timeouts = await n(f"SELECT COUNT(*) FROM cases WHERE guild_id=? AND action='timeout' AND {active}", now)
        quarantines = await n("SELECT COUNT(*) FROM temp_actions WHERE guild_id=? AND action='quarantine' AND expires_at>?", now)

        # per-day counts for the chart (days with no cases are real zeros)
        first = day_start - (days - 1) * DAY
        rows = await db.fetchall(
            "SELECT CAST((created_at - ?) / ? AS INTEGER) AS d, COUNT(*) AS c FROM cases "
            "WHERE guild_id=? AND created_at>=? GROUP BY d", (first, DAY, gid, first))
        per = {r["d"]: r["c"] for r in rows}
        chart = [{"day": first + i * DAY, "count": per.get(i, 0)} for i in range(days)]

        staff = await db.fetchall(
            "SELECT moderator_id, MAX(moderator_name) AS name, COUNT(*) AS n FROM cases "
            "WHERE guild_id=? AND moderator_id<>0 AND created_at>=? GROUP BY moderator_id "
            "ORDER BY n DESC LIMIT 8", (gid, now - 30 * DAY))
        unknown_staff = await n("SELECT COUNT(*) FROM cases WHERE guild_id=? AND moderator_id=0 AND created_at>=?", now - 30 * DAY)

        recent = await db.fetchall(
            "SELECT number, action, user_id, moderator_id, reason, created_at, target_name, moderator_name "
            "FROM cases WHERE guild_id=? ORDER BY id DESC LIMIT 8", (gid,))
        actions, _ = await modauditlog.list_entries(db, gid, 1, 8)

        ids = [r["user_id"] for r in recent] + [r["moderator_id"] for r in recent] + \
              [s["moderator_id"] for s in staff] + [a["actor_id"] for a in actions] + \
              [a["target_id"] for a in actions if a["target_id"]]
        users = await self.d._case_users(guild, recent)
        users.update(self.d._users(guild, ids))
        for s in staff:                                    # fall back to the name saved in the case
            u = users.get(str(s["moderator_id"]))
            if u and u["name"].startswith("Unknown (") and s["name"]:
                u["name"] = s["name"]

        has_appeals = await db.fetchval("SELECT COUNT(*) FROM sqlite_master WHERE name='appeals'", (), 0)
        return web.json_response({
            "stats": {
                "cases_total": await n("SELECT COUNT(*) FROM cases WHERE guild_id=?"),
                "cases_today": await n("SELECT COUNT(*) FROM cases WHERE guild_id=? AND created_at>=?", day_start),
                "cases_week": await n("SELECT COUNT(*) FROM cases WHERE guild_id=? AND created_at>=?", week_start),
                "active_punishments": bans + timeouts + quarantines,
                "active_bans": bans,
                "active_timeouts": timeouts,
                "active_quarantines": quarantines,
                "warnings_issued": await n("SELECT COUNT(*) FROM warns WHERE guild_id=?"),
                "warnings_active": await n("SELECT COUNT(*) FROM warns WHERE guild_id=? AND expired_at IS NULL"),
                "pending_appeals": await n("SELECT COUNT(*) FROM appeals WHERE guild_id=? AND status='pending'") if has_appeals else None,
                # these features don't exist yet: null, never 0
                "open_reports": None,
            },
            "not_yet": {"open_reports": 5},     # phase that adds each
            "chart": chart,
            "staff": [{"moderator_id": str(s["moderator_id"]), "count": s["n"]} for s in staff],
            "staff_unknown": unknown_staff,
            "staff_days": 30,
            "recent_cases": [self.d._case_ids_out(r) for r in recent],
            "recent_actions": [self._audit_out(a) for a in actions],
            "users": users,
        })

    # ------------------------------------------------------------------ audit log
    @staticmethod
    def _audit_out(a: dict) -> dict:
        out = dict(a)
        out["actor_id"] = str(a["actor_id"])
        out["target_id"] = str(a["target_id"]) if a.get("target_id") else None
        out.pop("guild_id", None)
        return out

    async def audit(self, request: web.Request) -> web.Response:
        await self.need(request, "audit.view")
        q, guild = request.query, request["guild"]

        def num(name):
            v = (q.get(name) or "").strip()
            if not v:
                return None
            if not v.isdigit() or len(v) > 19:
                raise self.ApiError(400, f"Invalid {name}.")
            return int(v)

        action = q.get("action") or None
        if action and action not in modauditlog.ACTIONS:
            raise self.ApiError(400, "Unknown action.")
        page = self._qint(q, "page", 1, 1, 100000)
        rows, total = await modauditlog.list_entries(
            self.d.bot.db, guild.id, page, PAGE, actor_id=num("actor"), action=action,
            target_id=num("target"), case_number=num("case"), text=(q.get("q") or "").strip()[:100] or None,
            since=num("from"), until=num("to"))
        ids = [r["actor_id"] for r in rows] + [r["target_id"] for r in rows if r["target_id"]]
        return web.json_response({"total": total, "page": page, "page_size": PAGE,
                                  "items": [self._audit_out(r) for r in rows],
                                  "users": self.d._users(guild, ids), "actions": list(modauditlog.ACTIONS)})

    # ------------------------------------------------------------------ staff permissions
    async def perms_get(self, request: web.Request) -> web.Response:
        await self.need(request, "permissions.manage")
        guild, db = request["guild"], self.d.bot.db
        rmap = await modperms.get_role_map(db, guild.id)
        ov = await modperms.get_overrides(db, guild.id)
        return web.json_response({
            "tiers": [{"id": t, "label": modperms.TIER_LABELS[t], "assignable": t in modperms.ASSIGNABLE}
                      for t in modperms.TIERS],
            "roles": [{"role_id": str(r), "tier": t, "name": (guild.get_role(r).name if guild.get_role(r) else None)}
                      for r, t in rmap.items()],
            "caps": [{"cap": c, "label": lbl, "default": d, "min_tier": modperms.min_tier_for(c, ov),
                      "locked": c in modperms.LOCKED_CAPS} for c, (d, lbl) in modperms.CAPS.items()],
        })

    async def perms_put(self, request: web.Request) -> web.Response:
        await self.need(request, "permissions.manage")
        guild, db = request["guild"], self.d.bot.db
        body = await self.d._body(request)
        sess = request["session"]
        roles, caps = body.get("roles", {}), body.get("caps", {})
        if not isinstance(roles, dict) or not isinstance(caps, dict):
            raise self.ApiError(400, "Invalid request.")
        role_changes: dict[int, Any] = {}
        current_map = await modperms.get_role_map(db, guild.id)
        for rid, tier in roles.items():
            if not str(rid).isdigit() or int(rid) == guild.id:
                raise self.ApiError(400, "Unknown role.")
            if guild.get_role(int(rid)) is None and not (tier is None and int(rid) in current_map):
                raise self.ApiError(400, "Unknown role.")       # (a role deleted in Discord can still be un-assigned)
            if tier is not None and tier not in modperms.ASSIGNABLE:
                raise self.ApiError(400, "Invalid staff level.")
            role_changes[int(rid)] = tier
        for cap, tier in caps.items():
            if cap not in modperms.CAPS or cap in modperms.LOCKED_CAPS:
                raise self.ApiError(400, "That permission can't be changed.")
            if tier is not None and (tier not in modperms.RANK or tier == "owner"):
                raise self.ApiError(400, "Invalid staff level.")
        before = {"roles": {str(k): v for k, v in (await modperms.get_role_map(db, guild.id)).items()},
                  "caps": await modperms.get_overrides(db, guild.id)}
        await modperms.set_role_map(db, guild.id, role_changes, sess["user_id"])
        for cap, tier in caps.items():
            await modperms.set_override(db, guild.id, cap, tier)
        after = {"roles": {str(k): v for k, v in (await modperms.get_role_map(db, guild.id)).items()},
                 "caps": await modperms.get_overrides(db, guild.id)}
        await modauditlog.record(db, guild.id, sess["user_id"], "permissions_change",
                                 actor_name=sess["name"], previous=before, new=after)
        return web.json_response({"ok": True})


    # ------------------------------------------------------------------ Member Intelligence (phase 2b)
    @staticmethod
    def _ts(dt) -> int | None:
        try:
            return int(dt.timestamp()) if dt else None
        except Exception:
            return None

    def _identity(self, guild, uid: int, member, saved_name: str | None) -> dict:
        user = member or self.d.bot.get_user(uid)
        avatar = getattr(user, "display_avatar", None) if user else None
        username = getattr(user, "name", None) if user else None
        return {"id": str(uid), "known": user is not None,
                "name": (getattr(member, "display_name", None) if member else None) or username or saved_name or f"Unknown ({uid})",
                "username": username, "global_name": getattr(user, "global_name", None) if user else None,
                "avatar": getattr(avatar, "url", None) if avatar else None,
                "bot": bool(getattr(user, "bot", False)) if user else False}

    def _uid(self, value, what: str = "member") -> int:
        v = (value or "").strip()
        if not v.isdigit() or len(v) > 19 or int(v) <= 0:
            raise self.ApiError(400, f"Invalid {what} ID.")
        return int(v)

    async def members_export(self, request: web.Request) -> web.Response:
        """Member Management 4D-b: CSV of a read-only member list (people in the server now, bots excluded). Admin-locked, audited, capped."""
        await self.need(request, "members.export")
        guild, db, q = request["guild"], self.d.bot.db, request.query
        flt = (q.get("filter") or "").strip()
        if flt not in memberexport.EXPORT_FILTERS:
            raise self.ApiError(400, "This list can't be exported. Choose one of: " + ", ".join(memberexport.EXPORT_FILTERS) + ".")
        vrow = await db.fetchone("SELECT role_id FROM verification_panels WHERE guild_id=?", (guild.id,))
        vrole = vrow["role_id"] if vrow and vrow["role_id"] and guild.get_role(int(vrow["role_id"])) is not None else None
        if flt == "unverified" and vrole is None:
            raise self.ApiError(400, "This server has no working verification role (set up verification first), so there is nobody to list as unverified.")
        now = int(time.time())
        rows = memberexport.select(guild, flt, now, vrole)
        body = memberexport.build_csv(guild, rows, vrole)
        await self._audit(request, "members_export", reason="Member list exported", new={"filter": flt, "rows": min(len(rows), memberexport.EXPORT_MAX), "total": len(rows)})
        resp = web.Response(text=body, content_type="text/csv", charset="utf-8")
        resp.headers["Content-Disposition"] = f'attachment; filename="members-{flt}-{time.strftime("%Y%m%d", time.gmtime(now))}.csv"'
        if len(rows) > memberexport.EXPORT_MAX:
            resp.headers["X-Export-Truncated"] = "1"
        return resp

    async def members(self, request: web.Request) -> web.Response:
        """Search / filter members. Candidates = Discord's member cache + users the database knows
        (cases, recorded leaves, invites). Members who left can be found by ID or by a name saved in a case."""
        await self.need(request, "members.view")
        guild, db, q = request["guild"], self.d.bot.db, request.query
        gid, now = guild.id, int(time.time())
        text = (q.get("q") or "").strip().lstrip("@")[:100]
        flt = q.get("filter") or "all"
        if flt not in memberintel.FILTERS:
            raise self.ApiError(400, "Unknown filter.")
        page = self._qint(q, "page", 1, 1, 100000)
        base = {"page": page, "page_size": PAGE, "filter": flt, "q": text}
        inviter = None
        if flt == "invited_by":
            v = (q.get("inviter") or "").strip()
            if not v.isdigit() or len(v) > 19:
                raise self.ApiError(400, "Enter the user ID of the person who invited them.")
            inviter = int(v)

        verify_role = None
        if flt == "unverified":
            vrow = await db.fetchone("SELECT role_id FROM verification_panels WHERE guild_id=?", (gid,))
            verify_role = vrow["role_id"] if vrow and vrow["role_id"] else None
            if verify_role is None or guild.get_role(int(verify_role)) is None:
                raise self.ApiError(400, "This server has no working verification role (set up verification first), so there is nobody to list as unverified.")

        in_srv = lambda i: guild.get_member(i) is not None      # noqa: E731
        digit_id = text.isdigit() and len(text) >= 15
        text_ids = None
        if text:
            if digit_id:
                text_ids = [int(text)]
            else:
                if len(text) < 2:
                    raise self.ApiError(400, "Type at least 2 characters, or a full user ID.")
                found = dict.fromkeys(self.d._cached_name_ids(guild, text, 300))
                for i in await memberintel.name_matches(db, gid, text, 300):
                    found.setdefault(i)
                text_ids = list(found)

        def joined(i):
            m = guild.get_member(i)
            return self._ts(getattr(m, "joined_at", None)) or 0

        # candidate list, already in display order
        if text_ids is not None:
            ids = sorted(text_ids, key=lambda i: (not in_srv(i), self._name_key(guild, i)))
        elif flt in ("all", "in_server", "recent", "no_roles", "no_avatar", "unverified"):
            ids = sorted((m.id for m in guild.members), key=joined, reverse=True)
        elif flt == "new_accounts":
            ids = sorted((m.id for m in guild.members), key=memberintel.account_created, reverse=True)
        elif flt == "left":
            ids = await memberintel.users_who_left(db, gid)
        elif flt == "punished":
            ids = await memberintel.users_with_cases(db, gid, 1)
        elif flt == "multiple_cases":
            ids = await memberintel.users_with_cases(db, gid, memberintel.MULTI_CASES)
        else:
            ids = await memberintel.invited_users(db, gid, inviter)
        ids = list(dict.fromkeys(ids))

        if digit_id and ids:
            i = ids[0]
            if not in_srv(i) and self.d.bot.get_user(i) is None and not await memberintel.has_footprint(db, gid, i):
                ids = []                                        # nobody we know of has that ID
        if flt == "in_server":
            ids = [i for i in ids if in_srv(i)]
        elif flt == "left":
            ids = [i for i in ids if not in_srv(i)]
        elif flt == "recent":
            ids = [i for i in ids if in_srv(i) and joined(i) >= now - memberintel.RECENT_DAYS * DAY]
        elif flt == "new_accounts":
            ids = [i for i in ids if memberintel.account_created(i) >= now - memberintel.NEW_ACCOUNT_DAYS * DAY]
        elif flt == "no_roles":              # in the server now, not a bot, holds no role besides @everyone
            ids = [i for i in ids if in_srv(i) and not getattr(guild.get_member(i), "bot", False)
                   and not [r for r in getattr(guild.get_member(i), "roles", []) if not r.is_default()]]
        elif flt == "no_avatar":             # in the server now, not a bot, still on Discord's default avatar
            ids = [i for i in ids if in_srv(i) and not getattr(guild.get_member(i), "bot", False)
                   and getattr(guild.get_member(i), "avatar", None) is None]
        elif flt == "unverified":            # in the server now, not a bot, does not hold the verification role
            ids = [i for i in ids if in_srv(i) and not getattr(guild.get_member(i), "bot", False)
                   and int(verify_role) not in [r.id for r in getattr(guild.get_member(i), "roles", [])]]
        elif flt == "punished" and text_ids is not None:
            keep = set(await memberintel.users_with_cases(db, gid, 1)); ids = [i for i in ids if i in keep]
        elif flt == "multiple_cases" and text_ids is not None:
            keep = set(await memberintel.users_with_cases(db, gid, memberintel.MULTI_CASES)); ids = [i for i in ids if i in keep]
        elif flt == "invited_by" and text_ids is not None:
            keep = set(await memberintel.invited_users(db, gid, inviter)); ids = [i for i in ids if i in keep]

        total = len(ids)
        chunk = ids[(page - 1) * PAGE: page * PAGE]
        stats = await memberintel.row_stats(db, gid, chunk, now)
        items = []
        for i in chunk:
            m, st = guild.get_member(i), stats[i]
            row = self._identity(guild, i, m, st["saved_name"])
            row.update({"in_server": m is not None, "joined_at": self._ts(getattr(m, "joined_at", None)) if m else None,
                        "created_at": memberintel.account_created(i), "cases": st["cases"],
                        "last_case_at": st["last_case_at"], "active_punishment": st["active"],
                        "left_at": st["left_at"] if m is None else None})
            items.append(row)
        return web.json_response({**base, "total": total, "items": items})

    def _name_key(self, guild, uid: int) -> str:
        m = guild.get_member(uid)
        return (getattr(m, "display_name", None) or getattr(m, "name", None) or "").lower() if m else "~"

    async def member(self, request: web.Request) -> web.Response:
        """Everything the profile page shows, in one response. Sections the caller's tier may not see are null."""
        tier = await self.need(request, "members.view")
        guild, db = request["guild"], self.d.bot.db
        gid, now = guild.id, int(time.time())
        uid = self._uid(request.match_info.get("uid"))
        ov = await modperms.get_overrides(db, gid)
        can = lambda cap: modperms.allowed(tier, cap, ov)       # noqa: E731

        member = guild.get_member(uid)
        if member is None:
            fetch = getattr(self.d, "_member", None)
            member = await fetch(guild, uid) if fetch else None
        known = member is not None or self.d.bot.get_user(uid) is not None or await memberintel.has_footprint(db, gid, uid)
        if not known:
            raise self.ApiError(404, "This server has no record of that member.")
        in_server = member is not None
        st = (await memberintel.row_stats(db, gid, [uid], now))[uid]
        ident = self._identity(guild, uid, member, st["saved_name"])

        # membership
        joined_at = self._ts(getattr(member, "joined_at", None)) if in_server else None
        leave = None if in_server else await memberintel.last_leave(db, gid, uid)
        joins = await db.fetchval("SELECT COUNT(*) FROM member_events WHERE guild_id=? AND user_id=? AND kind='join'", (gid, uid), 0)
        stay = None
        if leave:
            j = await db.fetchval("SELECT MAX(created_at) FROM member_events WHERE guild_id=? AND user_id=? AND kind='join' "
                                  "AND created_at<=?", (gid, uid, leave["at"]), None)
            stay = leave["at"] - j if j else None
        membership = {"in_server": in_server, "joined_at": joined_at,
                      "duration_seconds": (now - joined_at) if joined_at else None,
                      "left_at": leave["at"] if leave else (st["left_at"] if not in_server else None),
                      "last_stay_seconds": stay, "joins_recorded": joins,
                      "first_join_recorded": await memberintel.first_join_at(db, gid, uid),
                      "created_at": memberintel.account_created(uid), "account_age_seconds": now - memberintel.account_created(uid)}

        # roles
        if in_server:
            roles = [{"id": str(r.id), "name": r.name, "color": (f"#{r.color.value:06x}" if getattr(r, "color", None) and r.color.value else None)}
                     for r in sorted(member.roles, key=lambda r: -getattr(r, "position", 0)) if not r.is_default()]
            roles_note = None
        else:
            ids = (leave or {}).get("data", {}).get("roles") or []
            roles = [{"id": str(r), "name": (guild.get_role(r).name if guild.get_role(r) else "(deleted role)"), "color": None} for r in ids]
            roles_note = "Roles the member held when the bot saw them leave." if leave else "No roles recorded."
        until = self._ts(getattr(member, "timed_out_until", None)) if in_server else None

        # invites
        history = await memberintel.invite_history(db, gid, uid)
        invited = await memberintel.invited_summary(db, gid, uid, lambda i: guild.get_member(i) is not None)
        created_codes = await memberintel.codes_created_by(db, gid, uid)

        # moderation
        can_cases, can_ev = can("cases.view"), can("evidence.view")
        cases = await memberintel.case_rows(db, gid, uid, with_evidence=can_ev) if can_cases else None
        moderation = None
        if cases is not None:
            live = [c for c in cases if not c["voided"]]
            active = [c for c in live if c["action"] in ("ban", "tempban", "timeout") and c["status"] in (None, "active")
                      and (c["ends_at"] is None or c["ends_at"] > now)]
            by_action: dict[str, int] = {}
            for c in live:
                by_action[c["action"]] = by_action.get(c["action"], 0) + 1
            moderation = {"cases": cases, "active": active, "counts": by_action, "cases_total": len(live),
                          "warns": await memberintel.warn_counts(db, gid, uid), "evidence_visible": can_ev}

        # activity (events recorded by the bot)
        counts = await memberintel.event_counts(db, gid, uid, now - 30 * DAY)
        evs = await memberintel.events(db, gid, uid, limit=memberintel.TIMELINE_LIMIT)
        activity_events = [e for e in evs if e["kind"] in memberintel.ACTIVITY_KINDS][:60]
        timeline, truncated = memberintel.build_timeline(cases or [], [e for e in evs if e["kind"] in memberintel.ACTIVITY_KINDS])
        msg_counts = None
        msg_log = None
        if can("messages.view"):
            ms = await msglog.get_settings(db, gid)
            recent_msgs, total_msgs = await msglog.recent_for_user(db, gid, uid, 20)
            msg_log = {"enabled": ms["enabled"], "retention_days": ms["retention_days"], "total": total_msgs, "recent": recent_msgs,
                       "channels": {m["channel_id"]: getattr(guild.get_channel(int(m["channel_id"])), "name", None) for m in recent_msgs}}
            msg_counts = {"deleted": await db.fetchval("SELECT COUNT(*) FROM member_events WHERE guild_id=? AND user_id=? AND kind='message_delete'", (gid, uid), 0),
                          "edited": await db.fetchval("SELECT COUNT(*) FROM member_events WHERE guild_id=? AND user_id=? AND kind='message_edit'", (gid, uid), 0)}
        note_rows = await memberintel.notes(db, gid, uid) if can("notes.view") else None

        # people referenced above -> names (falls back to the name saved in the case)
        refs = {uid}
        refs |= {int(c["moderator_id"]) for c in (cases or []) if c["moderator_id"]}
        refs |= {int(e["actor_id"]) for e in evs if e["actor_id"]}
        refs |= {int(h["inviter_id"]) for h in history if h["inviter_id"]}
        refs |= {int(n["author_id"]) for n in (note_rows or [])}
        refs |= {int(r["user_id"]) for r in invited["recent"]}
        refs |= {int(m["deleted_by"]) for m in (msg_log["recent"] if msg_log else []) if m["deleted_by"]}
        users = self.d._users(guild, refs)
        for c in cases or []:
            u = users.get(c["moderator_id"]) if c["moderator_id"] else None
            if u and u["name"].startswith("Unknown (") and c["moderator_name"]:
                u["name"] = c["moderator_name"]
        return web.json_response({
            "member": {**ident, "created_at": membership["created_at"]},
            "membership": membership, "roles": roles, "roles_note": roles_note, "timed_out_until": until if until and until > now else None,
            "invite": {"tracked": bool(history), "latest": history[0] if history else None, "history": history,
                       "invited": invited, "codes_created": created_codes},
            "moderation": moderation,
            "activity": {"counts_30d": counts, "events": activity_events, "since_note": True},
            "messages": msg_counts, "message_log": msg_log, "notes": note_rows,
            "timeline": timeline, "timeline_truncated": truncated,
            "not_yet": {"reports": 5, "notes_write": 6},
            "users": users,
        })


    # ------------------------------------------------------------------ Moderation Actions (phase 3a)
    # The browser only sends {action, targets, params, reason, dm}. Everything that decides what is allowed
    # (tier, bulk, hierarchy, bot permissions, state) is re-checked on the server by utils/modexec.py.
    async def actions_catalog(self, request: web.Request) -> web.Response:
        tier = await self.need(request, "actions.low")
        guild, db = request["guild"], self.d.bot.db
        ov = await modperms.get_overrides(db, guild.id)
        cfg = await db.get("guild_config", guild.id)
        me = guild.me
        roles = [{"id": str(r.id), "name": r.name, "position": r.position} for r in getattr(guild, "roles", [])
                 if not r.is_default() and not r.managed and r < me.top_role]
        roles.sort(key=lambda r: -r["position"])
        qrole = guild.get_role(cfg["quarantine_role"]) if cfg.get("quarantine_role") else None
        perms = {n: bool(getattr(me.guild_permissions, n, False)) for n in
                 ("ban_members", "kick_members", "moderate_members", "manage_roles", "manage_nicknames", "move_members")}
        return web.json_response({
            "actions": [modexec.catalog_entry(s) for s in modexec.SPECS if modperms.allowed(tier, s.cap, ov)],
            "bulk": modperms.allowed(tier, modexec.BULK_CAP, ov), "max_targets": modexec.MAX_TARGETS,
            "roles": roles, "quarantine_role": {"id": str(qrole.id), "name": qrole.name} if qrole else None,
            "dm_default": bool(cfg.get("dm_on_punish")), "bot_perms": perms})

    async def actions_context(self, request: web.Request) -> web.Response:
        """What the form needs to know about one chosen member (warnings to pick from, roles, voice, ban state)."""
        await self.need(request, "actions.low")
        guild, db = request["guild"], self.d.bot.db
        uid = self._uid(request.query.get("user"))
        member = guild.get_member(uid)
        if member is None:
            fetch = getattr(self.d, "_member", None)
            member = await fetch(guild, uid) if fetch else None
        st = (await memberintel.row_stats(db, guild.id, [uid]))[uid]
        if member is None and self.d.bot.get_user(uid) is None and not await memberintel.has_footprint(db, guild.id, uid):
            raise self.ApiError(404, "This server has no record of that user.")
        banned = None
        try:
            await guild.fetch_ban(discord.Object(id=uid))
            banned = True
        except discord.NotFound:
            banned = False
        except discord.HTTPException:
            banned = None                                          # unknown (couldn't ask Discord)
        qid = (await db.get("guild_config", guild.id)).get("quarantine_role")
        until = self._ts(getattr(member, "timed_out_until", None)) if member else None
        voice = getattr(getattr(member, "voice", None), "channel", None) if member else None
        warns = await db.fetchall("SELECT id, reason, created_at, moderator_id FROM warns WHERE guild_id=? AND user_id=? "
                                  "AND expired_at IS NULL ORDER BY created_at DESC LIMIT 50", (guild.id, uid))
        return web.json_response({
            "member": self._identity(guild, uid, member, st["saved_name"]), "in_server": member is not None, "banned": banned,
            "roles": [{"id": str(r.id), "name": r.name} for r in member.roles if not r.is_default()] if member else [],
            "nickname": getattr(member, "nick", None) if member else None,
            "in_voice": getattr(voice, "name", None), "timed_out_until": until if until and until > time.time() else None,
            "quarantined": bool(member and qid and any(r.id == qid for r in member.roles)),
            "warnings": [{"id": w["id"], "reason": w["reason"], "created_at": w["created_at"]} for w in warns]})

    async def _action_request(self, request: web.Request):
        body = await self.d._body(request)
        spec = modexec.BY_KEY.get(body.get("action")) if isinstance(body.get("action"), str) else None
        if spec is None:
            raise self.ApiError(400, "Unknown action.")
        await self.need(request, spec.cap)
        targets = body.get("targets")
        if isinstance(targets, list) and len(targets) > 1:
            await self.need(request, modexec.BULK_CAP)           # running one action on several members is a senior capability
        guild, sess = request["guild"], request["session"]
        actor = await modexec.resolve_actor(self.d.bot, guild, sess["user_id"])
        if actor is None:
            raise self.ApiError(403, "You need to be a member of this server to take moderation actions.")
        dm = body.get("dm") if isinstance(body.get("dm"), bool) else None
        return body, spec, actor, dm

    async def actions_preview(self, request: web.Request) -> web.Response:
        body, spec, actor, dm = await self._action_request(request)
        plan = await modexec.build_plan(self.d.bot, request["guild"], actor, spec.key, body.get("targets"), body.get("params"), body.get("reason"))
        return web.json_response(plan.out())

    async def actions_execute(self, request: web.Request) -> web.Response:
        body, spec, actor, dm = await self._action_request(request)
        if body.get("confirm") is not True:
            raise self.ApiError(400, "This action needs an explicit confirmation.")
        cc = body.get("confirm_count")
        res = await modexec.execute(self.d.bot, request["guild"], actor, spec.key, body.get("targets"), body.get("params"),
                                    body.get("reason"), dm=dm, confirm_count=cc if isinstance(cc, int) and not isinstance(cc, bool) else None)
        status = 200 if res["code"] in ("ok", "partial") else modactions.HTTP_FOR.get(res["code"], 409 if res["code"] in ("stale", "nothing") else 400)
        return web.json_response(res, status=status)

    # ------------------------------------------------------------------ Cases v2 / Warnings v2 (phase 3b)
    def _case_no(self, request: web.Request) -> int:
        v = request.match_info.get("number", "")
        if not v.isdigit() or not 0 < int(v) < 2 ** 31:
            raise self.ApiError(400, "Invalid case number.")
        return int(v)

    async def _audit(self, request: web.Request, action: str, **kw) -> None:
        sess = request["session"]
        try:
            await modauditlog.record(self.d.bot.db, request["guild"].id, sess["user_id"], action, actor_name=sess.get("name"), **kw)
        except Exception:
            import logging
            logging.getLogger("bot.modapi").exception("mod_audit write failed (%s)", action)

    async def cases(self, request: web.Request) -> web.Response:
        """Same filters / output as the original Cases list (so the page is shared), but gated by the staff tier."""
        await self.need(request, "cases.view")
        return await self.d.api_cases(request)

    async def case_get(self, request: web.Request) -> web.Response:
        tier = await self.need(request, "cases.view")
        guild, number = request["guild"], self._case_no(request)
        ov = await modperms.get_overrides(self.d.bot.db, guild.id)
        d = await modcases.case_detail(self.d.bot, guild.id, number, with_evidence=modperms.allowed(tier, "evidence.view", ov))
        if d is None:
            raise self.ApiError(404, "That case doesn't exist.")
        case = self.d._case_ids_out(d["case"])
        for k in ("voided_by", "channel_id", "resolved_by", "audit_entry_id"):          # Discord ids: strings, JS can't hold 64-bit ints
            if case.get(k) is not None:
                case[k] = str(case[k])
        case["voided"] = bool(case.get("voided_at"))
        rel = [self.d._case_ids_out({**r, "user_id": d["case"]["user_id"]}) for r in d["related"]]
        ids = [d["case"]["user_id"], d["case"]["moderator_id"], *[n["author_id"] for n in d["notes"]], *[a["actor_id"] for a in d["audit"]],
               *[r["moderator_id"] for r in d["related"]], *[e["added_by"] for e in (d["evidence"] or [])]]
        if d["case"].get("voided_by"):
            ids.append(d["case"]["voided_by"])
        users = self.d._users(guild, ids)
        users.update(await self.d._case_users(guild, [d["case"]]))           # saved names win for members who left
        out_ids = lambda rows, *keys: [{**r, **{k: str(r[k]) for k in keys if r.get(k)}} for r in rows]
        return web.json_response({
            "case": case, "related": rel, "notes": out_ids(d["notes"], "author_id"), "audit": out_ids(d["audit"], "actor_id"),
            "appeal": d["appeal"], "evidence": out_ids(d["evidence"], "added_by") if d["evidence"] is not None else None,
            "users": users, "can": {c: modperms.allowed(tier, c, ov) for c in ("cases.edit", "cases.void", "cases.export", "actions.low")},
            "max_note": modcases.NOTE_MAX, "max_reason": casemgmt.MAX_REASON, "max_void_reason": casemgmt.MAX_VOID_REASON})

    async def _case_change(self, request: web.Request, cap: str, fn, audit_action: str, body_keys: tuple[str, ...] = ()) -> web.Response:
        await self.need(request, cap)
        guild, sess, number = request["guild"], request["session"], self._case_no(request)
        body = await self.d._body(request)
        before = await self.d.bot.db.fetchone("SELECT reason, voided_at, void_reason FROM cases WHERE guild_id=? AND number=?", (guild.id, number))
        ok, msg = await fn(guild, number, sess["user_id"], body)
        if not ok:
            raise self.ApiError(409 if "doesn't exist" not in msg else 404, msg)
        after = await self.d.bot.db.fetchone("SELECT reason, voided_at, void_reason FROM cases WHERE guild_id=? AND number=?", (guild.id, number))
        await self._audit(request, audit_action, case_number=number, reason=body.get("reason") if isinstance(body.get("reason"), str) else None,
                          previous=before, new=after)
        return web.json_response({"ok": True, "message": msg})

    async def case_edit(self, request: web.Request) -> web.Response:
        # The tier (cases.edit = senior by default) is the authorization; the original "only admin or the case's moderator"
        # rule of the /caso command is replaced by it for the dashboard. Voided cases still can't be edited.
        async def fn(guild, number, actor, body):
            text, bad = modcases.check_text(body.get("reason"), casemgmt.MIN_REASON, casemgmt.MAX_REASON, "reason")
            if bad:
                return False, bad
            ok, msg = await casemgmt.edit_reason(self.d.bot, guild, number, actor, True, text)
            return ok, (f"Case #{number} updated." if ok else msg)
        return await self._case_change(request, "cases.edit", fn, "case_edit")

    async def case_void(self, request: web.Request) -> web.Response:
        async def fn(guild, number, actor, body):
            text, bad = modcases.check_text(body.get("reason"), casemgmt.MIN_REASON, casemgmt.MAX_VOID_REASON, "reason")
            if bad:
                return False, bad
            ok, msg = await casemgmt.void_case(self.d.bot, guild, number, actor, True, text)
            return ok, (f"Case #{number} voided. The punishment itself was NOT undone." if ok else msg)
        return await self._case_change(request, "cases.void", fn, "case_void")

    async def case_restore(self, request: web.Request) -> web.Response:
        async def fn(guild, number, actor, body):
            ok, msg = await casemgmt.restore_case(self.d.bot, guild, number, actor, True)
            return ok, (f"Case #{number} restored." if ok else msg)
        return await self._case_change(request, "cases.void", fn, "case_restore")

    async def case_note_add(self, request: web.Request) -> web.Response:
        await self.need(request, "cases.edit")
        guild, sess, number = request["guild"], request["session"], self._case_no(request)
        body = await self.d._body(request)
        ok, msg, nid = await modcases.add_case_note(self.d.bot.db, guild.id, number, sess["user_id"], sess.get("name"), body.get("content"))
        if not ok:
            raise self.ApiError(404 if "doesn't exist" in msg else 400, msg)
        return web.json_response({"ok": True, "message": msg, "id": nid})

    async def case_evidence_file(self, request: web.Request) -> web.Response:
        """Download one stored evidence file. Always sent as an attachment with a neutral type: it is never rendered or executed."""
        await self.need(request, "evidence.view")
        from utils import evidence
        guild, number, eid = request["guild"], self._case_no(request), request.match_info.get("eid", "")
        if not eid.isdigit():
            raise self.ApiError(400, "Invalid evidence ID.")
        row = await self.d.bot.db.fetchone("SELECT * FROM case_evidence WHERE guild_id=? AND case_number=? AND id=?", (guild.id, number, int(eid)))
        path = evidence.resolve_path(self.d.bot, row["stored_path"]) if row else None
        if not path:
            raise self.ApiError(404, "That evidence file doesn't exist.")
        try:
            with open(path, "rb") as fh:
                data = fh.read()
        except OSError:
            raise self.ApiError(404, "The file is no longer on the server.")
        name = evidence.safe_filename(row["filename"])
        resp = web.Response(body=data, content_type="application/octet-stream")
        resp.headers["Content-Disposition"] = f'attachment; filename="{name}"'
        return resp

    async def cases_export(self, request: web.Request) -> web.Response:
        await self.need(request, "cases.export")
        guild, q = request["guild"], request.query
        fmt = q.get("format", "csv")
        if fmt not in ("csv", "json"):
            raise self.ApiError(400, "format must be csv or json.")
        state = q.get("state", "active")
        if state not in casemgmt.STATES:
            raise self.ApiError(400, "Unknown state.")
        action = q.get("action") or None
        if action and action not in modactions.FILTER_ACTIONS:
            raise self.ApiError(400, "Unknown action type.")
        user = self._uid(q.get("user")) if q.get("user") else None
        days = self._qint(q, "days", 0, 0, casemgmt.MAX_DAYS) or None
        rows, total = await casemgmt.search(self.d.bot, guild.id, user_id=user, action=action, state=state, days=days,
                                            text=(q.get("q") or "").strip()[:100] or None, per_page=modcases.EXPORT_MAX)
        body, ctype, ext = modcases.export_cases(rows, fmt)
        await self._audit(request, "case_export", new={"rows": min(total, modcases.EXPORT_MAX), "total": total, "format": fmt,
                                                       "filters": {"state": state, "action": action, "user": user, "days": days}})
        resp = web.Response(text=body, content_type=ctype)
        resp.headers["Content-Disposition"] = f'attachment; filename="cases-{guild.id}.{ext}"'
        if total > modcases.EXPORT_MAX:
            resp.headers["X-Export-Truncated"] = "1"
        return resp

    async def warnings(self, request: web.Request) -> web.Response:
        await self.need(request, "cases.view")
        guild, q = request["guild"], request.query
        user = self._uid(q.get("user")) if q.get("user") else None
        mod = self._uid(q.get("moderator")) if q.get("moderator") else None
        state = q.get("state", "active")
        if state not in modcases.WARN_STATES:
            raise self.ApiError(400, "Unknown state.")
        page = self._qint(q, "page", 1, 1, 100000)
        rows, total, active = await modcases.list_warnings(self.d.bot.db, guild.id, user_id=user, moderator_id=mod, state=state, page=page, size=PAGE)
        items = [{**r, "user_id": str(r["user_id"]), "moderator_id": str(r["moderator_id"])} for r in rows]
        return web.json_response({"total": total, "page": page, "page_size": PAGE, "items": items, "active_total": active,
                                  "users": self.d._users(guild, [r["user_id"] for r in rows] + [r["moderator_id"] for r in rows])})

    async def warning_remove(self, request: web.Request) -> web.Response:
        await self.need(request, "warnings.remove")
        wid = request.match_info.get("wid", "")
        if not wid.isdigit():
            raise self.ApiError(400, "Invalid warning ID.")
        body = await self.d._body(request)
        sess = request["session"]
        ok, msg = await modcases.remove_warning(self.d.bot, request["guild"].id, int(wid), sess["user_id"], sess.get("name"), body.get("reason"))
        if not ok:
            raise self.ApiError(404 if "doesn't exist" in msg else 400, msg)
        return web.json_response({"ok": True, "message": msg})

    async def escalation_get(self, request: web.Request) -> web.Response:
        tier = await self.need(request, "cases.view")
        guild = request["guild"]
        ov = await modperms.get_overrides(self.d.bot.db, guild.id)
        out = await modcases.get_settings(self.d.bot, guild.id)
        out["can_edit"] = modperms.allowed(tier, "escalation.manage", ov)
        return web.json_response(out)

    async def escalation_put(self, request: web.Request) -> web.Response:
        """One endpoint, one change per call: {op: enable|add_rule|remove_rule|expiry, ...}. Every change is audited with old + new."""
        await self.need(request, "escalation.manage")
        guild, sess, bot = request["guild"], request["session"], self.d.bot
        body = await self.d._body(request)
        op = body.get("op")
        before = await modcases.get_settings(bot, guild.id)
        if op == "enable":
            ok, msg = await modcases.set_enabled(bot, guild.id, body.get("enabled"))
        elif op == "add_rule":
            ok, msg, _ = await modcases.upsert_rule(bot, guild.id, sess["user_id"], body.get("threshold"), body.get("action"), body.get("duration"))
        elif op == "remove_rule":
            ok, msg, _ = await modcases.delete_rule(bot, guild.id, body.get("threshold"))
        elif op == "expiry":
            ok, msg = await modcases.set_expiry(bot, guild.id, body.get("days"), body.get("notify"))
        else:
            raise self.ApiError(400, "Unknown operation.")
        if not ok:
            raise self.ApiError(400, msg)
        after = await modcases.get_settings(bot, guild.id)
        strip = lambda s: {"enabled": s["enabled"], "rules": s["rules"], "expiry": {"days": s["expiry"]["days"], "notify": s["expiry"]["notify"]}}
        await self._audit(request, "escalation_change", previous=strip(before), new=strip(after))
        after["can_edit"] = True
        after["message"] = msg
        return web.json_response(after)


    # ------------------------------------------------------------------ Message Manager (phase 4)
    def _msg_filter(self, src) -> dict:
        """Search / purge filter from a query string or a JSON object. Bad values are rejected, never guessed."""
        def pint(name, what):
            v = src.get(name)
            if v in (None, "", 0):
                return None
            try:
                n = int(v)
            except (TypeError, ValueError):
                raise self.ApiError(400, f"Invalid {what}.")
            if n <= 0 or n >= 2 ** 63:
                raise self.ApiError(400, f"Invalid {what}.")
            return n
        q = src.get("q")
        q = q.strip()[:200] if isinstance(q, str) and q.strip() else None
        state = src.get("state") or "all"
        if state not in msglog.STATES:
            raise self.ApiError(400, "Invalid state filter.")
        return {"q": q, "user_id": pint("user", "member ID"), "channel_id": pint("channel", "channel ID"), "state": state,
                "case_number": pint("case", "case number"), "since": pint("from", "start date"), "until": pint("to", "end date")}

    async def messages(self, request: web.Request) -> web.Response:
        await self.need(request, "messages.view")
        guild, db = request["guild"], self.d.bot.db
        flt = self._msg_filter(request.query)
        page = self._qint(request.query, "page", 1, 1, 100000)
        rows, total = await msglog.search(db, guild.id, page=page, size=PAGE, **flt)
        ids = {int(r["user_id"]) for r in rows} | {int(r["deleted_by"]) for r in rows if r["deleted_by"]} | \
              {int(r["preserved_by"]) for r in rows if r["preserved_by"]}
        chans = {}
        for r in rows:
            ch = guild.get_channel(int(r["channel_id"]))
            chans[r["channel_id"]] = getattr(ch, "name", None)
        users = self.d._users(guild, ids)
        for r in rows:                                 # members who left: fall back to the name saved with the message
            u = users.get(r["user_id"])
            if u and u["name"].startswith("Unknown (") and r["author_name"]:
                u["name"] = r["author_name"]
        return web.json_response({"items": rows, "total": total, "page": page, "pages": max(1, -(-total // PAGE)), "page_size": PAGE,
                                  "users": users, "channels": chans, "settings": await msglog.get_settings(db, guild.id),
                                  "stats": await msglog.stats(db, guild.id)})

    async def messages_settings_put(self, request: web.Request) -> web.Response:
        await self.need(request, "messages.settings")
        guild, db, sess = request["guild"], self.d.bot.db, request["session"]
        body = await self.d._body(request)
        en, days = body.get("enabled"), body.get("retention_days")
        if en is not None and not isinstance(en, bool):
            raise self.ApiError(400, "enabled must be true or false.")
        if days is not None and msglog.clamp_retention(days) is None:
            raise self.ApiError(400, f"retention_days must be a whole number from {msglog.MIN_RETENTION} to {msglog.MAX_RETENTION}.")
        if en is None and days is None:
            raise self.ApiError(400, "Nothing to change.")
        prev = await msglog.get_settings(db, guild.id)
        new = await msglog.set_settings(db, guild.id, enabled=en, retention_days=days, by=sess["user_id"])
        await self._audit(request, "messages_settings", previous={"enabled": prev["enabled"], "retention_days": prev["retention_days"]},
                          new={"enabled": new["enabled"], "retention_days": new["retention_days"]})
        return web.json_response({"ok": True, "settings": new})

    async def messages_clear(self, request: web.Request) -> web.Response:
        """Privacy tool: erase every recorded message that is not preserved as evidence."""
        await self.need(request, "messages.settings")
        guild, db = request["guild"], self.d.bot.db
        body = await self.d._body(request)
        if body.get("confirm") is not True:
            raise self.ApiError(400, "This needs an explicit confirmation.")
        n = await msglog.clear_unpreserved(db, guild.id)
        await self._audit(request, "messages_settings", new={"cleared": n}, reason="Cleared the message log (preserved evidence kept)")
        return web.json_response({"ok": True, "removed": n})

    def _msg_selection(self, body: dict):
        ids, flt = body.get("ids"), body.get("filter")
        if (ids is None) == (flt is None):
            raise self.ApiError(400, "Send either a list of message IDs or a filter.")
        if ids is not None:
            if not isinstance(ids, list) or not ids or len(ids) > msglog.MAX_SELECTION or \
                    any(isinstance(i, bool) or not isinstance(i, (int, str)) for i in ids):
                raise self.ApiError(400, f"Select between 1 and {msglog.MAX_SELECTION} messages.")
            return ids, None
        if not isinstance(flt, dict):
            raise self.ApiError(400, "filter must be an object.")
        f = self._msg_filter(flt)
        if not any(f[k] for k in ("q", "user_id", "channel_id", "case_number", "since", "until")):
            raise self.ApiError(400, "A purge needs at least one filter (member, channel, text or dates).")
        return None, f

    async def messages_preview(self, request: web.Request) -> web.Response:
        await self.need(request, "messages.delete")
        body = await self.d._body(request)
        ids, flt = self._msg_selection(body)
        plan = await msgmanage.build_plan(self.d.bot, request["guild"], ids=ids, flt=flt)
        out = msgmanage.plan_out(plan)
        out["users"] = self.d._users(request["guild"], plan["user_ids"])
        return web.json_response(out)

    async def _case_link(self, guild, v):
        if v in (None, ""):
            return None
        if isinstance(v, bool) or not (isinstance(v, int) or (isinstance(v, str) and v.isdigit())) or not 0 < int(v) < 2 ** 31:
            raise self.ApiError(400, "Invalid case number.")
        if not await self.d.bot.db.fetchval("SELECT COUNT(*) FROM cases WHERE guild_id=? AND number=?", (guild.id, int(v)), 0):
            raise self.ApiError(400, f"Case #{int(v)} doesn't exist in this server.")
        return int(v)

    @staticmethod
    def _msg_reason(v, required: bool):
        r = v.strip() if isinstance(v, str) else ""
        return r[:msglog.MAX_REASON] or None if (r or not required) else ""

    async def messages_delete(self, request: web.Request) -> web.Response:
        await self.need(request, "messages.delete")
        guild, sess = request["guild"], request["session"]
        body = await self.d._body(request)
        ids, flt = self._msg_selection(body)
        if body.get("confirm") is not True:
            raise self.ApiError(400, "Deleting messages needs an explicit confirmation.")
        reason = self._msg_reason(body.get("reason"), True)
        if not reason:
            raise self.ApiError(400, "A reason is required.")
        case = await self._case_link(guild, body.get("case_number"))
        cc = body.get("confirm_count")
        res = await msgmanage.execute(self.d.bot, guild, sess["user_id"], sess.get("name"), ids=ids, flt=flt, reason=reason, case_number=case,
                                      confirm_count=cc if isinstance(cc, int) and not isinstance(cc, bool) else None)
        if res["code"] not in ("ok", "partial"):
            res["error"] = res["message"]                  # the dashboard shows `error` for failed requests
        return web.json_response(res, status=200 if res["code"] in ("ok", "partial") else 409)

    async def messages_preserve(self, request: web.Request) -> web.Response:
        await self.need(request, "messages.preserve")
        guild, db, sess = request["guild"], self.d.bot.db, request["session"]
        body = await self.d._body(request)
        ids, flt = self._msg_selection({"ids": body.get("ids")})
        case = await self._case_link(guild, body.get("case_number"))
        reason = self._msg_reason(body.get("reason"), False)
        rows, _ = await msglog.resolve_selection(db, guild.id, ids=ids, include_deleted=True)
        if not rows:
            raise self.ApiError(404, "None of those messages are in the log.")
        n = await msglog.preserve(db, guild.id, [r["message_id"] for r in rows], sess["user_id"], case, reason)
        same = {r["user_id"] for r in rows}
        await self._audit(request, "message_preserve", target_id=next(iter(same)) if len(same) == 1 else None, case_number=case, reason=reason,
                          new={"count": n, "message_ids": [str(r["message_id"]) for r in rows][:50]})
        return web.json_response({"ok": True, "preserved": n, "message": f"{n} message{'s' if n != 1 else ''} saved as evidence."})

    async def messages_release(self, request: web.Request) -> web.Response:
        await self.need(request, "messages.delete")
        guild, db = request["guild"], self.d.bot.db
        body = await self.d._body(request)
        ids, flt = self._msg_selection({"ids": body.get("ids")})
        reason = self._msg_reason(body.get("reason"), True)
        if not reason:
            raise self.ApiError(400, "A reason is required.")
        n = await msglog.release(db, guild.id, [int(i) for i in ids if str(i).isdigit()])
        await self._audit(request, "message_release", reason=reason, new={"count": n, "message_ids": [str(i) for i in ids][:50]})
        return web.json_response({"ok": True, "released": n, "message": f"{n} message{'s' if n != 1 else ''} released; normal retention applies again."})

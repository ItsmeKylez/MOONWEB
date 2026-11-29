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

from aiohttp import web

from utils import memberintel, modauditlog, modexec, modperms

DAY = 86400
PAGE = 25


class ModApi:
    def __init__(self, dash, api_error):
        self.d = dash                 # the Dashboard (gives us bot, helpers for users / cases)
        self.ApiError = api_error

    def register(self, router, g: str) -> None:
        router.add_get(g + "/mod/me", self.me)
        router.add_get(g + "/mod/overview", self.overview)
        router.add_get(g + "/mod/audit", self.audit)
        router.add_get(g + "/mod/members", self.members)
        router.add_get(g + "/mod/members/{uid}", self.member)
        router.add_get(g + "/mod/permissions", self.perms_get)
        router.add_put(g + "/mod/permissions", self.perms_put)
        router.add_get(g + "/mod/actions", self.actions_info)
        router.add_post(g + "/mod/actions/preview", self.actions_preview)
        router.add_post(g + "/mod/actions/execute", self.actions_execute)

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
        return web.json_response({"tier": tier, "tier_label": modperms.TIER_LABELS.get(tier, tier),
                                  "caps": modperms.capabilities(tier, ov)})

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
                "watchlist": None,
            },
            "not_yet": {"open_reports": 5, "watchlist": 6},     # phase that adds each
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
        for rid, tier in roles.items():
            if not str(rid).isdigit() or guild.get_role(int(rid)) is None or int(rid) == guild.id:
                raise self.ApiError(400, "Unknown role.")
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
        if flt == "watchlist":
            return web.json_response({**base, "total": 0, "items": [], "users": {},
                                      "note": "The watchlist arrives in phase 6, so nobody can be on it yet."})
        inviter = None
        if flt == "invited_by":
            v = (q.get("inviter") or "").strip()
            if not v.isdigit() or len(v) > 19:
                raise self.ApiError(400, "Enter the user ID of the person who invited them.")
            inviter = int(v)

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
        elif flt in ("all", "in_server", "recent"):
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
        if can("messages.view"):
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
            "messages": msg_counts, "notes": note_rows,
            "timeline": timeline, "timeline_truncated": truncated,
            "not_yet": {"messages": 4, "reports": 5, "watchlist": 6, "notes_write": 6},
            "users": users,
        })

    # ------------------------------------------------------------------ Moderation Actions (phase 3a)
    async def actions_info(self, request: web.Request) -> web.Response:
        """What the page may offer: the 19 actions (with whether THIS staff level may run them),
        roles the bot can hand out, voice channels, and the DM / quarantine settings."""
        tier = await self.need(request, "members.view")
        guild, db = request["guild"], self.d.bot.db
        ov = await modperms.get_overrides(db, guild.id)
        cfg = await db.get("guild_config", guild.id)
        qid = cfg.get("quarantine_role")
        qrole = guild.get_role(qid) if qid else None
        me_top = guild.me.top_role
        roles = [{"id": str(r.id), "name": r.name}
                 for r in sorted(guild.roles, key=lambda r: -getattr(r, "position", 0))
                 if r.id != guild.id and not getattr(r, "managed", False) and r < me_top]
        voice = [{"id": str(c.id), "name": c.name}
                 for c in list(getattr(guild, "voice_channels", [])) + list(getattr(guild, "stage_channels", []))]
        return web.json_response({
            "tier": tier, "max_bulk": modexec.MAX_BULK,
            "actions": modexec.catalog(tier, ov),
            "bulk_allowed": modperms.allowed(tier, "actions.high", ov),
            "dm_server_setting": bool(cfg.get("dm_on_punish")),
            "quarantine_role": {"id": str(qrole.id), "name": qrole.name} if qrole else None,
            "roles": roles, "voice_channels": voice,
        })

    async def _action_request(self, request: web.Request):
        """Shared parsing for preview + execute. Returns (action, ids, params, actor, tier, overrides)."""
        body = await self.d._body(request)
        action = body.get("action")
        spec = modexec.SPECS.get(action) if isinstance(action, str) else None
        if spec is None:
            raise self.ApiError(400, "Unknown action.")
        ids, err = modexec.parse_ids(body.get("targets"))
        if err:
            raise self.ApiError(400, err)
        tier = await self.need(request, "actions.high" if len(ids) > 1 else spec.cap)
        params, err = modexec.clean(action, body)
        if err:
            raise self.ApiError(400, err)
        guild, bot = request["guild"], self.d.bot
        actor = await modexec.resolve_actor(bot, guild, request["session"]["user_id"])
        if actor is None:
            raise self.ApiError(403, "You are not a member of this server, so you can't act on it.")
        ov = await modperms.get_overrides(bot.db, guild.id)
        return body, action, ids, params, actor, tier, ov

    async def actions_preview(self, request: web.Request) -> web.Response:
        _, action, ids, params, actor, _tier, _ov = await self._action_request(request)
        data = await modexec.preview(self.d.bot, request["guild"], actor, action, ids, params)
        return web.json_response(data)

    async def actions_execute(self, request: web.Request) -> web.Response:
        body, action, ids, params, actor, tier, ov = await self._action_request(request)
        if body.get("confirm") is not True:
            raise self.ApiError(400, "This action must be confirmed.")
        if len(ids) > 1 and body.get("confirm_count") != len(ids):
            raise self.ApiError(400, "The list changed after the preview. Review it again.")
        results = await modexec.execute(self.d.bot, request["guild"], actor, action, ids, params,
                                        tier=tier, overrides=ov)
        okc = sum(r.ok for r in results)
        return web.json_response({"action": action, "label": modexec.SPECS[action].label,
                                  "results": [r.out() for r in results],
                                  "ok_count": okc, "failed_count": len(results) - okc})

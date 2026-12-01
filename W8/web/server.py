"""Web dashboard for the bot.

Runs inside the bot process (same event loop, same SQLite connection, same
in-memory caches), so a change made on the website takes effect immediately.

Security model
  * Sign in with Discord OAuth2 (scope: identify only).
  * Access to a server = the bot's own `is_admin` rule: Discord administrators,
    the server owner, or holders of the configured admin role.
  * Session cookie is random, HttpOnly and SameSite=Lax; every write request
    must also carry an `X-Requested-With` header, which cross-site forms and
    <img>/<script> tags cannot send.
  * All Discord IDs travel as strings (JavaScript cannot hold 64-bit ints).
"""

from __future__ import annotations

import json
import logging
import os
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlencode, urlparse

import aiohttp
from aiohttp import web

import config
from utils import helpers, modactions, modauditlog, modperms

from . import schema
from .modapi import ModApi
from .selfapi import SelfApi

log = logging.getLogger("dashboard")

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
DISCORD_API = "https://discord.com/api/v10"
COOKIE = "zyn_session"
SESSION_TTL = 7 * 24 * 3600
PAGE_SIZE = 25
IGNORED_KINDS = ("channel", "role", "user")


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        self.status = status
        self.message = message


def _sid(value: Any) -> str | None:
    return str(value) if value else None


def _to_int(value: Any, what: str = "id") -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        raise ApiError(400, f"Invalid {what}.")
    if n <= 0 or n > 2**63 - 1:
        raise ApiError(400, f"Invalid {what}.")
    return n


class Dashboard:
    def __init__(self, bot, *, host: str, port: int, base_url: str,
                 client_id: str, client_secret: str):
        self.bot = bot
        self.host = host
        self.port = port
        self.base_url = base_url.rstrip("/")
        self.client_id = client_id
        self.client_secret = client_secret
        self.secure_cookie = self.base_url.startswith("https://")
        self.sessions: dict[str, dict] = {}
        self._states: dict[str, float] = {}
        self._runner: web.AppRunner | None = None
        self._http: aiohttp.ClientSession | None = None
        self.app = self._build_app()

    # ------------------------------------------------------------------
    #  lifecycle
    # ------------------------------------------------------------------
    def _build_app(self) -> web.Application:
        app = web.Application(middlewares=[self._middleware])
        r = app.router
        r.add_get("/", self.index)
        r.add_static("/static", STATIC_DIR, show_index=False)

        r.add_get("/auth/login", self.auth_login)
        r.add_get("/auth/callback", self.auth_callback)
        r.add_post("/auth/logout", self.auth_logout)

        r.add_get("/api/session", self.api_session)

        g = "/api/guilds/{gid}"
        r.add_get(g + "/meta", self.api_meta)
        r.add_get(g + "/overview", self.api_overview)
        r.add_get(g + "/config/{section}", self.api_config_get)
        r.add_patch(g + "/config/{section}", self.api_config_patch)
        r.add_get(g + "/logs", self.api_logs_get)
        r.add_put(g + "/logs", self.api_logs_put)

        r.add_get(g + "/whitelist", self.api_whitelist_get)
        r.add_post(g + "/whitelist", self.api_whitelist_add)
        r.add_delete(g + "/whitelist/{uid}", self.api_whitelist_del)

        r.add_get(g + "/ignored", self.api_ignored_get)
        r.add_post(g + "/ignored", self.api_ignored_add)
        r.add_delete(g + "/ignored/{kind}/{tid}", self.api_ignored_del)

        r.add_get(g + "/words", self.api_words_get)
        r.add_post(g + "/words", self.api_words_add)
        r.add_delete(g + "/words/{wid}", self.api_words_del)

        r.add_get(g + "/levels/leaderboard", self.api_leaderboard)
        r.add_get(g + "/levels/rewards", self.api_rewards_get)
        r.add_put(g + "/levels/rewards", self.api_rewards_put)
        r.add_delete(g + "/levels/rewards/{level}", self.api_rewards_del)

        r.add_get(g + "/tickets", self.api_tickets)
        r.add_get(g + "/tickets/panels", self.api_panels)
        r.add_get(g + "/tickets/blacklist", self.api_tblack_get)
        r.add_post(g + "/tickets/blacklist", self.api_tblack_add)
        r.add_delete(g + "/tickets/blacklist/{uid}", self.api_tblack_del)

        r.add_get(g + "/cases", self.api_cases)
        r.add_post(g + "/cases/{number}/revoke", self.api_case_revoke)
        r.add_get(g + "/warns", self.api_warns)
        r.add_delete(g + "/warns/{wid}", self.api_warn_del)
        r.add_get(g + "/backups", self.api_backups)

        # Moderation V2 (tier-based access, see utils/modperms.py)
        self.modapi = ModApi(self, ApiError)
        self.modapi.register(r, g)
        self.selfapi = SelfApi(self, ApiError)
        self.selfapi.register(r, g)

        # Zyn Music: per-server settings (guild admins) ...
        r.add_get(g + "/music", self.api_music_get)
        r.add_patch(g + "/music", self.api_music_patch)
        # ... and the shared bot pool (bot owner only; the pool is global, not per server)
        r.add_get("/api/music/ws", self.api_music_ws)
        r.add_get("/api/music/bots", self.api_musicbots_get)
        r.add_post("/api/music/bots", self.api_musicbots_add)
        r.add_patch("/api/music/bots/{bid}", self.api_musicbots_patch)
        r.add_delete("/api/music/bots/{bid}", self.api_musicbots_del)
        r.add_get("/api/music/bots/{bid}/events", self.api_musicbots_events)
        return app

    async def start(self) -> None:
        self._http = aiohttp.ClientSession()
        self._runner = web.AppRunner(self.app, access_log=None)
        await self._runner.setup()
        site = web.TCPSite(self._runner, self.host, self.port)
        await site.start()
        log.info("Dashboard listening on http://%s:%s (public URL %s)",
                 self.host, self.port, self.base_url)

    async def stop(self) -> None:
        hub = getattr(self.bot, "music_hub", None)
        if hub:
            await hub.close_all()
        if self._runner:
            await self._runner.cleanup()
        if self._http:
            await self._http.close()

    # ------------------------------------------------------------------
    #  middleware: errors, auth, CSRF
    # ------------------------------------------------------------------
    @web.middleware
    async def _middleware(self, request: web.Request, handler):
        path = request.path
        try:
            if path.startswith("/api/"):
                if request.method not in ("GET", "HEAD") and \
                        request.headers.get("X-Requested-With") != "zyn-dashboard":
                    raise ApiError(403, "Missing request header.")
                request["session"] = self._session(request)
                if request["session"] is None:
                    raise ApiError(401, "Sign in to continue.")
                gid = request.match_info.get("gid")
                if gid is not None:
                    if path.startswith(f"/api/guilds/{gid}/me/"):
                        # Self-Service Panel: any member of the server, only about themselves
                        request["guild"], request["member"] = await self._authorize_member(request["session"], gid)
                    elif path.startswith(f"/api/guilds/{gid}/mod/"):
                        # Moderation V2: any staff tier may get in; each endpoint then checks its capability
                        request["guild"], request["tier"] = await self._authorize_mod(request["session"], gid)
                    else:
                        request["guild"] = await self._authorize(request["session"], gid)
            response = await handler(request)
        except ApiError as exc:
            response = web.json_response({"error": exc.message}, status=exc.status)
        except web.HTTPException:
            raise
        except Exception:
            log.exception("Unhandled error on %s %s", request.method, path)
            if path.startswith("/api/"):
                response = web.json_response({"error": "Something went wrong on the server."},
                                             status=500)
            else:
                raise
        if getattr(response, "prepared", False):      # a WebSocket / streamed reply: headers are already sent
            return response
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("X-Frame-Options", "DENY")
        if path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    def _session(self, request: web.Request) -> dict | None:
        token = request.cookies.get(COOKIE)
        sess = self.sessions.get(token) if token else None
        if sess is None:
            return None
        if sess["expires"] < time.time():
            self.sessions.pop(token, None)
            return None
        return sess

    async def _member(self, guild, user_id: int):
        member = guild.get_member(user_id)
        if member is None:
            try:
                member = await guild.fetch_member(user_id)
            except Exception:
                return None
        return member

    async def _can_manage(self, guild, user_id: int) -> bool:
        if self.bot.owner_id and user_id == self.bot.owner_id:
            return True
        member = await self._member(guild, user_id)
        return bool(member) and await helpers.is_admin(self.bot, member)

    async def _authorize(self, sess: dict, gid: str):
        guild = self.bot.get_guild(_to_int(gid, "server id"))
        # Same answer for "no such server" and "not allowed": don't leak which
        # servers the bot is in.
        if guild is None or not await self._can_manage(guild, sess["user_id"]):
            raise ApiError(404, "Server not found or you can't manage it.")
        return guild

    async def _authorize_mod(self, sess: dict, gid: str):
        """Moderation V2 routes: returns (guild, tier). Same 404 for "no such server" and "no staff access"."""
        guild = self.bot.get_guild(_to_int(gid, "server id"))
        tier = None
        if guild is not None:
            member = await self._member(guild, sess["user_id"])
            tier = await modperms.tier_for(self.bot, member, user_id=sess["user_id"])
        if guild is None or tier is None:
            raise ApiError(404, "Server not found or you can't manage it.")
        return guild, tier

    async def _authorize_member(self, sess: dict, gid: str):
        """Self-service routes: (guild, member) of the signed-in user. Same 404 for unknown server / not a member."""
        guild = self.bot.get_guild(_to_int(gid, "server id"))
        member = await self._member(guild, sess["user_id"]) if guild is not None else None
        if guild is None or member is None or getattr(member, "bot", False):
            raise ApiError(404, "Server not found or you aren't a member.")
        return guild, member

    @staticmethod
    async def _body(request: web.Request) -> dict:
        try:
            data = await request.json()
        except Exception:
            raise ApiError(400, "Request body must be JSON.")
        if not isinstance(data, dict):
            raise ApiError(400, "Request body must be a JSON object.")
        return data

    # ------------------------------------------------------------------
    #  pages and OAuth
    # ------------------------------------------------------------------
    async def index(self, request: web.Request) -> web.StreamResponse:
        return web.FileResponse(os.path.join(STATIC_DIR, "index.html"))

    def _redirect_uri(self) -> str:
        return self.base_url + "/auth/callback"

    async def auth_login(self, request: web.Request) -> web.StreamResponse:
        now = time.time()
        self._states = {s: t for s, t in self._states.items() if t > now}
        state = secrets.token_urlsafe(24)
        self._states[state] = now + 600
        url = "https://discord.com/oauth2/authorize?" + urlencode({
            "client_id": self.client_id, "response_type": "code",
            "redirect_uri": self._redirect_uri(), "scope": "identify",
            "state": state, "prompt": "none",
        })
        raise web.HTTPFound(url)

    async def auth_callback(self, request: web.Request) -> web.StreamResponse:
        state = request.query.get("state", "")
        code = request.query.get("code")
        if not code or self._states.pop(state, 0) < time.time():
            raise web.HTTPFound("/?login=failed")
        try:
            async with self._http.post(DISCORD_API + "/oauth2/token", data={
                "client_id": self.client_id, "client_secret": self.client_secret,
                "grant_type": "authorization_code", "code": code,
                "redirect_uri": self._redirect_uri(),
            }) as resp:
                if resp.status != 200:
                    log.warning("OAuth token exchange failed: %s", resp.status)
                    raise web.HTTPFound("/?login=failed")
                token = (await resp.json())["access_token"]
            async with self._http.get(DISCORD_API + "/users/@me",
                                      headers={"Authorization": f"Bearer {token}"}) as resp:
                if resp.status != 200:
                    raise web.HTTPFound("/?login=failed")
                user = await resp.json()
        except aiohttp.ClientError:
            raise web.HTTPFound("/?login=failed")

        sid = secrets.token_urlsafe(32)
        self.sessions[sid] = {
            "user_id": int(user["id"]),
            "name": user.get("global_name") or user["username"],
            "avatar": (f"https://cdn.discordapp.com/avatars/{user['id']}/{user['avatar']}.png?size=64"
                       if user.get("avatar") else None),
            "expires": time.time() + SESSION_TTL,
        }
        now = time.time()
        self.sessions = {k: v for k, v in self.sessions.items() if v["expires"] > now}
        resp = web.HTTPFound("/")
        resp.set_cookie(COOKIE, sid, max_age=SESSION_TTL, httponly=True,
                        samesite="Lax", secure=self.secure_cookie, path="/")
        raise resp

    async def auth_logout(self, request: web.Request) -> web.StreamResponse:
        if request.headers.get("X-Requested-With") != "zyn-dashboard":
            raise web.HTTPForbidden()
        token = request.cookies.get(COOKIE)
        self.sessions.pop(token, None)
        resp = web.json_response({"ok": True})
        resp.del_cookie(COOKIE, path="/")
        return resp

    # ------------------------------------------------------------------
    #  helpers for building responses
    # ------------------------------------------------------------------
    def _guild_brief(self, guild) -> dict:
        return {"id": str(guild.id), "name": guild.name,
                "icon": guild.icon.url if getattr(guild, "icon", None) else None,
                "members": guild.member_count or 0}

    def _user_brief(self, guild, uid: int | None) -> dict | None:
        if not uid:
            return None
        member = guild.get_member(uid)
        user = member or self.bot.get_user(uid)
        if user is None:
            return {"id": str(uid), "name": f"Unknown ({uid})", "avatar": None}
        avatar = getattr(user, "display_avatar", None)
        return {"id": str(uid), "name": getattr(user, "display_name", None) or user.name,
                "avatar": avatar.url if avatar else None}

    def _users(self, guild, ids) -> dict[str, dict]:
        return {str(i): self._user_brief(guild, i) for i in set(ids) if i}

    def _log_change(self, request: web.Request, what: str) -> None:
        log.info("%s (%s) changed %s in %s", request["session"]["name"],
                 request["session"]["user_id"], what, request["guild"].id)

    # ------------------------------------------------------------------
    #  session / meta
    # ------------------------------------------------------------------
    async def api_session(self, request: web.Request) -> web.Response:
        sess = request["session"]
        guilds = []
        for guild in self.bot.guilds:
            if await self._can_manage(guild, sess["user_id"]):
                guilds.append({**self._guild_brief(guild), "staff_only": False,
                               "self_service": guild.get_member(sess["user_id"]) is not None})
                continue
            # Moderation V2: staff below admin may enter, but only the Moderation pages (the dashboard's old
            # routes stay admin-only). Cache lookup only: _can_manage above already tried fetching the member.
            member = guild.get_member(sess["user_id"])
            tier = await modperms.tier_for(self.bot, member, user_id=sess["user_id"]) if member else None
            if tier is not None:
                guilds.append({**self._guild_brief(guild), "staff_only": True, "tier": tier,
                               "self_service": member is not None})
            elif member is not None and not getattr(member, "bot", False):
                # plain member: only the Self-Service panel (staff_only kept True so an old UI never shows admin pages)
                guilds.append({**self._guild_brief(guild), "staff_only": True, "member_only": True,
                               "self_service": True})
        guilds.sort(key=lambda g: g["name"].lower())
        invite = ("https://discord.com/oauth2/authorize?" + urlencode({
            "client_id": self.client_id, "scope": "bot applications.commands",
            "permissions": 8}))
        return web.json_response({
            "user": {"id": str(sess["user_id"]), "name": sess["name"], "avatar": sess["avatar"]},
            "guilds": guilds, "invite": invite, "music_admin": self._is_music_admin(sess["user_id"])})

    async def api_meta(self, request: web.Request) -> web.Response:
        guild = request["guild"]
        roles = [{"id": str(r.id), "name": r.name,
                  "color": f"#{r.color.value:06x}" if r.color.value else None,
                  "managed": r.managed}
                 for r in sorted(guild.roles, key=lambda r: -r.position) if r != guild.default_role]
        channels = [{"id": str(c.id), "name": c.name,
                     "category": c.category.name if c.category else None}
                    for c in guild.text_channels]
        categories = [{"id": str(c.id), "name": c.name} for c in guild.categories]
        return web.json_response({
            "guild": self._guild_brief(guild),
            "roles": roles, "channels": channels, "categories": categories,
            "log_categories": [{"key": k, "label": v} for k, v in config.LOG_CATEGORIES.items()],
            "priorities": list(config.PRIORITIES),
            "schema": schema.public_schema(),
        })

    async def api_overview(self, request: web.Request) -> web.Response:
        guild = request["guild"]
        db = self.bot.db
        gid = guild.id
        now = int(time.time())
        week = now - 7 * 86400

        async def count(sql, *params):
            return await db.fetchval(sql, (gid, *params), 0)

        cfgs = {}
        for name in ("antinuke", "antiraid", "antispam", "levels"):
            sec = schema.SECTIONS[name]
            cfgs[name] = bool((await db.get(sec["table"], gid))["enabled"])
        logs = await db.get_log_channels(gid)
        recent = await db.fetchall(
            "SELECT number, action, user_id, moderator_id, reason, created_at, target_name, "
            "moderator_name FROM cases WHERE guild_id=? ORDER BY id DESC LIMIT 6", (gid,))
        return web.json_response({
            "protections": cfgs,
            "log_channels_set": sum(1 for k in logs if k in config.LOG_CATEGORIES), "log_channels_total": len(config.LOG_CATEGORIES),
            "stats": {
                "open_tickets": await count("SELECT COUNT(*) FROM tickets WHERE guild_id=? AND status='open'"),
                "tickets_week": await count("SELECT COUNT(*) FROM tickets WHERE guild_id=? AND opened_at>=?", week),
                "cases_total": await count("SELECT COUNT(*) FROM cases WHERE guild_id=?"),
                "cases_week": await count("SELECT COUNT(*) FROM cases WHERE guild_id=? AND created_at>=?", week),
                "warns_total": await count(
                    "SELECT COUNT(*) FROM warns WHERE guild_id=? AND expired_at IS NULL"),
                "whitelist": len(await db.get_whitelist(gid)),
                "avg_rating": await db.fetchval(
                    "SELECT ROUND(AVG(rating),2) FROM tickets WHERE guild_id=? AND rating IS NOT NULL", (gid,)),
            },
            "recent_cases": [self._case_ids_out(r) for r in recent],
            "users": await self._case_users(guild, recent),
            "bot": {"uptime": self.bot.uptime_seconds, "guilds": len(self.bot.guilds)},
        })

    # ------------------------------------------------------------------
    #  settings sections
    # ------------------------------------------------------------------
    def _section(self, request: web.Request) -> tuple[str, dict]:
        name = request.match_info["section"]
        if name not in schema.SECTIONS:
            raise ApiError(404, "Unknown settings section.")
        return name, schema.SECTIONS[name]

    @staticmethod
    def _out(field: dict, value: Any) -> Any:
        kind = field["kind"]
        if kind == "bool":
            return bool(value)
        if kind in ("role", "channel", "category"):
            return _sid(value)
        if kind == "color":
            return f"#{int(value if value is not None else 0x5865F2):06x}"
        return value

    async def api_config_get(self, request: web.Request) -> web.Response:
        name, sec = self._section(request)
        row = await self.bot.db.get(sec["table"], request["guild"].id)
        values = {k: self._out(f, row.get(k)) for k, f in schema.fields_of(name).items()}
        return web.json_response({"values": values})

    async def api_config_patch(self, request: web.Request) -> web.Response:
        name, sec = self._section(request)
        guild = request["guild"]
        data = (await self._body(request)).get("values")
        if not isinstance(data, dict) or not data:
            raise ApiError(400, "Nothing to save.")
        fields = schema.fields_of(name)
        clean: dict[str, Any] = {}
        try:
            for key, value in data.items():
                if key not in fields:
                    raise ApiError(400, f"Unknown setting: {key}.")
                clean[key] = schema.clean(fields[key], value, guild)
        except schema.ValidationError as exc:
            raise ApiError(422, str(exc))

        # Cross-field rules, checked against the merged result.
        current = await self.bot.db.get(sec["table"], guild.id)
        merged = {**current, **clean}
        if name == "levels" and merged["xp_min"] > merged["xp_max"]:
            raise ApiError(422, "Minimum XP can't be higher than maximum XP.")
        if name == "antispam" and not (
                merged["warn_at"] <= merged["mute_at"] <= merged["kick_at"] <= merged["ban_at"]):
            raise ApiError(422, "Escalation must go warn ≤ mute ≤ kick ≤ ban.")

        await self.bot.db.set(sec["table"], guild.id, **clean)
        self._log_change(request, f"{name} settings ({', '.join(clean)})")
        row = await self.bot.db.get(sec["table"], guild.id)
        return web.json_response(
            {"values": {k: self._out(f, row.get(k)) for k, f in fields.items()}})

    # --- log channels ---------------------------------------------------
    async def api_logs_get(self, request: web.Request) -> web.Response:
        logs = await self.bot.db.get_log_channels(request["guild"].id)
        return web.json_response({"channels": {k: _sid(logs.get(k)) for k in config.LOG_CATEGORIES}})

    async def api_logs_put(self, request: web.Request) -> web.Response:
        guild = request["guild"]
        channels = (await self._body(request)).get("channels")
        if not isinstance(channels, dict):
            raise ApiError(400, "Expected a channels object.")
        valid = {c.id for c in guild.text_channels}
        updates = {}
        for key, value in channels.items():
            if key not in config.LOG_CATEGORIES:
                raise ApiError(400, f"Unknown log category: {key}.")
            if value in (None, ""):
                updates[key] = None
            else:
                cid = _to_int(value, "channel id")
                if cid not in valid:
                    raise ApiError(422, "One of those channels no longer exists.")
                updates[key] = cid
        for key, cid in updates.items():
            await self.bot.db.set_log_channel(guild.id, key, cid)
        self._log_change(request, "log channels")
        return await self.api_logs_get(request)

    # --- whitelist ------------------------------------------------------
    async def api_whitelist_get(self, request: web.Request) -> web.Response:
        guild = request["guild"]
        rows = await self.bot.db.fetchall(
            "SELECT user_id, added_by FROM whitelist WHERE guild_id=?", (guild.id,))
        return web.json_response({
            "items": [{"user": self._user_brief(guild, r["user_id"]),
                       "added_by": self._user_brief(guild, r["added_by"])} for r in rows]})

    async def api_whitelist_add(self, request: web.Request) -> web.Response:
        guild = request["guild"]
        uid = _to_int((await self._body(request)).get("user_id"), "user id")
        await self.bot.db.add_whitelist(guild.id, uid, request["session"]["user_id"])
        self._log_change(request, f"whitelist (+{uid})")
        return await self.api_whitelist_get(request)

    async def api_whitelist_del(self, request: web.Request) -> web.Response:
        await self.bot.db.remove_whitelist(request["guild"].id, _to_int(request.match_info["uid"]))
        self._log_change(request, "whitelist (-)")
        return await self.api_whitelist_get(request)


    # ------------------------------------------------------------------
    #  Zyn Music
    # ------------------------------------------------------------------
    def _is_music_admin(self, user_id: int) -> bool:
        """Who may manage the SHARED music bot pool (tokens, add/remove, every server's sessions): the bot owner,
        plus ids listed in MUSIC_ADMIN_IDS. Server admins only get their own server's settings."""
        extra = {int(x) for x in os.getenv("MUSIC_ADMIN_IDS", "").replace(" ", "").split(",") if x.isdigit()}
        return bool(self.bot.owner_id and user_id == self.bot.owner_id) or user_id in extra

    def _require_music_admin(self, request: web.Request) -> None:
        if not self._is_music_admin(request["session"]["user_id"]):
            raise ApiError(403, "Only the bot owner can manage the music bot pool.")

    def _pool(self):
        pool = getattr(self.bot, "music_pool", None)
        if pool is None:
            raise ApiError(503, "Music is not available.")
        return pool

    def _music_sessions(self, guild_id: int | None = None) -> list[dict]:
        mgr = getattr(self.bot, "music_manager", None)
        out = []
        for sess in (mgr.snapshot() if mgr else []):
            if guild_id is not None and sess["guild_id"] != str(guild_id):
                continue          # a server only ever sees ITS OWN sessions
            g = self.bot.get_guild(int(sess["guild_id"]))
            ch = g.get_channel(int(sess["voice_channel_id"])) if g else None
            q = sess["queue"]
            out.append({**sess, "guild_name": g.name if g else "unknown server",
                        "channel_name": ch.name if ch else "unknown channel",
                        "current": q["current"], "queue_length": q["length"], "loop": q["loop"]})
            out[-1].pop("queue", None)
        return out

    @staticmethod
    def _music_values(cfg: dict) -> dict:
        return {"idle_mode": cfg["idle_mode"], "idle_timeout": cfg["idle_timeout"],
                "default_volume": cfg["default_volume"],
                "dj_role_id": str(cfg["dj_role_id"]) if cfg["dj_role_id"] else None,
                "preferred_bot_id": str(cfg["preferred_bot_id"] or 0)}

    async def api_music_get(self, request: web.Request) -> web.Response:
        guild, pool = request["guild"], self._pool()
        runner = getattr(self.bot, "music_runner", None)
        bots = [{"id": str(b["id"]), "name": b["name"], "availability": b["availability"],
                 "in_server": bool(runner and runner.in_guild(b["id"], guild.id))}
                for b in await pool.list_bots()]            # no discord ids / sessions of other servers
        return web.json_response({"values": self._music_values(await pool.get_settings(guild.id)),
                                  "bots": bots, "sessions": self._music_sessions(guild.id),
                                  "enabled": runner is not None and runner.available,
                                  # why new music requests are refused right now (audio server down / host memory), or null
                                  "unavailable": (getattr(self.bot, "music_monitor", None).gate() if getattr(self.bot, "music_monitor", None) else None)})

    async def api_music_patch(self, request: web.Request) -> web.Response:
        guild, pool = request["guild"], self._pool()
        vals = (await self._body(request)).get("values")
        if not isinstance(vals, dict) or not vals:
            raise ApiError(400, "Nothing to change.")
        changes: dict = {}
        for k, v in vals.items():
            if k == "idle_mode":
                changes[k] = v
            elif k in ("idle_timeout", "default_volume"):
                changes[k] = v
            elif k == "dj_role_id":
                rid = 0 if v in (None, "", "0", 0) else _to_int(v, "role id")
                if rid and guild.get_role(rid) is None:
                    raise ApiError(400, "That role does not exist in this server.")
                changes[k] = rid
            elif k == "preferred_bot_id":
                changes[k] = 0 if v in (None, "", "0", 0) else _to_int(v, "music bot id")
            else:
                raise ApiError(400, f"Unknown setting: {k}")
        cfg, err = await pool.update_settings(guild.id, **changes)
        if err:
            raise ApiError(400, err)
        self._log_change(request, f"music settings ({', '.join(changes)})")
        return web.json_response({"values": self._music_values(cfg)})

    # --- shared pool (owner only) -----------------------------------------
    async def api_musicbots_get(self, request: web.Request) -> web.Response:
        self._require_music_admin(request)
        pool = self._pool()
        sessions = {s["bot_id"]: s for s in self._music_sessions()}
        runner = getattr(self.bot, "music_runner", None)
        bots = []
        for b in await pool.list_bots():
            b["id"] = str(b["id"])
            s = sessions.get(int(b["id"]))
            b["playback"] = None if not s else {k: s[k] for k in (
                "guild_name", "channel_name", "playing", "paused", "current", "queue_length", "idle")}
            b["running"] = bool(runner and int(b["id"]) in runner.clients)
            b["last_error"] = b.get("last_error")
            bots.append(b)
        mon = getattr(self.bot, "music_monitor", None)
        return web.json_response({"bots": bots, "capacity": await pool.capacity(),
                                  "music_enabled": runner is not None and runner.available,
                                  "secret_ok": self._secret_ok(pool),
                                  "health": mon.snapshot() if mon else None,
                                  "running": len(runner.clients) if runner else 0})

    @staticmethod
    def _secret_ok(pool) -> bool:
        try:
            pool.vault
            return True
        except Exception:
            return False

    @staticmethod
    def _log_music(request: web.Request, what: str) -> None:
        log.info("%s (%s) %s", request["session"]["name"], request["session"]["user_id"], what)   # never the token

    async def api_musicbots_add(self, request: web.Request) -> web.Response:
        self._require_music_admin(request)
        body = await self._body(request)
        name, token = body.get("name"), body.get("token")
        if not isinstance(name, str) or not isinstance(token, str):
            raise ApiError(400, "Name and token are required.")
        bot, err = await self._pool().add_bot(name, token, request["session"]["user_id"])
        if err:
            raise ApiError(400, err)
        self._log_music(request, f"added music bot '{bot['name']}'")
        return await self.api_musicbots_get(request)

    def _bid(self, request: web.Request) -> int:
        return _to_int(request.match_info["bid"], "music bot id")

    async def api_musicbots_patch(self, request: web.Request) -> web.Response:
        self._require_music_admin(request)
        pool, bid, body = self._pool(), self._bid(request), await self._body(request)
        uid = request["session"]["user_id"]
        if "enabled" in body:
            if not isinstance(body["enabled"], bool):
                raise ApiError(400, "enabled must be true or false.")
            _b, err = await pool.set_enabled(bid, body["enabled"], uid)
            if err:
                raise ApiError(404, err)
            runner, mgr = getattr(self.bot, "music_runner", None), getattr(self.bot, "music_manager", None)
            if not body["enabled"] and mgr:       # disabling frees any session it holds
                for sess in [x for x in mgr.sessions.values() if x.bot_id == bid]:
                    await mgr.end_session(sess.id, None, "bot disabled by an administrator")
            self._log_music(request, f"{'enabled' if body['enabled'] else 'disabled'} music bot {bid}")
        if "token" in body:
            if not isinstance(body["token"], str):
                raise ApiError(400, "Invalid token.")
            _b, err = await pool.update_token(bid, body["token"], uid)
            if err:
                raise ApiError(400, err)
            self._log_music(request, f"replaced the token of music bot {bid}")
        return await self.api_musicbots_get(request)

    async def api_musicbots_del(self, request: web.Request) -> web.Response:
        self._require_music_admin(request)
        bid, force = self._bid(request), request.query.get("force") == "1"
        mgr = getattr(self.bot, "music_manager", None)
        if force and mgr:
            for sess in [x for x in mgr.sessions.values() if x.bot_id == bid]:
                await mgr.end_session(sess.id, None, "bot removed by an administrator")
        err = await self._pool().remove_bot(bid, force=force, by=request["session"]["user_id"])
        if err:
            raise ApiError(409 if "playing" in err else 404, err)
        self._log_music(request, f"removed music bot {bid}")
        return await self.api_musicbots_get(request)

    async def api_musicbots_events(self, request: web.Request) -> web.Response:
        self._require_music_admin(request)
        bid, pool = self._bid(request), self._pool()
        if not await pool.get_bot(bid):
            raise ApiError(404, "No such music bot.")
        return web.json_response({"events": await pool.list_events(bid, 50)})


    # --- live updates (WebSocket) ---------------------------------------------
    def _hub(self):
        hub = getattr(self.bot, "music_hub", None)
        if hub is None:
            from utils.musichub import MusicHub
            hub = self.bot.music_hub = MusicHub(self._pool())
        return hub

    def _origin_ok(self, request: web.Request) -> bool:
        """Browsers always send Origin on a WebSocket handshake and attach our cookie, so a foreign page could
        otherwise open a socket as the signed-in user. Only our own origin is accepted."""
        origin = request.headers.get("Origin")
        if not origin:
            return True               # not a browser: it cannot ride on someone's cookie
        host = urlparse(origin).netloc
        return host in {urlparse(self.base_url).netloc, request.host}

    async def api_music_ws(self, request: web.Request) -> web.StreamResponse:
        if not self._origin_ok(request):
            raise ApiError(403, "Cross-origin connections are not allowed.")
        sess = request["session"]
        if request.query.get("scope") == "pool":
            self._require_music_admin(request)
            scope, gid = "pool", None
        elif request.query.get("guild"):
            gid = (await self._authorize(sess, request.query["guild"])).id     # same check as every guild route
            scope = "guild"
        else:
            raise ApiError(400, "Say what to watch: ?scope=pool or ?guild=<id>.")
        hub = self._hub()
        err = hub.can_accept(sess["user_id"])
        if err:
            raise ApiError(429, err)
        ws = web.WebSocketResponse(heartbeat=25, max_msg_size=2048)
        await ws.prepare(request)
        client = hub.add(ws, scope, gid, sess["user_id"])
        try:
            await ws.send_json({"type": "hello", "scope": scope})
            async for _msg in ws:      # clients never send anything we act on
                pass
        finally:
            hub.remove(client)
        return ws

    # --- ignored --------------------------------------------------------
    async def api_ignored_get(self, request: web.Request) -> web.Response:
        guild = request["guild"]
        data = await self.bot.db.get_ignored(guild.id)
        out = {"channel": [], "role": [], "user": []}
        for cid in data.get("channel", ()):
            ch = guild.get_channel(cid)
            out["channel"].append({"id": str(cid), "name": ch.name if ch else f"deleted ({cid})"})
        for rid in data.get("role", ()):
            ro = guild.get_role(rid)
            out["role"].append({"id": str(rid), "name": ro.name if ro else f"deleted ({rid})"})
        for uid in data.get("user", ()):
            u = self._user_brief(guild, uid)
            out["user"].append({"id": str(uid), "name": u["name"]})
        return web.json_response(out)

    async def api_ignored_add(self, request: web.Request) -> web.Response:
        guild = request["guild"]
        body = await self._body(request)
        kind = body.get("kind")
        if kind not in IGNORED_KINDS:
            raise ApiError(400, "Kind must be channel, role or user.")
        tid = _to_int(body.get("target_id"), "id")
        if kind == "channel" and guild.get_channel(tid) is None:
            raise ApiError(422, "That channel doesn't exist.")
        if kind == "role" and guild.get_role(tid) is None:
            raise ApiError(422, "That role doesn't exist.")
        await self.bot.db.add_ignored(guild.id, kind, tid)
        self._log_change(request, f"ignored {kind}s")
        return await self.api_ignored_get(request)

    async def api_ignored_del(self, request: web.Request) -> web.Response:
        kind = request.match_info["kind"]
        if kind not in IGNORED_KINDS:
            raise ApiError(400, "Kind must be channel, role or user.")
        await self.bot.db.remove_ignored(request["guild"].id, kind, _to_int(request.match_info["tid"]))
        self._log_change(request, f"ignored {kind}s")
        return await self.api_ignored_get(request)

    # --- filtered words -------------------------------------------------
    def _invalidate_words(self, guild_id: int) -> None:
        for cog in self.bot.cogs.values():
            fn = getattr(cog, "invalidate_words", None)
            if callable(fn):
                fn(guild_id)

    async def api_words_get(self, request: web.Request) -> web.Response:
        rows = await self.bot.db.fetchall(
            "SELECT id, word, is_regex FROM filtered_words WHERE guild_id=? ORDER BY word",
            (request["guild"].id,))
        return web.json_response({"items": [
            {"id": r["id"], "word": r["word"], "is_regex": bool(r["is_regex"])} for r in rows]})

    async def api_words_add(self, request: web.Request) -> web.Response:
        body = await self._body(request)
        word = body.get("word")
        is_regex = bool(body.get("is_regex"))
        if not isinstance(word, str) or not word.strip():
            raise ApiError(422, "Enter a word or pattern.")
        word = word.strip().lower()[:200]
        if is_regex:
            try:
                re.compile(word)
            except re.error as exc:
                raise ApiError(422, f"Invalid pattern: {exc}.")
        gid = request["guild"].id
        total = await self.bot.db.fetchval(
            "SELECT COUNT(*) FROM filtered_words WHERE guild_id=?", (gid,), 0)
        if total >= 500:
            raise ApiError(422, "The filter is limited to 500 entries.")
        await self.bot.db.execute(
            "INSERT INTO filtered_words (guild_id, word, is_regex) VALUES (?,?,?)",
            (gid, word, int(is_regex)))
        self._invalidate_words(gid)
        self._log_change(request, "filtered words")
        return await self.api_words_get(request)

    async def api_words_del(self, request: web.Request) -> web.Response:
        gid = request["guild"].id
        await self.bot.db.execute("DELETE FROM filtered_words WHERE guild_id=? AND id=?",
                                  (gid, _to_int(request.match_info["wid"])))
        self._invalidate_words(gid)
        self._log_change(request, "filtered words")
        return await self.api_words_get(request)

    # --- levels ---------------------------------------------------------
    async def api_leaderboard(self, request: web.Request) -> web.Response:
        guild = request["guild"]
        page = max(1, int(request.query.get("page", 1) or 1))
        total = await self.bot.db.fetchval(
            "SELECT COUNT(*) FROM levels WHERE guild_id=?", (guild.id,), 0)
        rows = await self.bot.db.fetchall(
            "SELECT user_id, xp, level FROM levels WHERE guild_id=? ORDER BY xp DESC LIMIT ? OFFSET ?",
            (guild.id, PAGE_SIZE, (page - 1) * PAGE_SIZE))
        return web.json_response({
            "total": total, "page": page, "page_size": PAGE_SIZE,
            "items": [{"user": self._user_brief(guild, r["user_id"]), "xp": r["xp"],
                       "level": r["level"]} for r in rows]})

    async def api_rewards_get(self, request: web.Request) -> web.Response:
        guild = request["guild"]
        rows = await self.bot.db.fetchall(
            "SELECT level, role_id FROM level_rewards WHERE guild_id=? ORDER BY level", (guild.id,))
        items = []
        for r in rows:
            role = guild.get_role(r["role_id"])
            items.append({"level": r["level"], "role_id": str(r["role_id"]),
                          "role_name": role.name if role else "Deleted role"})
        return web.json_response({"items": items})

    async def api_rewards_put(self, request: web.Request) -> web.Response:
        guild = request["guild"]
        body = await self._body(request)
        level = body.get("level")
        if isinstance(level, bool) or not isinstance(level, int) or not 1 <= level <= 500:
            raise ApiError(422, "Level must be a whole number from 1 to 500.")
        role_id = _to_int(body.get("role_id"), "role id")
        if guild.get_role(role_id) is None:
            raise ApiError(422, "That role doesn't exist.")
        await self.bot.db.execute(
            "INSERT INTO level_rewards (guild_id, level, role_id) VALUES (?,?,?) "
            "ON CONFLICT(guild_id, level) DO UPDATE SET role_id=excluded.role_id",
            (guild.id, level, role_id))
        self._log_change(request, "level rewards")
        return await self.api_rewards_get(request)

    async def api_rewards_del(self, request: web.Request) -> web.Response:
        await self.bot.db.execute("DELETE FROM level_rewards WHERE guild_id=? AND level=?",
                                  (request["guild"].id, _to_int(request.match_info["level"])))
        self._log_change(request, "level rewards")
        return await self.api_rewards_get(request)

    # --- tickets --------------------------------------------------------
    async def api_tickets(self, request: web.Request) -> web.Response:
        guild = request["guild"]
        q = request.query
        page = max(1, int(q.get("page", 1) or 1))
        where, params = ["guild_id=?"], [guild.id]
        if q.get("status") in ("open", "closed", "deleted"):
            where.append("status=?")
            params.append(q["status"])
        if q.get("user"):
            where.append("user_id=?")
            params.append(_to_int(q["user"], "user id"))
        clause = " AND ".join(where)
        total = await self.bot.db.fetchval(f"SELECT COUNT(*) FROM tickets WHERE {clause}", params, 0)
        rows = await self.bot.db.fetchall(
            f"SELECT number, user_id, category_name, claimed_by, priority, status, opened_at, "
            f"closed_at, close_reason, rating, feedback, first_reply FROM tickets WHERE {clause} "
            f"ORDER BY id DESC LIMIT ? OFFSET ?", (*params, PAGE_SIZE, (page - 1) * PAGE_SIZE))
        ids = [r["user_id"] for r in rows] + [r["claimed_by"] for r in rows]
        return web.json_response({"total": total, "page": page, "page_size": PAGE_SIZE,
                                  "items": rows, "users": self._users(guild, ids)})

    async def api_panels(self, request: web.Request) -> web.Response:
        guild = request["guild"]
        panels = await self.bot.db.fetchall(
            "SELECT id, name, title, style, channel_id, message_id FROM ticket_panels "
            "WHERE guild_id=? ORDER BY id", (guild.id,))
        cats = await self.bot.db.fetchall(
            "SELECT panel_id, label, emoji, description FROM ticket_categories "
            "WHERE guild_id=? ORDER BY position, id", (guild.id,))
        out = []
        for p in panels:
            ch = guild.get_channel(p["channel_id"]) if p["channel_id"] else None
            out.append({"id": p["id"], "name": p["name"], "title": p["title"], "style": p["style"],
                        "channel": ch.name if ch else None, "published": bool(p["message_id"]),
                        "categories": [c for c in cats if c["panel_id"] == p["id"]]})
        return web.json_response({"items": out})

    async def api_tblack_get(self, request: web.Request) -> web.Response:
        guild = request["guild"]
        rows = await self.bot.db.fetchall(
            "SELECT user_id, reason, added_by FROM ticket_blacklist WHERE guild_id=?", (guild.id,))
        return web.json_response({"items": [
            {"user": self._user_brief(guild, r["user_id"]), "reason": r["reason"],
             "added_by": self._user_brief(guild, r["added_by"])} for r in rows]})

    async def api_tblack_add(self, request: web.Request) -> web.Response:
        body = await self._body(request)
        uid = _to_int(body.get("user_id"), "user id")
        reason = (body.get("reason") or "").strip()[:200] or None
        await self.bot.db.execute(
            "INSERT INTO ticket_blacklist (guild_id, user_id, reason, added_by) VALUES (?,?,?,?) "
            "ON CONFLICT(guild_id, user_id) DO UPDATE SET reason=excluded.reason",
            (request["guild"].id, uid, reason, request["session"]["user_id"]))
        self._log_change(request, "ticket blacklist")
        return await self.api_tblack_get(request)

    async def api_tblack_del(self, request: web.Request) -> web.Response:
        await self.bot.db.execute("DELETE FROM ticket_blacklist WHERE guild_id=? AND user_id=?",
                                  (request["guild"].id, _to_int(request.match_info["uid"])))
        self._log_change(request, "ticket blacklist")
        return await self.api_tblack_get(request)

    # --- moderation -----------------------------------------------------
    # Discord IDs no caben en un numero de JavaScript: viajan como texto. El
    # moderador 0 significa "no identificado" y viaja como null.
    @staticmethod
    def _case_ids_out(row: dict) -> dict:
        out = dict(row)
        out["user_id"] = _sid(row["user_id"])
        out["moderator_id"] = _sid(row["moderator_id"])
        return out

    async def _case_users(self, guild, rows) -> dict[str, dict]:
        """Nombre/avatar de miembros y moderadores. Si ya no se conocen (se
        fueron, o no estan en cache) se usa el nombre guardado en el caso."""
        ids = {r["user_id"] for r in rows} | {r["moderator_id"] for r in rows}
        users = self._users(guild, ids)
        saved = {}
        for r in rows:
            saved.setdefault(r["user_id"], r.get("target_name"))
            if r["moderator_id"]:
                saved.setdefault(r["moderator_id"], r.get("moderator_name"))
        for uid in ids:
            u = users.get(str(uid))
            if u is not None and u["name"].startswith("Unknown (") and saved.get(uid):
                u["name"] = saved[uid]
        return users

    @staticmethod
    def _query_int(value, what: str, *, default=None, minimum: int | None = None) -> int | None:
        if value in (None, ""):
            return default
        try:
            n = int(value)
        except (TypeError, ValueError):
            raise ApiError(400, f"Invalid {what}.")
        if minimum is not None and n < minimum or n > 10**7:
            raise ApiError(400, f"Invalid {what}.")
        return n

    @staticmethod
    def _query_day(value, tz_minutes: int, *, end: bool = False) -> int | None:
        """'YYYY-MM-DD' (dia del navegador) -> segundo UTC de inicio del dia,
        o del dia siguiente si `end` (limite superior exclusivo)."""
        if not value:
            return None
        try:
            day = datetime.strptime(value, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except ValueError:
            raise ApiError(400, "Invalid date. Use YYYY-MM-DD.")
        if end:
            day += timedelta(days=1)
        # tz = getTimezoneOffset() de JavaScript: UTC - hora local, en minutos.
        return int(day.timestamp()) + tz_minutes * 60

    def _cached_name_ids(self, guild, text: str, limit: int = 50) -> list[int]:
        """IDs de miembros en cache cuyo nombre contiene `text` (para buscar
        por nombre aunque el caso no lo tenga guardado)."""
        needle = text.strip().lower()
        if not needle or len(needle) < 2:
            return []
        found = []
        for m in guild.members:
            names = (getattr(m, "display_name", None), getattr(m, "name", None),
                     getattr(m, "global_name", None))
            if any(n and needle in n.lower() for n in names):
                found.append(m.id)
                if len(found) >= limit:
                    break
        return found

    async def api_cases(self, request: web.Request) -> web.Response:
        guild = request["guild"]
        q = request.query
        page = self._query_int(q.get("page"), "page", default=1, minimum=1)
        filters: dict[str, Any] = {}
        if q.get("user"):
            filters["user_id"] = _to_int(q["user"], "user id")
        if q.get("action"):
            if q["action"] not in modactions.FILTER_ACTIONS:
                raise ApiError(400, "Unknown action type.")
            filters["action"] = q["action"]
        if q.get("status"):
            if q["status"] not in modactions.STATUSES:
                raise ApiError(400, "Unknown status.")
            filters["status"] = q["status"]
        mod = q.get("moderator")
        if mod == "unknown":
            filters["unknown_moderator"] = True
        elif mod:
            filters["moderator_id"] = _to_int(mod, "moderator id")
        tz = self._query_int(q.get("tz"), "time zone", default=0)
        if abs(tz) > 14 * 60:
            raise ApiError(400, "Invalid time zone.")
        since = self._query_day(q.get("from"), tz)
        until = self._query_day(q.get("to"), tz, end=True)
        if since is not None:
            filters["since"] = since
        if until is not None:
            filters["until"] = until
        text = (q.get("q") or "").strip()[:100]
        if text:
            filters["text"] = text
            filters["name_ids"] = self._cached_name_ids(guild, text)
        member = (q.get("member") or "").strip()[:100]
        if member:
            if member.isdigit() and len(member) <= 19:
                filters["user_id"] = _to_int(member, "member id")
            else:
                filters["member_text"] = member
                filters["member_ids"] = self._cached_name_ids(guild, member)

        rows, total = await modactions.list_cases(self.bot.db, guild.id, page,
                                                  PAGE_SIZE, **filters)
        now = int(time.time())
        items = []
        for r in rows:
            member_obj = guild.get_member(r["user_id"]) if r["action"] == "timeout" else None
            status = modactions.effective_status(r, now, member_obj)
            item = self._case_ids_out(r)
            item.update({
                "status": status,
                "quick_action": modactions.quick_action(r, status),
                "permanent": r["action"] == "ban",
                "voided": bool(r.get("voided_at")),
            })
            item.pop("voided_at", None)
            items.append(item)
        mods = await self.bot.db.fetchall(
            "SELECT moderator_id, MAX(moderator_name) AS name, COUNT(*) AS n FROM cases "
            "WHERE guild_id=? AND moderator_id<>0 GROUP BY moderator_id "
            "ORDER BY n DESC LIMIT 100", (guild.id,))
        mod_rows = [{"user_id": 0, "moderator_id": m["moderator_id"], "target_name": None,
                     "moderator_name": m["name"]} for m in mods]
        users = await self._case_users(guild, rows + mod_rows)
        return web.json_response({
            "total": total, "page": page, "page_size": PAGE_SIZE,
            "items": items, "users": users,
            "actions": list(modactions.FILTER_ACTIONS), "statuses": list(modactions.STATUSES),
            "moderators": [str(m["moderator_id"]) for m in mods],
            "unknown_moderators": bool(await self.bot.db.fetchval(
                "SELECT 1 FROM cases WHERE guild_id=? AND moderator_id=0 LIMIT 1",
                (guild.id,), 0)),
            "unknown_label": helpers.UNKNOWN_ACTOR,
        })

    async def api_case_revoke(self, request: web.Request) -> web.Response:
        """Quick action: deshace el ban / timeout de un caso.

        El servidor decide todo: autoriza al usuario del panel (otra vez, aparte
        del middleware), saca el objetivo del caso guardado y aplica jerarquia y
        permisos del bot. El navegador solo manda el numero de caso y el motivo."""
        number = _to_int(request.match_info["number"], "case number")
        body = await self._body(request)
        sess = request["session"]
        res = await modactions.revoke_from_dashboard(
            self.bot, request["guild"], number, sess["user_id"], sess["name"], body.get("reason"))
        if res.ok:
            try:
                row = await self.bot.db.fetchone(
                    "SELECT user_id, action, target_name FROM cases WHERE guild_id=? AND number=?",
                    (request["guild"].id, number))
                await modauditlog.record(
                    self.bot.db, request["guild"].id, sess["user_id"],
                    "unban" if row and row["action"] in ("ban", "tempban") else "untimeout",
                    actor_name=sess["name"], target_id=row["user_id"] if row else None,
                    target_name=row["target_name"] if row else None, case_number=res.case_number,
                    reason=body.get("reason"), previous={"case": number, "status": "active"},
                    new={"status": "reverted"})
            except Exception:
                log.exception("mod_audit write failed (revoke)")
        data = {"ok": res.ok, "code": res.code, "case_number": res.case_number,
                "message": res.message}
        if not res.ok:
            data["error"] = res.message
        return web.json_response(data, status=res.http)

    async def api_warns(self, request: web.Request) -> web.Response:
        guild = request["guild"]
        q = request.query
        page = max(1, int(q.get("page", 1) or 1))
        where, params = ["guild_id=?"], [guild.id]
        if q.get("user"):
            where.append("user_id=?")
            params.append(_to_int(q["user"], "user id"))
        clause = " AND ".join(where)
        total = await self.bot.db.fetchval(f"SELECT COUNT(*) FROM warns WHERE {clause}", params, 0)
        rows = await self.bot.db.fetchall(
            f"SELECT id, user_id, moderator_id, reason, created_at, expired_at FROM warns WHERE {clause} "
            f"ORDER BY id DESC LIMIT ? OFFSET ?", (*params, PAGE_SIZE, (page - 1) * PAGE_SIZE))
        ids = [r["user_id"] for r in rows] + [r["moderator_id"] for r in rows]
        return web.json_response({"total": total, "page": page, "page_size": PAGE_SIZE,
                                  "items": rows, "users": self._users(guild, ids)})

    async def api_warn_del(self, request: web.Request) -> web.Response:
        wid = _to_int(request.match_info["wid"])
        gid = request["guild"].id
        row = await self.bot.db.fetchone("SELECT * FROM warns WHERE guild_id=? AND id=?", (gid, wid))
        await self.bot.db.execute("DELETE FROM warns WHERE guild_id=? AND id=?", (gid, wid))
        if row:
            sess = request["session"]
            try:
                await modauditlog.record(self.bot.db, gid, sess["user_id"], "warn_remove",
                                         actor_name=sess["name"], target_id=row["user_id"], previous=row)
            except Exception:
                log.exception("mod_audit write failed (warn removal)")
        self._log_change(request, "warnings (removed one)")
        return web.json_response({"ok": True})

    async def api_backups(self, request: web.Request) -> web.Response:
        guild = request["guild"]
        rows = await self.bot.db.fetchall(
            "SELECT id, name, data, created_at, created_by FROM backups WHERE guild_id=? "
            "ORDER BY id DESC LIMIT 50", (guild.id,))
        items = []
        for r in rows:
            try:
                data = json.loads(r["data"])
            except ValueError:
                data = {}
            items.append({"id": r["id"], "name": r["name"], "created_at": r["created_at"],
                          "by": self._user_brief(guild, r["created_by"]),
                          "roles": len(data.get("roles", [])) if isinstance(data, dict) else 0,
                          "channels": len(data.get("channels", [])) if isinstance(data, dict) else 0,
                          "categories": len(data.get("categories", [])) if isinstance(data, dict) else 0})
        return web.json_response({"items": items})

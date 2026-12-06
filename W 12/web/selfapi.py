"""Self-Service Panel API (Feature 1).

Member routes live under /api/guilds/{gid}/me/... . The middleware (web/server.py) has already checked that the
signed-in Discord user is a MEMBER of that server and put the live Discord member in request["member"].
Rule: the acting user is ALWAYS request["session"]["user_id"] / request["member"]; no body, query or path value
can name another user. Staff handling of requests lives in web/modapi.py (/mod/requests, cap requests.handle).
"""
from __future__ import annotations

from aiohttp import web

from utils import appeals as appeals_core, onboarding as onboarding_core, selfservice as ss


class SelfApi:
    def __init__(self, dash, api_error):
        self.d = dash
        self.ApiError = api_error

    def register(self, router, g: str) -> None:
        router.add_get(g + "/me/profile", self.profile)
        router.add_get(g + "/me/prefs", self.prefs_get)
        router.add_put(g + "/me/prefs", self.prefs_put)
        router.add_delete(g + "/me/prefs", self.prefs_reset)
        router.add_get(g + "/me/roles", self.roles_get)
        router.add_post(g + "/me/roles", self.roles_change)
        router.add_get(g + "/me/requestable-roles", self.requestable)
        router.add_get(g + "/me/requests", self.requests_list)
        router.add_post(g + "/me/requests", self.requests_create)
        router.add_post(g + "/me/requests/{rid}/cancel", self.requests_cancel)
        router.add_get(g + "/me/history", self.history)
        router.add_get(g + "/me/onboarding", self.onboarding)
        router.add_post(g + "/me/appeals", self.appeal_submit)

    def _err(self, status, msg):
        return self.ApiError(status, msg)

    def _rid(self, request) -> int:
        try:
            n = int(request.match_info["rid"])
        except (KeyError, ValueError):
            raise self._err(404, "Request not found.")
        if n <= 0 or n > 2**63 - 1:
            raise self._err(404, "Request not found.")
        return n

    @property
    def bot(self):
        return self.d.bot

    async def profile(self, request):
        data = await ss.profile(self.bot, request["guild"], request["member"])
        data["prefs"] = await ss.get_prefs(self.bot.db, request["guild"].id, request["member"].id)
        return web.json_response(data)

    async def prefs_get(self, request):
        return web.json_response(await ss.get_prefs(self.bot.db, request["guild"].id, request["member"].id))

    async def prefs_put(self, request):
        data = await self.d._body(request)
        res, err = await ss.set_prefs(self.bot.db, request["guild"].id, request["member"].id, data)
        if err:
            raise self._err(400, err)
        return web.json_response(res)

    async def prefs_reset(self, request):
        return web.json_response(await ss.reset_prefs(self.bot.db, request["guild"].id, request["member"].id))

    async def roles_get(self, request):
        return web.json_response({"menus": [
            {**m, "options": [{**o, "role_id": str(o["role_id"])} for o in m["options"]]}
            for m in await ss.selfrole_menus(self.bot, request["guild"], request["member"])]})

    async def roles_change(self, request):
        data = await self.d._body(request)
        try:
            role_id = int(data.get("role_id"))
        except (TypeError, ValueError):
            raise self._err(400, "Invalid role.")
        if not isinstance(data.get("add"), bool):
            raise self._err(400, "add must be true or false.")
        ok, err, status = await ss.change_role(self.bot, request["guild"], request["member"], role_id, data["add"])
        if not ok:
            raise self._err(status, err)
        return web.json_response({"ok": True, "has": data["add"]})

    async def requestable(self, request):
        return web.json_response({"roles": await ss.requestable_roles(self.bot, request["guild"], request["member"])})

    async def requests_list(self, request):
        return web.json_response({"requests": await ss.list_own(self.bot, request["guild"], request["member"].id),
                                  "max_open": ss.MAX_OPEN})

    async def requests_create(self, request):
        data = await self.d._body(request)
        row, err, status = await ss.create_request(self.bot, request["guild"], request["member"], data)
        if err:
            raise self._err(status, err)
        return web.json_response(row, status=201)

    async def requests_cancel(self, request):
        row, err, status = await ss.cancel_own(self.bot, request["guild"], request["member"].id, self._rid(request))
        if err:
            raise self._err(status, err)
        return web.json_response(row)

    async def onboarding(self, request):
        """Feature 4C: the signed-in member's OWN onboarding checklist (derived from their live roles; no user id is read from the request)."""
        return web.json_response(await onboarding_core.member_progress(self.bot, request["guild"], request["member"]))

    async def history(self, request):
        return web.json_response(await ss.my_history(self.bot, request["guild"], request["member"].id))

    async def appeal_submit(self, request):
        data = await self.d._body(request)
        try:
            number = int(data.get("case_number"))
        except (TypeError, ValueError):
            raise self._err(400, "Invalid case number.")
        text = data.get("reason")
        if not isinstance(text, str):
            raise self._err(400, "Write your appeal.")
        appeal, err = await appeals_core.submit(self.bot, request["guild"], request["member"], number, text)
        if err:
            raise self._err(400, err)
        return web.json_response({"id": appeal["id"], "case_number": appeal["case_number"],
                                  "status": appeal["status"]}, status=201)

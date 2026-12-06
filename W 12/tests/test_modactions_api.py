"""Moderation V2 / Phase 3a: /mod/actions endpoints (tier gating, preview, confirm, execute, context).
Discord/aiohttp are FAKED (stubs.py), SQLite is real.  Run:  python tests/test_modactions_api.py"""
import asyncio, json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from modfakes import *  # noqa
import discord
from database import Database
from utils import modperms, modexec
from web import server as srv
from web.modapi import ModApi

passed = failed = 0
def check(name, cond, extra=""):
    global passed, failed
    if cond: passed += 1; print("  ok  ", name)
    else: failed += 1; print("  FAIL", name, extra)

class Dash:
    def __init__(self, bot): self.bot = bot
    async def _body(self, request): return request.body
    async def _member(self, guild, uid): return guild.get_member(uid)
class Req(dict):
    def __init__(self, guild, tier, uid=100, body=None, query=None):
        super().__init__(guild=guild, tier=tier, session={"user_id": uid, "name": f"u{uid}"}); self.body, self.query = body or {}, query or {}
async def status(coro):
    try: r = await coro
    except srv.ApiError as e: return e.status, {"error": str(e)}
    return getattr(r, "status", 200), r.data
async def count(db, t, w="1=1"): return await db.fetchval(f"SELECT COUNT(*) FROM {t} WHERE guild_id=1 AND {w}", (), 0)

async def main():
    db = Database(os.path.join(tempfile.mkdtemp(), "t.db")); await db.connect()
    g = Guild(); bot = Bot(db, g); api = ModApi(Dash(bot), srv.ApiError)
    boss = g.add(100, "boss", [g.r_admin]); modg = g.add(101, "modguy", [g.r_mod])
    g.add(200, "alice", [g.r_vip]); g.add(201, "bob", [g.r_vip]); g.add(202, "carl", [g.r_low]); g.add(203, "dana", [g.r_low])
    await db.set("guild_config", 1, quarantine_role=14, dm_on_punish=0)
    B = lambda **k: k

    print("catalog + tier gating")
    check("readonly: 403", (await status(api.actions_catalog(Req(g, "readonly"))))[0] == 403)
    check("no tier: 403", (await status(api.actions_catalog(Req(g, None))))[0] == 403)
    st, c = await status(api.actions_catalog(Req(g, "trial")))
    keys = {a["key"] for a in c["actions"]}
    check("trial sees only the low-tier actions, no bulk", keys == {"warn", "timeout", "untimeout", "nickname", "nickname_reset", "voice_disconnect"} and c["bulk"] is False)
    st, c = await status(api.actions_catalog(Req(g, "senior")))
    check("senior sees all 17 + bulk + limits", len(c["actions"]) == 17 and c["bulk"] and c["max_targets"] == 25)
    check("catalog: assignable roles exclude @everyone / managed / above the bot", {r["name"] for r in c["roles"]} == {"Mod", "VIP", "Low", "Quarantine"} and c["roles"][0]["name"] == "Mod")
    check("catalog: quarantine role, dm default, bot perms", c["quarantine_role"]["name"] == "Quarantine" and c["dm_default"] is False and c["bot_perms"]["ban_members"] is True)
    await modperms.set_override(db, 1, "actions.low", "senior")
    check("server override raises the bar: trial now 403", (await status(api.actions_catalog(Req(g, "trial"))))[0] == 403)
    await modperms.set_override(db, 1, "actions.low", None)

    print("preview")
    pre = [await count(db, "cases"), await count(db, "warns"), await count(db, "mod_audit")]
    st, p = await status(api.actions_preview(Req(g, "senior", body=B(action="timeout", targets=["200", "100", "999"], params={"duration": "1h"}, reason="spamming"))))
    post = [await count(db, "cases"), await count(db, "warns"), await count(db, "mod_audit")]
    check("preview: nothing written", pre == post and st == 200)
    check("preview: per-target verdicts", p["ok"] and p["eligible"] == 1 and p["skipped"] == 2 and [t["ok"] for t in p["targets"]] == [True, False, False])
    st, p = await status(api.actions_preview(Req(g, "senior", body=B(action="warn", targets=["200"], reason=""))))
    check("preview: invalid input reported inline (200, ok false, readable error)", st == 200 and not p["ok"] and "reason" in p["error"].lower())
    check("unknown action: 400", (await status(api.actions_preview(Req(g, "senior", body=B(action="nuke", targets=["200"])))))[0] == 400)
    check("action name of the wrong type: 400", (await status(api.actions_preview(Req(g, "senior", body=B(action=["warn"], targets=["200"])))))[0] == 400)
    check("trial can't preview a high-tier action", (await status(api.actions_preview(Req(g, "trial", uid=101, body=B(action="ban", targets=["200"], reason="abc")))))[0] == 403)
    check("trial can't preview a bulk action even for a low-tier action", (await status(api.actions_preview(Req(g, "trial", uid=101, body=B(action="warn", targets=["200", "201"], reason="abc")))))[0] == 403)
    check("actor not in the server (and not the bot owner): 403", (await status(api.actions_preview(Req(g, "senior", uid=31337, body=B(action="warn", targets=["200"], reason="abc")))))[0] == 403)

    print("execute")
    st, r = await status(api.actions_execute(Req(g, "senior", body=B(action="warn", targets=["200"], reason="bad words"))))
    check("execute without confirm:true -> 400, nothing done", st == 400 and await count(db, "warns") == 0)
    st, r = await status(api.actions_execute(Req(g, "senior", body=B(action="warn", targets=["200"], reason="bad words", confirm="true"))))
    check("confirm must be the boolean true (string 'true' refused)", st == 400 and await count(db, "warns") == 0)
    st, r = await status(api.actions_execute(Req(g, "trial", uid=101, body=B(action="warn", targets=["200"], reason="bad words", confirm=True, dm=False))))
    c1 = await db.fetchone("SELECT * FROM cases WHERE user_id=200 AND action='warn'")
    check("trial executes a low-tier action: warning + case by THAT moderator + audit", st == 200 and r["ok"] and c1["moderator_id"] == 101 and c1["source"] == "dashboard"
          and (await db.fetchone("SELECT actor_id FROM mod_audit WHERE action='warn'"))["actor_id"] == 101)
    st, r = await status(api.actions_execute(Req(g, "trial", uid=101, body=B(action="ban", targets=["200"], reason="abc", confirm=True))))
    check("trial can't execute ban (403), nothing banned", st == 403 and not g.banned)
    st, r = await status(api.actions_execute(Req(g, "senior", body=B(action="ban", targets=["201"], params={"delete_hours": 1}, reason="alt", confirm=True))))
    check("senior bans: 200, banned on Discord, case + audit", st == 200 and r["ok"] and 201 in g.banned and await count(db, "mod_audit", "action='ban'") == 1)
    st, r = await status(api.actions_execute(Req(g, "senior", body=B(action="timeout", targets=["202", "203"], params={"duration": "1h"}, reason="bulk", confirm=True))))
    check("bulk without confirm_count -> 409 stale, nothing done", st == 409 and r["code"] == "stale" and await count(db, "cases", "action='timeout'") == 0)
    st, r = await status(api.actions_execute(Req(g, "senior", body=B(action="timeout", targets=["202", "203"], params={"duration": "1h"}, reason="bulk", confirm=True, confirm_count=2))))
    check("bulk with the right confirm_count: both done", st == 200 and r["summary"]["applied"] == 2 and await count(db, "cases", "action='timeout'") == 2)
    st, r = await status(api.actions_execute(Req(g, "senior", body=B(action="timeout", targets=["100"], params={"duration": "1h"}, reason="self", confirm=True))))
    check("nothing eligible -> 409", st == 409 and r["code"] == "nothing")
    st, r = await status(api.actions_execute(Req(g, "senior", body=B(action="timeout", targets=["200"], params={"duration": "99d"}, reason="too long", confirm=True))))
    check("invalid parameters -> 400 with a message", st == 400 and "28d" in r["error"].replace(" ", "") or "longer" in r["error"])
    g.me.guild_permissions = Perms()
    st, r = await status(api.actions_execute(Req(g, "senior", body=B(action="kick", targets=["202"], reason="nope nope", confirm=True))))
    g.me.guild_permissions = Perms(**FULL)
    check("bot missing a permission -> 403 with the permission named", st == 403 and "Kick Members" in r["error"])
    st, r = await status(api.actions_execute(Req(g, "senior", body=B(action="warn", targets=["200"], reason="no dm key", confirm=True, dm="yes"))))
    check("non-boolean dm is ignored (server default), not an error", st == 200)

    print("context")
    st, x = await status(api.actions_context(Req(g, "trial", uid=101, query={"user": "200"})))
    check("context: identity, roles, active warnings listed", st == 200 and x["in_server"] and x["member"]["name"] == "Alice" or x["member"]["name"] == "alice")
    check("context: warnings come from this member only", len(x["warnings"]) == 2 and all("id" in w for w in x["warnings"]))
    st, x = await status(api.actions_context(Req(g, "senior", query={"user": "201"})))
    check("context: banned user -> banned true", x["banned"] is True)
    st, x = await status(api.actions_context(Req(g, "senior", query={"user": "202"})))
    check("context: timed out flag", x["timed_out_until"] is not None and x["banned"] is False and x["quarantined"] is False)
    check("context: unknown user 404, bad id 400, readonly 403", (await status(api.actions_context(Req(g, "senior", query={"user": "98765432109876543"}))))[0] == 404
          and (await status(api.actions_context(Req(g, "senior", query={"user": "x"}))))[0] == 400 and (await status(api.actions_context(Req(g, "readonly", query={"user": "200"}))))[0] == 403)
    print(f"\n{passed} ok, {failed} failed" + ("  [stubs]" if STUB_DISCORD else ""))
    sys.exit(1 if failed else 0)
asyncio.run(main())

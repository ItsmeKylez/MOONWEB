"""Role Management Center 5E-b: list + cancel pending temporary roles (web/modapi.py + utils/temproles.py). Discord/aiohttp FAKED, SQLite real.
Run:  python tests/test_temproles_api.py   - proves the logic, NOT a real Discord server."""
import asyncio, json, os, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from modfakes import *  # noqa
from stubs import STUB_DISCORD  # noqa
import discord  # noqa
from database import Database
from utils import temproles
from web import server as srv
from web.modapi import ModApi

passed = failed = 0
def check(name, cond, extra=""):
    global passed, failed
    if cond: passed += 1; print("  ok  ", name)
    else: failed += 1; print("  FAIL", name, extra)
class Dash(srv.Dashboard):
    def __init__(self, bot): self.bot = bot; self.sessions = {}
    async def _body(self, request): return request.body
class Req(dict):
    def __init__(self, guild, tier, tid=""):
        super().__init__(guild=guild, session={"user_id": 1, "name": "u1"}, tier=tier)
        self.body, self.query, self.match_info = {}, {}, {"tid": str(tid)}
async def call(coro):
    try: r = await coro
    except srv.ApiError as e: return e.status, {"error": e.message}
    return getattr(r, "status", 200), (r.data if hasattr(r, "data") else json.loads(r.body))

async def main():
    db = Database(os.path.join(tempfile.mkdtemp(), "t.db")); await db.connect()
    g = Guild(); ann = g.add(100, "ann", roles=[g.r_low]); bob = g.add(101, "bob", nick="Bobby", roles=[g.r_vip])
    bot = Bot(db, g); bot.get_guild = lambda i: g if i == 1 else None; bot.user = Obj(id=555); mapi = ModApi(Dash(bot), srv.ApiError); now = int(time.time())
    await temproles.schedule(db, 1, 101, g.r_vip.id, now + 7200, 1)
    await temproles.schedule(db, 1, 100, g.r_low.id, now + 60, 1)
    await temproles.schedule(db, 1, 999, g.r_low.id, now + 600, 1)                 # member who left
    await temproles.schedule(db, 2, 100, g.r_low.id, now + 60, 1)                  # ANOTHER server
    other_id = (await db.fetchone("SELECT id FROM temp_roles WHERE guild_id=2"))["id"]

    print("capability (list)")
    for tier, want in (("readonly", 403), ("trial", 403), ("moderator", 200), ("senior", 200), ("admin", 200)):
        st, _ = await call(mapi.temp_roles_list(Req(g, tier))); check(f"{tier} -> {want}", st == want, st)
    print("listing")
    before = await db.fetchval("SELECT COUNT(*) FROM temp_roles", (), 0); audit0 = await db.fetchval("SELECT COUNT(*) FROM mod_audit", (), 0)
    st, d = await call(mapi.temp_roles_list(Req(g, "moderator")))
    check("only this server's timers (3 of 4), soonest first", d["total"] == 3 and [x["user_id"] for x in d["items"]] == ["100", "999", "101"], [x["user_id"] for x in d["items"]])
    it = {x["user_id"]: x for x in d["items"]}
    check("names resolved (member display name, role name), ids are strings", it["101"]["member_name"] == "Bobby" and it["101"]["role_name"] == g.r_vip.name and all(isinstance(x["user_id"], str) and isinstance(x["role_id"], str) for x in d["items"]))
    check("member who left: in_server false, no name", it["999"]["in_server"] is False and it["999"]["member_name"] is None)
    check("expiry and creator exposed", it["101"]["expires_at"] == now + 7200 and it["101"]["created_by"] == "1")
    check("listing writes nothing", await db.fetchval("SELECT COUNT(*) FROM temp_roles", (), 0) == before and await db.fetchval("SELECT COUNT(*) FROM mod_audit", (), 0) == audit0)

    print("cancel: capability")
    tid = it["101"]["id"]
    for tier, want in (("readonly", 403), ("trial", 403), ("moderator", 403)):
        st, _ = await call(mapi.temp_roles_cancel(Req(g, tier, tid))); check(f"{tier} -> {want}", st == want, st)
    check("refused calls cancelled nothing", await db.fetchval("SELECT COUNT(*) FROM temp_roles WHERE guild_id=1", (), 0) == 3)
    print("cancel: behaviour")
    for bad in ("x", "", "-5", "99999"):
        st, _ = await call(mapi.temp_roles_cancel(Req(g, "senior", bad))); check(f"bad / unknown id {bad!r} -> 404", st == 404, st)
    st, _ = await call(mapi.temp_roles_cancel(Req(g, "senior", other_id)))
    check("another server's timer id -> 404 and it is untouched", st == 404 and await db.fetchval("SELECT COUNT(*) FROM temp_roles WHERE id=?", (other_id,), 0) == 1)
    st, r = await call(mapi.temp_roles_cancel(Req(g, "senior", tid)))
    a = await db.fetchone("SELECT * FROM mod_audit ORDER BY id DESC LIMIT 1")
    check("senior cancels: 200, row gone, the ROLE STAYS on the member", st == 200 and r["ok"] and not await db.fetchone("SELECT 1 FROM temp_roles WHERE id=?", (tid,)) and g.r_vip in bob.roles, (st, r))
    check("audited (role_change, timer_cancelled, actor = the staff member)", a["action"] == "role_change" and a["actor_id"] == 1 and a["target_id"] == 101 and json.loads(a["new_state"])["change"] == "timer_cancelled" and a["source"] == "dashboard")
    st, _ = await call(mapi.temp_roles_cancel(Req(g, "senior", tid))); check("cancelling twice -> 404", st == 404)
    out = await temproles.expire_due(bot, now + 99999)
    check("the cancelled role is NOT taken away by the expiry loop; the other timers still run", g.r_vip in bob.roles and g.r_low not in ann.roles and out["removed"] == 1, str(out))
    st, d = await call(mapi.temp_roles_list(Req(g, "admin"))); check("list is now empty for this server", d["total"] == 0 and d["items"] == [])
    print(f"\n{passed} passed, {failed} failed"); sys.exit(1 if failed else 0)
asyncio.run(main())

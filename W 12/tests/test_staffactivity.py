"""Moderation V2 / Phase 6d: staff activity (read-only). Discord/aiohttp FAKED, SQLite real.
Run:  python tests/test_staffactivity.py"""
import asyncio, json, os, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from modfakes import *  # noqa
from stubs import STUB_DISCORD
import discord
from database import Database
from utils import modperms, staffstats
from web import server as srv
from web.modapi import ModApi

passed = failed = 0
def check(name, cond, extra=""):
    global passed, failed
    if cond: passed += 1; print("  ok  ", name)
    else: failed += 1; print("  FAIL", name, extra)
class FakeResp:
    def __init__(self, body=None, text=None, content_type=None, status=200, **k):
        self.body, self.text, self.content_type, self.status, self.headers = body, text, content_type, status, {}
if srv.web.Response.__name__ == "Response": srv.web.Response = FakeResp
class Dash(srv.Dashboard):
    def __init__(self, bot): self.bot = bot
    async def _body(self, request): return request.body
class Req(dict):
    def __init__(self, guild, tier, uid=100, body=None, query=None, match=None):
        super().__init__(guild=guild, tier=tier, session={"user_id": uid, "name": f"u{uid}"})
        self.body, self.query, self.match_info = body or {}, query or {}, match or {}
async def call(coro):
    try: r = await coro
    except srv.ApiError as e: return e.status, {"error": e.message}
    d = getattr(r, "data", None)
    if d is None and getattr(r, "body", None) is not None:
        d = json.loads(r.body) if isinstance(r.body, (str, bytes)) else r.body
    return getattr(r, "status", 200), d

NOW = int(time.time()); D = 86400
async def case(db, n, action, mod, ago, user=900):
    await db.execute("INSERT INTO cases (guild_id,number,action,user_id,moderator_id,reason,created_at) VALUES (1,?,?,?,?,'r',?)", (n, action, user, mod, NOW - ago))

async def main():
    db = Database(os.path.join(tempfile.mkdtemp(), "t.db")); await db.connect()
    g = Guild(); bot = Bot(db, g); bot.user = Obj(5000); api = ModApi(Dash(bot), srv.ApiError)
    g.add(100, "boss", [g.r_admin]); g.add(101, "alice", [g.r_mod]); g.add(102, "idlemod", [g.r_mod]); g.add(103, "newbie", [g.r_vip]); g.add(104, "legacy", [g.r_low])
    bm = g.add(5001, "somebot", [g.r_mod]); bm.bot = True
    await modperms.set_role_map(db, 1, {g.r_mod.id: "moderator", g.r_vip.id: "trial"}, 100)
    await db.execute("UPDATE guild_config SET staff_role=? WHERE guild_id=1", (g.r_low.id,)) if False else None
    await db.get("guild_config", 1)
    await db.execute("INSERT OR REPLACE INTO guild_config (guild_id, staff_role) VALUES (1, ?)", (g.r_low.id,))
    db._cache["guild_config"].pop(1, None)
    # activity: alice 2 bans + 1 warn + 1 unban inside 30 d, 1 kick 60 d ago; the bot 3 timeouts; 103 only notes; 100 (admin) only dashboard
    for i, a in enumerate(("ban", "ban", "warn", "unban"), 1): await case(db, i, a, 101, i * 3600)
    await case(db, 5, "kick", 101, 60 * D)
    for i in range(6, 9): await case(db, i, "timeout", 5000, i * 3600)
    await db.execute("INSERT INTO appeals (guild_id,case_number,user_id,reason,status,created_at,reviewed_by,reviewed_at) VALUES (1,1,900,'x','accepted',?,101,?)", (NOW - 5 * D, NOW - 3600))
    await db.execute("INSERT INTO case_evidence (guild_id,case_number,filename,stored_path,added_by,added_at) VALUES (1,1,'a.png','p',101,?)", (NOW - 7200,))
    await db.execute("INSERT INTO notes (guild_id,user_id,author_id,content,created_at) VALUES (1,900,103,'n1',?)", (NOW - 100,))
    await db.execute("INSERT INTO notes (guild_id,user_id,author_id,content,created_at) VALUES (1,900,103,'old',?)", (NOW - 90 * D,))
    await db.execute("INSERT INTO mod_audit (guild_id,actor_id,action,source,created_at) VALUES (1,100,'case_edit','dashboard',?)", (NOW - 50,))
    await db.execute("INSERT INTO mod_audit (guild_id,actor_id,action,source,created_at) VALUES (1,100,'case_edit','bot',?)", (NOW - 50,))
    R = lambda tier, **k: Req(g, tier, **k)

    print("roster")
    st = await staffstats.roster(db, g)
    check("mapped roles give tiers, bots skipped", st.get(101) == "moderator" and st.get(103) == "trial" and 5001 not in st)
    check("legacy staff_role counts as Moderator when unmapped", st.get(104) == "moderator", str(st))
    check("Discord admin without a mapped role is not 'staff'", 100 not in st)

    print("activity")
    a = await staffstats.activity(bot, g, NOW - 30 * D)
    by = {r["id"]: r for r in a["moderators"]}
    check("alice: 2 bans + 1 warn = 3 sanctions, 1 reversal, 4 cases (60 d old kick excluded)", by[101]["sanctions"] == 3 and by[101]["reversals"] == 1 and by[101]["cases"] == 4, str(by.get(101)))
    check("alice: appeal + evidence counted, first/last set", by[101]["appeals_accepted"] == 1 and by[101]["evidence"] == 1 and by[101]["last"] >= by[101]["first"])
    check("notes counted inside the period only", by[103]["notes"] == 1 and by[103]["cases"] == 0)
    check("dashboard actions counted, bot-source ones are not", by[100]["dashboard_actions"] == 1 and not by[100]["in_staff"] and by[100]["tier"] is None)
    check("automatic bot sanctions kept apart, bot not ranked as staff", a["automated"] and a["automated"]["sanctions"] == 3 and 5000 not in by)
    check("inactive = staff with no activity at all (104 and 102), active ones excluded", sorted(u for u, _ in a["inactive"]) == [102, 104], str(a["inactive"]))
    check("ranking: most sanctions first", a["moderators"][0]["id"] == 101)
    a7 = await staffstats.activity(bot, g, NOW - 3600 // 2)
    check("short period: nobody but the dashboard/notes rows", all(r["cases"] == 0 for r in a7["moderators"]) and len(a7["inactive"]) >= 3)
    check("period excludes older rows (90 d note)", (await staffstats.activity(bot, g, NOW - 100 * D))["moderators"][-1] is not None and {r["id"]: r for r in (await staffstats.activity(bot, g, NOW - 100 * D))["moderators"]}[103]["notes"] == 2)

    print("api")
    for t in ("readonly", "trial", "moderator"):
        st_, _ = await call(api.staff_activity(R(t)))
        check(f"{t} refused (audit.view is senior)", st_ == 403)
    st_, d = await call(api.staff_activity(R("senior")))
    check("senior ok; default 30 d; ids are strings", st_ == 200 and d["days"] == 30 and d["moderators"][0]["id"] == "101" and all(isinstance(i["id"], str) for i in d["inactive"]), str(d)[:160])
    check("names resolved for rows and inactive staff", "101" in d["users"] and "102" in d["users"])
    st_, d = await call(api.staff_activity(R("senior", query={"days": "7"})))
    check("days=7", d["days"] == 7 and d["since"] >= NOW - 7 * D - 5)
    for q, want in (("0", 1), ("9999", 365), ("abc", 30), ("-5", 1)):
        st_, d = await call(api.staff_activity(R("senior", query={"days": q})))
        check(f"days={q} clamped to {want}", st_ == 200 and d["days"] == want)
    ov = await modperms.get_overrides(db, 1)
    await modperms.set_override(db, 1, "audit.view", "trial")
    st_, _ = await call(api.staff_activity(R("trial")))
    check("respects permission overrides", st_ == 200)
    check("watchlist capabilities are gone from the permission list", not any(c.startswith("watchlist") for c in modperms.CAPS))
    check("read-only endpoint: wrote no audit rows", await db.fetchval("SELECT COUNT(*) FROM mod_audit WHERE action NOT IN ('case_edit')", (), 0) == 0)

    print("permissions: deleted-role cleanup")
    await modperms.set_role_map(db, 1, {777: "trial"}, 100)           # a role that no longer exists in Discord
    st_, d = await call(api.perms_get(R("admin")))
    check("deleted role still listed (name None) so it can be removed", any(r["role_id"] == "777" and r["name"] is None for r in d["roles"]))
    st_, d = await call(api.perms_put(R("admin", body={"roles": {"777": "senior"}})))
    check("a deleted role can't be given a new level", st_ == 400)
    st_, d = await call(api.perms_put(R("admin", body={"roles": {"778": None}})))
    check("unknown role that was never assigned is still rejected", st_ == 400)
    st_, d = await call(api.perms_put(R("admin", body={"roles": {"777": None}})))
    check("deleted role can be un-assigned", st_ == 200 and 777 not in await modperms.get_role_map(db, 1))
    check("that change was audited", await db.fetchval("SELECT COUNT(*) FROM mod_audit WHERE action='permissions_change'", (), 0) == 1)

    print(f"\n{passed} ok, {failed} failed" + ("  [stubs]" if STUB_DISCORD else ""))
    sys.exit(1 if failed else 0)
asyncio.run(main())

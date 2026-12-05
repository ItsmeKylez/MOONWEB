"""Moderation V2 / Phase 1 tests: staff tiers, append-only audit log, overview numbers, permission checks.
Discord/aiohttp are FAKED (see stubs.py), SQLite is real.  Run:  python tests/test_modfoundation.py"""
import asyncio, json, os, sqlite3, sys, tempfile, time, types
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stubs import STUB_DISCORD
from database import Database
from utils import modperms as mp, modauditlog as al
from web import server as srv
from web.modapi import ModApi

passed = failed = 0
def check(name, cond):
    global passed, failed
    if cond: passed += 1; print("  ok  ", name)
    else: failed += 1; print("  FAIL", name)

NOW = int(time.time()); DAY = 86400
class Perms:
    def __init__(self, admin=False): self.administrator = admin
class Role:
    def __init__(self, i): self.id = i; self.name = f"role{i}"
class Guild:
    def __init__(self, gid=1, owner=999, roles=(10, 11, 12)):
        self.id, self.owner_id = gid, owner; self.roles = {r: Role(r) for r in roles}
    def get_role(self, i): return self.roles.get(i)
class Member:
    def __init__(self, guild, uid, roles=(), admin=False):
        self.guild, self.id = guild, uid; self.roles = [guild.roles[r] for r in roles]
        self.guild_permissions = types.SimpleNamespace(administrator=admin, manage_messages=False, moderate_members=False)
class Bot:
    def __init__(self, db, owner=555): self.db, self.owner_id = db, owner
class Dash:
    def __init__(self, bot): self.bot = bot
    def _users(self, guild, ids): return {str(i): {"name": f"u{i}", "avatar": None} for i in set(ids) if i}
    async def _case_users(self, guild, rows):
        return self._users(guild, [r["user_id"] for r in rows] + [r["moderator_id"] for r in rows])
    _case_ids_out = staticmethod(srv.Dashboard._case_ids_out)
    async def _body(self, request): return await request.json()
class Req(dict):
    def __init__(self, guild, tier, query=None, body=None, uid=7):
        super().__init__(guild=guild, tier=tier, session={"user_id": uid, "name": f"user{uid}"})
        self.query = query or {}; self._b = body; self.match_info = {}
    async def json(self):
        if self._b is None: raise ValueError("no body")
        return self._b

async def raises(coro, status):
    try: await coro
    except srv.ApiError as e: return e.status == status
    return False

async def main():
    print("tiers: pure logic")
    check("order", mp.RANK["readonly"] < mp.RANK["trial"] < mp.RANK["moderator"] < mp.RANK["senior"] < mp.RANK["admin"] < mp.RANK["owner"])
    check("readonly can view overview", mp.allowed("readonly", "overview.view"))
    check("readonly cannot warn", not mp.allowed("readonly", "actions.low"))
    check("trial can warn, cannot ban", mp.allowed("trial", "actions.low") and not mp.allowed("trial", "actions.high"))
    check("senior can ban + read audit", mp.allowed("senior", "actions.high") and mp.allowed("senior", "audit.view"))
    check("moderator cannot read audit log", not mp.allowed("moderator", "audit.view"))
    check("admin manages permissions, senior not", mp.allowed("admin", "permissions.manage") and not mp.allowed("senior", "permissions.manage"))
    check("None tier / unknown cap denied", not mp.allowed(None, "overview.view") and not mp.allowed("owner", "nope") and not mp.allowed("god", "overview.view"))
    check("override lowers a cap", mp.allowed("trial", "audit.view", {"audit.view": "trial"}))
    check("override raises a cap", not mp.allowed("trial", "actions.low", {"actions.low": "moderator"}))
    check("locked cap ignores override", not mp.allowed("senior", "permissions.manage", {"permissions.manage": "readonly"}))
    check("garbage override ignored", mp.min_tier_for("audit.view", {"audit.view": "zzz"}) == "senior")
    check("max_tier", mp.max_tier(["trial", "senior", "bogus"]) == "senior" and mp.max_tier([]) is None)

    tmp = tempfile.mkdtemp()
    db = Database(os.path.join(tmp, "t.db")); await db.connect()
    bot = Bot(db); g = Guild()

    print("tiers: resolution")
    check("bot owner = owner (even not a member)", await mp.tier_for(bot, None, user_id=555) == "owner")
    check("non member = none", await mp.tier_for(bot, None, user_id=1234) is None)
    check("server owner", await mp.tier_for(bot, Member(g, 999)) == "owner")
    check("discord admin", await mp.tier_for(bot, Member(g, 1, admin=True)) == "admin")
    check("no role = none", await mp.tier_for(bot, Member(g, 2)) is None)
    await mp.set_role_map(db, 1, {10: "trial", 11: "senior"}, 999)
    check("role mapped", await mp.tier_for(bot, Member(g, 3, roles=(10,))) == "trial")
    check("highest tier wins", await mp.tier_for(bot, Member(g, 4, roles=(10, 11))) == "senior")
    await mp.set_role_map(db, 1, {11: None}, 999)
    check("role unmapped", await mp.tier_for(bot, Member(g, 4, roles=(11,))) is None)
    await db.execute("INSERT OR IGNORE INTO guild_config (guild_id) VALUES (1)")
    await db.set("guild_config", 1, staff_role=12)
    check("staff_role fallback = moderator", await mp.tier_for(bot, Member(g, 5, roles=(12,))) == "moderator")
    await mp.set_role_map(db, 1, {12: "readonly"}, 999)
    check("explicit mapping beats staff_role fallback", await mp.tier_for(bot, Member(g, 5, roles=(12,))) == "readonly")
    try: await mp.set_role_map(db, 1, {10: "admin"}, 1); bad = False
    except ValueError: bad = True
    check("admin tier can't be assigned to a role", bad)
    try: await mp.set_override(db, 1, "permissions.manage", "readonly"); bad = False
    except ValueError: bad = True
    check("locked cap override refused", bad)
    await mp.set_override(db, 1, "audit.view", "moderator")
    check("override stored + read", (await mp.get_overrides(db, 1)) == {"audit.view": "moderator"})
    await mp.set_override(db, 1, "audit.view", None)
    check("override removed", (await mp.get_overrides(db, 1)) == {})

    print("audit log: append-only")
    i1 = await al.record(db, 1, 7, "unban", actor_name="Ann", target_id=42, target_name="Bob", case_number=3,
                         reason="ok 100% _fine_", previous={"s": "active"}, new={"s": "reverted"})
    await al.record(db, 1, 8, "warn_remove", actor_name="Cy", target_id=43)
    await al.record(db, 2, 7, "unban", actor_name="Other guild")
    check("ids increase", i1 > 0)
    try: await al.record(db, 1, 7, "made_up"); bad = False
    except ValueError: bad = True
    check("unknown action refused", bad)
    for sql in ("UPDATE mod_audit SET reason='x'", "DELETE FROM mod_audit", "DELETE FROM mod_audit WHERE id=1"):
        try: await db.execute(sql); bad = False
        except Exception as e: bad = "append-only" in str(e)
        check(f"trigger blocks: {sql[:28]}", bad)
    check("rows survived", await db.fetchval("SELECT COUNT(*) FROM mod_audit", (), 0) == 3)
    rows, total = await al.list_entries(db, 1, 1, 25)
    check("guild isolation + order", total == 2 and rows[0]["actor_id"] == 8)
    rows, total = await al.list_entries(db, 1, 1, 25, actor_id=7)
    check("filter actor + json decoded", total == 1 and rows[0]["previous_state"] == {"s": "active"})
    check("filter text with LIKE chars is literal", (await al.list_entries(db, 1, 1, 25, text="100%"))[1] == 1
          and (await al.list_entries(db, 1, 1, 25, text="%"))[1] == 1 and (await al.list_entries(db, 1, 1, 25, text="zz%"))[1] == 0)
    check("filter action/target/case", (await al.list_entries(db, 1, 1, 25, action="warn_remove"))[1] == 1
          and (await al.list_entries(db, 1, 1, 25, target_id=42))[1] == 1 and (await al.list_entries(db, 1, 1, 25, case_number=3))[1] == 1)

    print("overview numbers")
    # g1: 2 active bans (one permanent, one tempban still running), 1 expired tempban, 1 active timeout,
    #     1 timeout whose end passed, warn x3, kick today, unknown-moderator case
    def c(n, action, user, mod, ago, status=None, ends=None, gid=1):
        return (gid, n, action, user, mod, "r", NOW - int(ago), status, ends, f"t{user}", f"m{mod}")
    cases = [c(1, "ban", 100, 7, 3 * DAY, "active"), c(2, "tempban", 101, 7, 2 * DAY, "active", NOW + 3600),
             c(3, "tempban", 102, 8, 9 * DAY, "expired", NOW - DAY), c(4, "timeout", 103, 8, 3600, "active", NOW + 600),
             c(5, "timeout", 104, 8, 5 * DAY, "active", NOW - 3 * DAY), c(6, "warn", 105, 7, 60),
             c(7, "kick", 106, 0, 30), c(8, "ban", 200, 7, 100, "active", None, gid=2)]
    for r in cases:
        await db.execute("INSERT INTO cases (guild_id,number,action,user_id,moderator_id,reason,created_at,status,ends_at,target_name,moderator_name) "
                         "VALUES (?,?,?,?,?,?,?,?,?,?,?)", r)
    for u in (105, 105, 106):
        await db.execute("INSERT INTO warns (guild_id,user_id,moderator_id,reason,created_at) VALUES (1,?,7,'r',?)", (u, NOW))
    await db.execute("UPDATE warns SET expired_at=? WHERE id=1", (NOW,))
    await db.execute("INSERT INTO warns (guild_id,user_id,moderator_id,reason,created_at) VALUES (2,1,7,'r',?)", (NOW,))
    await db.execute("INSERT INTO appeals (guild_id,case_number,user_id,reason,status,created_at) VALUES (1,1,100,'x','pending',?)", (NOW,))
    await db.execute("INSERT INTO appeals (guild_id,case_number,user_id,reason,status,created_at) VALUES (1,3,102,'x','denied',?)", (NOW,))
    await db.execute("INSERT INTO temp_actions (guild_id,user_id,action,expires_at) VALUES (1,110,'quarantine',?)", (NOW + 500,))
    await db.execute("INSERT INTO temp_actions (guild_id,user_id,action,expires_at) VALUES (1,111,'quarantine',?)", (NOW - 500,))
    api = ModApi(Dash(bot), srv.ApiError)
    out = (await api.overview(Req(g, "readonly", {"tz": "0"}))).data
    s = out["stats"]
    check("total cases (this server only)", s["cases_total"] == 7)
    check("cases this week", s["cases_week"] == 6)         # all but the 9-day-old one
    check("cases today >= recent ones, < total", 3 <= s["cases_today"] <= 7)
    check("active bans (expired tempban + other guild excluded)", s["active_bans"] == 2)
    check("active timeouts (ended one excluded)", s["active_timeouts"] == 1)
    check("timed quarantines", s["active_quarantines"] == 1)
    check("active punishments = sum", s["active_punishments"] == 4)
    check("warnings issued total / active", s["warnings_issued"] == 3 and s["warnings_active"] == 2)
    check("pending appeals", s["pending_appeals"] == 1)
    check("open_reports is null (not 0); watchlist removed", s["open_reports"] is None and "watchlist" not in s)
    check("chart has 14 real days, sums to cases in window",
          len(out["chart"]) == 14 and sum(x["count"] for x in out["chart"]) == 7 and out["chart"][-1]["count"] >= 3)
    check("chart days ascending", [x["day"] for x in out["chart"]] == sorted(x["day"] for x in out["chart"]))
    check("staff: mod 7 and 8 (3 each in 30d); unknown counted apart",
          {x["moderator_id"]: x["count"] for x in out["staff"]} == {"7": 3, "8": 3} and out["staff_unknown"] == 1)
    check("recent cases newest first, ids are strings", out["recent_cases"][0]["number"] == 7 and out["recent_cases"][0]["user_id"] == "106")
    check("recent actions come from audit log", len(out["recent_actions"]) == 2 and out["recent_actions"][0]["actor_id"] == "8")
    out2 = (await api.overview(Req(g, "readonly", {"tz": "-420"}))).data
    check("tz param shifts the day boundary without breaking totals", out2["stats"]["cases_total"] == 7 and len(out2["chart"]) == 14)
    check("garbage tz is clamped, not an error", (await api.overview(Req(g, "readonly", {"tz": "abc"}))).status == 200
          and (await api.overview(Req(g, "readonly", {"tz": "99999"}))).status == 200)

    print("endpoint permission checks (server side)")
    check("no tier -> 403", await raises(api.overview(Req(g, None)), 403))
    check("audit denied to moderator", await raises(api.audit(Req(g, "moderator")), 403))
    check("audit allowed to senior", (await api.audit(Req(g, "senior"))).status == 200)
    check("audit: bad filters -> 400", await raises(api.audit(Req(g, "senior", {"actor": "abc"})), 400)
          and await raises(api.audit(Req(g, "senior", {"action": "nope"})), 400))
    r = (await api.audit(Req(g, "admin", {"action": "unban"}))).data
    check("audit filter via API", r["total"] == 1 and r["items"][0]["actor_id"] == "7" and "guild_id" not in r["items"][0])
    check("permissions GET denied below admin", await raises(api.perms_get(Req(g, "senior")), 403))
    check("permissions PUT denied below admin", await raises(api.perms_put(Req(g, "senior", body={"roles": {"10": "trial"}})), 403))
    check("me returns tier + caps", (await api.me(Req(g, "trial"))).data["tier"] == "trial")
    me = (await api.me(Req(g, "readonly"))).data
    check("readonly caps exclude writes", "overview.view" in me["caps"] and "actions.low" not in me["caps"])

    print("permissions PUT")
    check("unknown role rejected", await raises(api.perms_put(Req(g, "admin", body={"roles": {"9999": "trial"}})), 400))
    check("@everyone role rejected", await raises(api.perms_put(Req(g, "admin", body={"roles": {"1": "trial"}})), 400))
    check("admin tier not assignable", await raises(api.perms_put(Req(g, "admin", body={"roles": {"10": "admin"}})), 400))
    check("locked cap rejected", await raises(api.perms_put(Req(g, "admin", body={"caps": {"permissions.manage": "readonly"}})), 400))
    check("bad body rejected", await raises(api.perms_put(Req(g, "admin", body={"roles": []})), 400))
    before = await db.fetchval("SELECT COUNT(*) FROM mod_audit WHERE action='permissions_change'", (), 0)
    r = await api.perms_put(Req(g, "admin", body={"roles": {"10": "moderator"}, "caps": {"audit.view": "moderator"}}))
    check("valid change saved", r.data["ok"] and (await mp.get_role_map(db, 1))[10] == "moderator"
          and (await mp.get_overrides(db, 1)) == {"audit.view": "moderator"})
    last = (await al.list_entries(db, 1, 1, 1))[0][0]
    check("change is audited with before/after", last["action"] == "permissions_change"
          and last["new_state"]["roles"]["10"] == "moderator" and "audit.view" not in last["previous_state"]["caps"])
    check("override now applies to endpoint", (await api.audit(Req(g, "moderator"))).status == 200)
    got = (await api.perms_get(Req(g, "admin"))).data
    check("permissions GET lists tiers/roles/caps", len(got["tiers"]) == 6 and any(x["role_id"] == "10" for x in got["roles"])
          and any(x["cap"] == "audit.view" and x["min_tier"] == "moderator" for x in got["caps"]))

    print("existing dashboard actions are now audited (regression: still work)")
    d = object.__new__(srv.Dashboard); d.bot = bot
    await db.execute("INSERT INTO warns (guild_id,user_id,moderator_id,reason,created_at) VALUES (1,777,7,'spam',?)", (NOW,))
    wid = await db.fetchval("SELECT MAX(id) FROM warns", (), 0)
    rq = Req(g, "admin"); rq.match_info = {"wid": str(wid)}
    resp = await d.api_warn_del(rq)
    check("warning removed", resp.data == {"ok": True} and await db.fetchval("SELECT COUNT(*) FROM warns WHERE id=?", (wid,), 0) == 0)
    e = (await al.list_entries(db, 1, 1, 1))[0][0]
    check("removal audited with the old row", e["action"] == "warn_remove" and e["target_id"] == 777 and e["previous_state"]["reason"] == "spam")
    rq = Req(g, "admin"); rq.match_info = {"wid": "99999"}
    n0 = await db.fetchval("SELECT COUNT(*) FROM mod_audit", (), 0)
    await d.api_warn_del(rq)
    check("removing a missing warning writes no audit row", await db.fetchval("SELECT COUNT(*) FROM mod_audit", (), 0) == n0)

    print(f"\n{passed} ok, {failed} failed" + ("  [stubs]" if STUB_DISCORD else ""))
    sys.exit(1 if failed else 0)

asyncio.run(main())

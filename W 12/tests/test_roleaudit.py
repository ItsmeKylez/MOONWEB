"""Role Management Center 5A: read-only role overview + risk audit. Discord/aiohttp FAKED (stubs.py), SQLite real.
Run:  python tests/test_roleaudit.py   - proves the logic, NOT a real Discord server."""
import asyncio, json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from modfakes import *  # noqa
from stubs import STUB_DISCORD  # noqa
import discord  # noqa
from database import Database
from utils import modperms, roleaudit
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
    def __init__(self, guild, uid, tier):
        super().__init__(guild=guild, session={"user_id": uid, "name": f"u{uid}"}, tier=tier)
        self.body, self.query, self.match_info = {}, {}, {}
async def call(coro):
    try: r = await coro
    except srv.ApiError as e: return e.status, {"error": e.message}
    return getattr(r, "status", 200), getattr(r, "data", None) if hasattr(r, "data") else json.loads(r.body)
class P:                                           # a permissions object with any flags
    def __init__(self, **k): self.__dict__.update(k)
def mkrole(i, name, pos, perms=None, **k):
    r = Role(i, name, pos, **k); r.permissions = perms or P(); r.mentionable = False; r.hoist = False; return r
def codes(d, code=None): return [(x["code"], x["role_id"], x["severity"]) for x in d["risks"] if code is None or x["code"] == code]

async def main():
    db = Database(os.path.join(tempfile.mkdtemp(), "t.db")); await db.connect()
    g = Guild()
    for r in list(g._roles.values()): r.permissions = P(); r.mentionable = False; r.hoist = False
    g.r_admin.permissions = P(administrator=True)                       # 10 Admin (above bot, position 50)
    g.r_mod.permissions = P(kick_members=True, ban_members=True)        # 11 Mod
    boss = mkrole(20, "Boss", 10, P(administrator=True, manage_roles=True)); g._roles[20] = boss   # admin perms, BELOW the bot
    dup1 = mkrole(21, "Fans", 6); dup2 = mkrole(22, "fans", 7); g._roles[21], g._roles[22] = dup1, dup2
    ghost = mkrole(23, "Unused", 1); g._roles[23] = ghost
    a = g.add(100, "ann", roles=[g.r_vip, g.r_low]); b = g.add(101, "bob", roles=[g.r_vip, boss]); c = g.add(102, "cy")
    bot = Bot(db, g); mapi = ModApi(Dash(bot), srv.ApiError)
    R = lambda tier: Req(g, 1, tier)

    print("capability")
    check("roles.view exists, default moderator", modperms.CAPS.get("roles.view", (None,))[0] == "moderator")
    for tier, want in (("readonly", 403), ("trial", 403), ("moderator", 200), ("senior", 200), ("admin", 200)):
        st, _ = await call(mapi.roles_overview(R(tier))); check(f"{tier} -> {want}", st == want, st)

    print("overview data")
    st, d = await call(mapi.roles_overview(R("moderator")))
    by = {r["id"]: r for r in d["roles"]}
    check("everything is JSON-safe with string ids", json.dumps(d) and all(isinstance(r["id"], str) for r in d["roles"]))
    check("sorted top of the hierarchy first", [r["position"] for r in d["roles"]] == sorted((r["position"] for r in d["roles"]), reverse=True))
    check("member counts", by["12"]["members"] == 2 and by["13"]["members"] == 1 and by["20"]["members"] == 1 and by["23"]["members"] == 0, {k: v["members"] for k, v in by.items()})
    check("@everyone shows all members and is flagged default", by["1"]["default"] and by["1"]["members"] == 3)
    check("dangerous permissions listed, administrator first", by["20"]["dangerous"] == ["administrator", "manage_roles"] and by["11"]["dangerous"] == ["ban_members", "kick_members"] and by["12"]["dangerous"] == [])
    check("above_bot flag", by["10"]["above_bot"] and by["17"]["above_bot"] and not by["12"]["above_bot"])
    check("managed flag + self-assign block reasons", by["16"]["managed"] and by["16"]["self_assign_blocked"] and by["12"]["self_assign_blocked"] is None and by["20"]["self_assign_blocked"])
    check("summary counts", d["summary"]["roles"] == len(g._roles) and d["summary"]["members_known"] == 3 and d["summary"]["members_complete"] is True)
    await modperms.set_role_map(db, 1, {11: "moderator"}, 1)
    st, d = await call(mapi.roles_overview(R("moderator"))); by = {r["id"]: r for r in d["roles"]}
    check("staff tier shown for a mapped role", by["11"]["tier"] == "moderator" and by["12"]["tier"] is None)

    print("risks")
    mid = await db.execute("INSERT INTO role_menus (guild_id,title) VALUES (1,'Pick')")
    for rid in (12, 20, 16, 999): await db.execute("INSERT INTO role_menu_options (menu_id,role_id,label) VALUES (?,?,?)", (mid, rid, str(rid)))
    other = await db.execute("INSERT INTO role_menus (guild_id,title) VALUES (2,'Other server')")
    await db.execute("INSERT INTO role_menu_options (menu_id,role_id,label) VALUES (?,?,?)", (other, 13, "x"))
    st, d = await call(mapi.roles_overview(R("moderator"))); by = {r["id"]: r for r in d["roles"]}
    pu = {x[1]: x[2] for x in codes(d, "panel_unsafe")}
    check("admin-permission role in a panel = HIGH", pu.get("20") == "high", pu)
    check("integration-managed role in a panel is flagged", "16" in pu)
    check("safe role in a panel is NOT flagged", "12" not in pu)
    check("deleted role in a panel -> role_missing", ("role_missing", "999", "medium") in codes(d))
    check("panel membership shown on the role", by["12"]["panels"] == [{"id": str(mid), "title": "Pick"}])
    check("another server's panel is ignored", by["13"]["panels"] == [] and not any(x["role_id"] == "13" for x in d["risks"] if x["code"] == "panel_unsafe"))
    check("high risks come first", d["risks"][0]["severity"] == "high" and [x["severity"] for x in d["risks"]] == sorted((x["severity"] for x in d["risks"]), key=roleaudit.SEVERITIES.index))
    check("summary risk counts match the list", sum(d["summary"]["risks"].values()) == len(d["risks"]))

    await db.set("guild_config", 1, autorole=20)      # same write path the bot uses (config rows are cached)
    st, d = await call(mapi.roles_overview(R("moderator")))
    check("autorole with admin perms = HIGH", ("autorole_dangerous", "20", "high") in codes(d), codes(d, "autorole_dangerous"))
    await db.set("guild_config", 1, autorole=17)
    st, d = await call(mapi.roles_overview(R("moderator")))
    check("autorole above the bot = medium", ("autorole_above_bot", "17", "medium") in codes(d) and not codes(d, "autorole_dangerous"))
    await db.set("guild_config", 1, autorole=None)

    await db.execute("INSERT INTO verification_panels (guild_id, role_id) VALUES (1, 20)")
    st, d = await call(mapi.roles_overview(R("moderator")))
    check("verification role with admin perms = HIGH", ("verify_dangerous", "20", "high") in codes(d))
    await db.execute("UPDATE verification_panels SET role_id=17 WHERE guild_id=1")
    st, d = await call(mapi.roles_overview(R("moderator"))); by = {r["id"]: r for r in d["roles"]}
    check("verification role above the bot = medium", ("verify_above_bot", "17", "medium") in codes(d) and "Verification role" in by["17"]["uses"])
    await db.execute("UPDATE verification_panels SET role_id=NULL WHERE guild_id=1")

    await db.execute("INSERT INTO member_requests (guild_id,user_id,kind,role_id,subject,status) VALUES (1,100,'role',20,'want boss','pending')")
    await db.execute("INSERT INTO member_requests (guild_id,user_id,kind,role_id,subject,status) VALUES (1,100,'role',13,'done','rejected')")
    st, d = await call(mapi.roles_overview(R("moderator"))); by = {r["id"]: r for r in d["roles"]}
    check("open request for an unsafe role -> request_unsafe", ("request_unsafe", "20", "medium") in codes(d) and by["20"]["open_requests"] == 1)
    check("closed requests are not counted", by["13"]["open_requests"] == 0)

    print("low-priority hints")
    check("duplicate role names (case-insensitive)", {x[1] for x in codes(d, "duplicate_name")} == {"21", "22"})
    check("unused role flagged, used/mapped/panel roles are not", {x[1] for x in codes(d, "empty_unused")} >= {"23", "21", "22"} and not ({"12", "11", "16", "13"} & {x[1] for x in codes(d, "empty_unused")}), codes(d, "empty_unused"))
    g.member_count = 500                                              # the member cache is incomplete -> counts can't be trusted
    st, d = await call(mapi.roles_overview(R("moderator")))
    check("incomplete member cache: flagged and no 'unused' guesses", d["summary"]["members_complete"] is False and not codes(d, "empty_unused"))
    del g.member_count

    print("strictly read-only")
    tables = ["role_menus", "role_menu_options", "member_requests", "guild_config", "mod_perms", "mod_audit", "activity_events", "verification_panels"]
    snap = lambda: asyncio.gather(*[db.fetchval(f"SELECT COUNT(*) FROM {t}", (), 0) for t in tables])
    before = await snap(); calls_before = [list(m.calls) for m in g.members]
    for _ in range(3): await call(mapi.roles_overview(R("admin")))
    check("no rows written (incl. no audit rows)", list(await snap()) == list(before))
    check("no Discord calls on members", [list(m.calls) for m in g.members] == calls_before)
    src = open(os.path.join(os.path.dirname(__file__), "..", "web", "modapi.py")).read()
    check("route is GET only", 'router.add_get(g + "/mod/roles"' in src and 'add_post(g + "/mod/roles"' not in src)
    mod = open(os.path.join(os.path.dirname(__file__), "..", "utils", "roleaudit.py")).read()
    check("module has no write calls", not any(w in mod for w in ("db.execute", "INSERT ", "UPDATE ", "DELETE ", "add_roles", "remove_roles", ".edit(")))
    print(f"\n{passed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
asyncio.run(main())

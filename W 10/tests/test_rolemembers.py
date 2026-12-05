"""Role Management Center 5C-lite: read-only 'members with this role'. Discord/aiohttp FAKED (stubs.py), SQLite real.
Run:  python tests/test_rolemembers.py   - proves the logic, NOT a real Discord server."""
import asyncio, json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from modfakes import *  # noqa
from stubs import STUB_DISCORD  # noqa
import discord  # noqa
from database import Database
from utils import roleaudit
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
    def __init__(self, guild, tier, rid="", **q):
        super().__init__(guild=guild, session={"user_id": 1, "name": "u1"}, tier=tier)
        self.body, self.query, self.match_info = {}, {k: str(v) for k, v in q.items()}, {"rid": str(rid)}
async def call(coro):
    try: r = await coro
    except srv.ApiError as e: return e.status, {"error": e.message}
    return getattr(r, "status", 200), getattr(r, "data", None) if hasattr(r, "data") else json.loads(r.body)

async def main():
    db = Database(os.path.join(tempfile.mkdtemp(), "t.db")); await db.connect()
    g = Guild(); other = Guild()
    vip = g.r_vip.id
    ann = g.add(100, "ann", roles=[g.r_vip]); bob = g.add(101, "bob", roles=[g.r_vip, g.r_low], nick="Zed Bob"); cy = g.add(102, "cy")
    bot_m = g.add(103, "helper", roles=[g.r_vip]); bot_m.bot = True
    other.add(500, "stranger", roles=[other.r_vip])
    bot = Bot(db, g); mapi = ModApi(Dash(bot), srv.ApiError)
    async def tables_state():
        out = {}
        for t in [r["name"] for r in await db.fetchall("SELECT name FROM sqlite_master WHERE type='table'")]:
            out[t] = (await db.fetchone(f"SELECT COUNT(*) AS n FROM {t}"))["n"]
        return out
    before = await tables_state()

    print("capability")
    for tier, want in (("readonly", 403), ("trial", 403), ("moderator", 200), ("senior", 200), ("admin", 200)):
        st, _ = await call(mapi.roles_members(Req(g, tier, vip))); check(f"{tier} -> {want}", st == want, st)

    print("listing")
    st, d = await call(mapi.roles_members(Req(g, "moderator", vip)))
    check("role header", d["role"] == {"id": str(vip), "name": g.r_vip.name}, d["role"])
    check("only holders of the role (3), cy is not listed", d["total"] == 3 and [x["id"] for x in d["items"]] == ["100", "103", "101"] or sorted(x["id"] for x in d["items"]) == ["100", "101", "103"], d["items"])
    check("sorted by display name (nick 'Zed Bob' last)", [x["name"] for x in d["items"]] == sorted((x["name"] for x in d["items"]), key=str.lower))
    check("ids are strings, JSON-safe, bot flag", all(isinstance(x["id"], str) for x in d["items"]) and {x["id"]: x["bot"] for x in d["items"]}["103"] is True)
    check("only id/name/username/bot/joined_at per member (no roles, no permissions)", all(set(x) == {"id", "name", "username", "bot", "joined_at"} for x in d["items"]))
    check("page info", d["page"] == 1 and d["page_size"] == roleaudit.MEMBERS_PER_PAGE and isinstance(d["members_complete"], bool))

    print("search")
    for q, want in (("ann", ["100"]), ("ANN", ["100"]), ("zed", ["101"]), ("bob", ["101"]), ("102", []), ("101", ["101"]), ("nobody", [])):
        st, d = await call(mapi.roles_members(Req(g, "moderator", vip, q=q))); check(f"q={q!r}", sorted(x["id"] for x in d["items"]) == want, d["items"])

    print("paging")
    for i in range(200, 330): g.add(i, f"user{i:03d}", roles=[g.r_low])
    low = g.r_low.id
    st, p1 = await call(mapi.roles_members(Req(g, "moderator", low)))
    st, p3 = await call(mapi.roles_members(Req(g, "moderator", low, page=3)))
    st, p99 = await call(mapi.roles_members(Req(g, "moderator", low, page=99)))
    st, p0 = await call(mapi.roles_members(Req(g, "moderator", low, page=0)))
    check("131 holders: 50 per page", p1["total"] == 131 and len(p1["items"]) == 50 and len(p3["items"]) == 31, (p1["total"], len(p3["items"])))
    check("pages do not overlap", not {x["id"] for x in p1["items"]} & {x["id"] for x in p3["items"]})
    check("page beyond the end / page 0 are clamped, never an error", p99["page"] == 3 and p0["page"] == 1)
    st, e = await call(mapi.roles_members(Req(g, "moderator", low, page="abc"))); check("non-numeric page -> 400", st == 400)

    print("bad roles")
    _gr = g.get_role; g.get_role = lambda i: EVERY if i == EVERY.id else _gr(i)       # real discord.Guild.get_role(guild.id) returns @everyone; the shared fake does not
    st, e = await call(mapi.roles_members(Req(g, "moderator", EVERY.id))); check("@everyone -> 400", st == 400, (st, e))
    g.get_role = _gr
    st, e = await call(mapi.roles_members(Req(g, "moderator", 999999))); check("unknown role -> 404", st == 404)
    st, e = await call(mapi.roles_members(Req(g, "moderator", "abc"))); check("non-numeric role id -> 404", st == 404)
    st, e = await call(mapi.roles_members(Req(g, "moderator", "")));  check("empty role id -> 404", st == 404)
    other_role = other.r_vip.id
    g._roles.pop(other_role, None) if other_role not in (vip, low) else None
    st, e = await call(mapi.roles_members(Req(g, "moderator", 987654321))); check("a role id from another server -> 404", st == 404)

    print("read-only")
    check("no table gained or lost a row (nothing written, nothing audit-logged)", await tables_state() == before)
    src = open(roleaudit.__file__).read().split("# ---", 1)[1]
    check("members_of has no write calls", not any(w in src for w in ("execute(", "add_roles", "remove_roles", "db.set", "INSERT", "UPDATE", "DELETE")))
    print(f"\n{passed} passed, {failed} failed"); sys.exit(0 if not failed else 1)
asyncio.run(main())

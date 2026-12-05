"""Feature 4 / stage 4D-a: three read-only Member Intelligence filters: no_roles, no_avatar, unverified (utils/memberintel.py, web/modapi.py).
Discord/aiohttp FAKED, SQLite real.  Run:  python tests/test_memberlists.py   - proves the logic, NOT a real Discord server."""
import asyncio, os, sys, tempfile, time
from datetime import datetime, timezone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stubs import STUB_DISCORD  # noqa
from database import Database
from utils import memberintel as mi
from web import server as srv
from web.modapi import ModApi

passed = failed = 0
def check(name, cond, extra=""):
    global passed, failed
    if cond: passed += 1; print("  ok  ", name)
    else: failed += 1; print("  FAIL", name, extra)
NOW = int(time.time()); DAY = 86400
dt = lambda ago: datetime.fromtimestamp(NOW - ago, tz=timezone.utc)
A, B, C, D, E, BOT = (1100000000000000000 + i * 1000003 for i in (1, 2, 3, 4, 5, 6))
class Color: value = 0
class Role:
    def __init__(self, i, name, pos=1, default=False): self.id, self.name, self.position, self.color, self._d = i, name, pos, Color(), default
    def is_default(self): return self._d
class Member:
    def __init__(self, uid, name, joined_ago, roles, avatar=True, bot=False):
        self.id, self.name, self.display_name, self.global_name, self.bot = uid, name, name.title(), None, bot
        self.joined_at, self.roles, self.timed_out_until, self.avatar = dt(joined_ago * DAY), list(roles), None, ("hash" if avatar else None)
        self.display_avatar = type("Av", (), {"url": "http://cdn/x.png"})()
class Guild:
    def __init__(self):
        self.id, self.owner_id, self.name = 1, 999, "Test"
        self.every, self.verified, self.vip = Role(1, "@everyone", 0, True), Role(60, "Verified", 3), Role(50, "VIP", 5)
        self.members = [Member(A, "alice", 40, [self.every, self.verified, self.vip]),      # verified, has roles, avatar
                        Member(B, "bob", 3, [self.every], avatar=False),                       # nothing
                        Member(C, "carol", 20, [self.every, self.vip], avatar=False),          # role, no verify, no avatar
                        Member(D, "dan", 1, [self.every, self.verified]),                      # verified only
                        Member(BOT, "helperbot", 100, [self.every], avatar=False, bot=True)]
    def get_member(self, i): return next((m for m in self.members if m.id == i), None)
    def get_role(self, i): return {60: self.verified, 50: self.vip}.get(i)
class Bot:
    def __init__(self, db, g): self.db, self.owner_id, self.g = db, 555, g
    def get_user(self, i): return self.g.get_member(i)
class Dash:
    def __init__(self, bot): self.bot = bot
    def _users(self, guild, ids): return {}
    async def _member(self, guild, uid): return guild.get_member(uid)
    _cached_name_ids = srv.Dashboard._cached_name_ids
class Req(dict):
    def __init__(self, guild, tier, query=None):
        super().__init__(guild=guild, tier=tier, session={"user_id": 7, "name": "u7"}); self.query = query or {}; self.match_info = {}
async def status_of(coro):
    try: r = await coro
    except srv.ApiError as e: return e.status, None
    return 200, r.data

async def main():
    db = Database(os.path.join(tempfile.mkdtemp(), "t.db")); await db.connect()
    g = Guild(); api = ModApi(Dash(Bot(db, g)), srv.ApiError)
    async def ids(flt, tier="readonly", **q):
        st, d = await status_of(api.members(Req(g, tier, {"filter": flt, **q}))); return st, ([i["id"] for i in d["items"]] if d else None), d
    print("registry")
    check("the three filters are registered, old ones intact", all(f in mi.FILTERS for f in ("no_roles", "no_avatar", "unverified", "all", "left", "invited_by")))
    print("no_roles")
    st, got, d = await ids("no_roles"); check("only the human with just @everyone (bot excluded)", st == 200 and got == [str(B)] and d["total"] == 1, got)
    st, got, _ = await ids("no_roles", q="bob"); check("combined with a name search", got == [str(B)])
    st, got, _ = await ids("no_roles", q="alice"); check("search for someone with roles -> nothing", st == 200 and got == [])
    print("no_avatar")
    st, got, _ = await ids("no_avatar"); check("humans on the default avatar, newest first (bob 3d, carol 20d); bot excluded", got == [str(B), str(C)], got)
    print("unverified (no verification set up)")
    st, got, _ = await ids("unverified"); check("400 with a clear message when no verification role exists", st == 400 and got is None)
    await db.execute("INSERT INTO verification_panels (guild_id, role_id) VALUES (1, 424242)")
    st, got, _ = await ids("unverified"); check("400 when the configured role was deleted", st == 400)
    await db.execute("UPDATE verification_panels SET role_id=60 WHERE guild_id=1")
    st, got, d = await ids("unverified"); check("humans without the verification role (bob, carol); bot excluded", st == 200 and got == [str(B), str(C)] and d["total"] == 2, got)
    st, got, _ = await ids("unverified", q="alice"); check("verified member searched under this filter -> nothing", got == [])
    print("shape / safety")
    st, got, d = await ids("no_roles"); it = d["items"][0]
    check("rows keep the normal member shape", {"id", "in_server", "joined_at", "created_at", "cases"} <= set(it) and it["in_server"] is True)
    st, _, _ = await ids("zzz"); check("unknown filter still 400", st == 400)
    st, _, _ = await ids("no_roles", tier="trial"); check("same capability as before (members.view): trial can read", st == 200)
    before = {t: (await db.fetchone(f"SELECT COUNT(*) AS n FROM {t}"))["n"] for t in ("mod_audit", "cases", "verification_panels", "member_events")}
    await ids("no_roles"); await ids("unverified"); await ids("no_avatar")
    after = {t: (await db.fetchone(f"SELECT COUNT(*) AS n FROM {t}"))["n"] for t in before}
    check("read only: no rows written anywhere", before == after)
    st, got, _ = await ids("all"); check("existing 'all' filter still lists everyone (5 incl. bot)", len(got) == 5)
    print(f"\n{passed} passed, {failed} failed"); sys.exit(1 if failed else 0)
asyncio.run(main())

"""Member Management 4D-b: CSV export of member lists (utils/memberexport.py + /mod/members/export). Discord/aiohttp FAKED, SQLite real.
Run:  python tests/test_memberexport.py   - proves the logic, NOT a real Discord server."""
import asyncio, csv, io, json, os, sys, tempfile, time
from datetime import datetime, timezone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from modfakes import *  # noqa
from stubs import STUB_DISCORD  # noqa
import discord  # noqa
from database import Database
from utils import memberexport, modperms
from web import server as srv
from web.modapi import ModApi

class FakeResp:                                   # the aiohttp stub's Response is an exception class; give it a real shape
    def __init__(self, body=None, text=None, content_type=None, status=200, **k):
        self.body, self.text, self.content_type, self.status, self.headers = body, text, content_type, status, {}
if srv.web.Response.__name__ == "Response": srv.web.Response = FakeResp

passed = failed = 0
def check(name, cond, extra=""):
    global passed, failed
    if cond: passed += 1; print("  ok  ", name)
    else: failed += 1; print("  FAIL", name, extra)
class Dash(srv.Dashboard):
    def __init__(self, bot): self.bot = bot; self.sessions = {}
    async def _body(self, request): return request.body
class Req(dict):
    def __init__(self, guild, tier, query=None):
        super().__init__(guild=guild, session={"user_id": 1, "name": "u1"}, tier=tier)
        self.body, self.query, self.match_info = {}, query or {}, {}
async def call(coro):
    try: r = await coro
    except srv.ApiError as e: return e.status, {"error": e.message}, None
    return getattr(r, "status", 200), (r.text if getattr(r, "text", None) is not None else None), r
def ts(days): return datetime.fromtimestamp(time.time() - days * 86400, timezone.utc)
def rows(text): return list(csv.reader(io.StringIO(text.lstrip("﻿"))))
class FakeRouter:
    def __init__(self): self.gets = []
    def add_get(self, path, h): self.gets.append(path)
    def add_post(self, *a): pass
    def add_put(self, *a): pass
    def add_delete(self, *a): pass
    def add_patch(self, *a): pass

async def main():
    db = Database(os.path.join(tempfile.mkdtemp(), "t.db")); await db.connect()
    g = Guild(); bot = Bot(db, g); bot.get_guild = lambda i: g if i == 1 else None; bot.user = Obj(id=555)
    mapi = ModApi(Dash(bot), srv.ApiError)
    comma = Role(30, 'Fans, "VIP"', 6); g._roles[30] = comma
    A = g.add(10 ** 17 * 1, "alice", [g.r_vip, comma]); A.joined_at = ts(2); A.avatar = "x"
    B = g.add(10 ** 17 * 2, "bob"); B.joined_at = ts(30)
    C = g.add(10 ** 17 * 3, "=HYPERLINK(\"http://evil\",\"x\")", [g.r_low], nick="@cmd"); C.joined_at = ts(1)
    D = g.add(10 ** 17 * 4, "robot"); D.bot = True; D.joined_at = ts(1)
    E = g.add(10 ** 17 * 5, "erin, \"the\" red", [g.r_low]); E.joined_at = None; E.avatar = "y"
    await db.execute("INSERT INTO verification_panels (guild_id, role_id, captcha) VALUES (1, ?, 0)", (g.r_vip.id,))
    now = int(time.time())

    print("route + capability")
    r = FakeRouter(); mapi.register(r, "/api/guilds/{gid}")
    ex, one = [i for i, p in enumerate(r.gets) if p.endswith("/mod/members/export")], [i for i, p in enumerate(r.gets) if p.endswith("/mod/members/{uid}")]
    check("export route exists and is registered BEFORE /mod/members/{uid}", ex and one and ex[0] < one[0], r.gets)
    check("members.export is admin-only and locked", modperms.CAPS["members.export"][0] == "admin" and "members.export" in modperms.LOCKED_CAPS)
    for tier, want in (("readonly", 403), ("trial", 403), ("moderator", 403), ("senior", 403), ("admin", 200)):
        s, _, _ = await call(mapi.members_export(Req(g, tier, {"filter": "in_server"}))); check(f"{tier} -> {want}", s == want, s)
    n_audit = lambda: db.fetchval("SELECT COUNT(*) FROM mod_audit WHERE action='members_export'", (), 0)
    check("refusals wrote no audit row", await n_audit() == 1)         # only the single admin success above

    print("selection")
    def sel(f): return [m.id // 10 ** 17 for m in memberexport.select(g, f, now, g.r_vip.id)]
    check("in_server: everyone present, no bots, newest join first, unknown join date last", sel("in_server") == [3, 1, 2, 5], sel("in_server"))
    check("recent: joined within 7 days (not the unknown-date member)", sel("recent") == [3, 1])
    check("no_roles: only bob", sel("no_roles") == [2])
    check("no_avatar: members still on the default avatar", sel("no_avatar") == [3, 2])
    check("unverified: those without the verification role", sel("unverified") == [3, 2, 5])
    check("new_accounts: none (ids are old snowflakes)", sel("new_accounts") == [])

    print("CSV content")
    s, body, resp = await call(mapi.members_export(Req(g, "admin", {"filter": "in_server"})))
    check("200, text/csv, attachment filename with filter and date", s == 200 and resp.content_type == "text/csv" and resp.headers["Content-Disposition"].startswith('attachment; filename="members-in_server-') and resp.headers["Content-Disposition"].endswith('.csv"'), resp.headers)
    check("starts with a UTF-8 BOM", body.startswith("﻿"))
    t = rows(body)
    check("header is the whitelist, nothing else", tuple(t[0]) == memberexport.COLUMNS and len(t[0]) == 8)
    check("one row per member, bot excluded", len(t) == 5 and not any("robot" in c for row in t for c in row))
    byid = {r_[0]: r_ for r_ in t[1:]}
    a = byid[str(A.id)]
    check("ids are plain digit strings, roles joined with ' | ' and survive quotes/commas", a[0].isdigit() and a[5] == 'VIP | Fans, "VIP"', a)
    check("verified yes/no and default_avatar yes/no", a[7] == "yes" and a[6] == "no" and byid[str(B.id)][7] == "no" and byid[str(B.id)][6] == "yes")
    check("dates are ISO 8601 UTC; unknown join date is empty", a[3].endswith("Z") and len(a[3]) == 20 and a[4].endswith("Z") and byid[str(E.id)][3] == "")
    c = byid[str(C.id)]
    check("formula injection: a name starting with = or @ is prefixed with a quote", c[1].startswith("'=HYPERLINK") and c[2] == "'@cmd", c)
    check("a name with comma and quotes round-trips", byid[str(E.id)][1] == 'erin, "the" red')
    check("no data outside the whitelist (no cases, notes, invites)", all(len(r_) == 8 for r_ in t))
    # no verification role -> verified column blank
    await db.execute("DELETE FROM verification_panels WHERE guild_id=1")
    s, body, _ = await call(mapi.members_export(Req(g, "admin", {"filter": "in_server"})))
    check("no verification role: verified column is blank, not 'no'", {r_[7] for r_ in rows(body)[1:]} == {""})

    print("refusals")
    for f in ("", "all", "left", "punished", "multiple_cases", "invited_by", "bogus", "IN_SERVER", "in_server;x"):
        s, d, _ = await call(mapi.members_export(Req(g, "admin", {"filter": f}))); check(f"filter {f!r} -> 400", s == 400, (s, d))
    s, d, _ = await call(mapi.members_export(Req(g, "admin", {"filter": "unverified"})))
    check("unverified without a working verification role -> 400 with the reason", s == 400 and "verification role" in d["error"]["error"] if isinstance(d, dict) and isinstance(d.get("error"), dict) else s == 400 and "verification role" in str(d))
    check("refused calls wrote no audit row (only the 2 successes)", await n_audit() == 3, await n_audit())

    print("audit + truncation")
    row = await db.fetchone("SELECT * FROM mod_audit WHERE action='members_export' ORDER BY id DESC LIMIT 1")
    new = json.loads(row["new_state"]) if row and row.get("new_state") else {}
    check("audit row records filter, rows and total (no member data)", new == {"filter": "in_server", "rows": 4, "total": 4}, row)
    old = memberexport.EXPORT_MAX; memberexport.EXPORT_MAX = 2
    s, body, resp = await call(mapi.members_export(Req(g, "admin", {"filter": "in_server"})))
    check("over the cap: only EXPORT_MAX rows and X-Export-Truncated", len(rows(body)) == 3 and resp.headers.get("X-Export-Truncated") == "1")
    row = await db.fetchone("SELECT * FROM mod_audit WHERE action='members_export' ORDER BY id DESC LIMIT 1")
    check("audit shows the truncation (rows 2, total 4)", json.loads(row["new_state"]) == {"filter": "in_server", "rows": 2, "total": 4})
    memberexport.EXPORT_MAX = old
    print(f"\n{passed} passed, {failed} failed"); sys.exit(1 if failed else 0)

asyncio.run(main())

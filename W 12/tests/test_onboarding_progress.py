"""Member Management 4C: onboarding progress (utils/onboarding.py member_progress/progress_overview + /mod/onboarding/progress + /me/onboarding).
Discord/aiohttp FAKED, SQLite real. Run:  python tests/test_onboarding_progress.py   - proves the logic, NOT a real Discord server."""
import asyncio, json, os, sys, tempfile, time
from datetime import datetime, timezone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from modfakes import *  # noqa
from stubs import STUB_DISCORD  # noqa
import discord  # noqa
from database import Database
from utils import onboarding
from web import server as srv
from web.modapi import ModApi
from web.selfapi import SelfApi

passed = failed = 0
def check(name, cond, extra=""):
    global passed, failed
    if cond: passed += 1; print("  ok  ", name)
    else: failed += 1; print("  FAIL", name, extra)
class Dash(srv.Dashboard):
    def __init__(self, bot): self.bot = bot; self.sessions = {}
    async def _body(self, request): return request.body
class Req(dict):
    def __init__(self, guild, tier=None, query=None, member=None, body=None):
        super().__init__(guild=guild, session={"user_id": getattr(member, "id", 1), "name": "u"}, tier=tier)
        if member is not None: self["member"] = member
        self.body, self.query, self.match_info = body or {}, query or {}, {}
async def call(coro):
    try: r = await coro
    except srv.ApiError as e: return e.status, {"error": e.message}
    return getattr(r, "status", 200), (r.data if hasattr(r, "data") else json.loads(r.body))
def ts(days_ago): return datetime.fromtimestamp(time.time() - days_ago * 86400, timezone.utc)
async def counts(db):
    return [await db.fetchval(f"SELECT COUNT(*) FROM {t}", (), 0) for t in ("onboarding_roles", "mod_audit", "member_requests")]

async def main():
    db = Database(os.path.join(tempfile.mkdtemp(), "t.db")); await db.connect()
    g = Guild(); bot = Bot(db, g); bot.get_guild = lambda i: g if i == 1 else None; bot.user = Obj(id=555)
    mapi = ModApi(Dash(bot), srv.ApiError); sapi = SelfApi(Dash(bot), srv.ApiError)
    newbie, member_r, unver = Role(20, "Newbie", 6), Role(21, "Member", 7), Role(22, "Unverified", 8)
    for r in (newbie, member_r, unver): g._roles[r.id] = r
    A = g.add(101, "alice"); A.joined_at = ts(3)
    B = g.add(102, "bob", [newbie, unver]); B.joined_at = ts(5)
    C = g.add(103, "carol", [newbie, g.r_vip, member_r]); C.joined_at = ts(9)
    D = g.add(104, "dave", [newbie, g.r_vip]); D.joined_at = ts(1)                    # verified, but "Member" not given
    E = g.add(105, "erin", [newbie, g.r_vip, member_r, unver]); E.joined_at = ts(7)   # verified, "Unverified" not taken away
    F = g.add(106, "robot"); F.bot = True; F.joined_at = ts(30)
    H = g.add(107, "hank", [newbie]); H.joined_at = None                              # unknown join date

    print("nothing configured")
    before = await counts(db)
    p = await onboarding.member_progress(bot, g, A)
    check("not configured: only the 'Joined' step, configured False, complete", p["configured"] is False and p["total"] == 1 and p["complete"] and p["steps"][0]["key"] == "joined")
    o = await onboarding.progress_overview(bot, g, "incomplete", 1, int(time.time()))
    check("overview: counts members without bots, no verification numbers, empty list", o["counts"]["members"] == 6 and o["counts"]["verified"] is None and o["total"] == 0 and o["items"] == [] and o["verification_configured"] is False and o["configured"] is False)

    await db.set("guild_config", 1, autorole=newbie.id)
    await db.execute("INSERT INTO verification_panels (guild_id, role_id, captcha) VALUES (1, ?, 0)", (g.r_vip.id,))
    for kind, rid, pos in (("verified_add", member_r.id, 0), ("verified_remove", unver.id, 0)):
        await db.execute("INSERT INTO onboarding_roles (guild_id, kind, role_id, position) VALUES (1,?,?,?)", (kind, rid, pos))
    before = await counts(db)

    check("configured flag turns on with the flow", (await onboarding.progress_overview(bot, g, "incomplete", 1, int(time.time())))["configured"] is True)

    print("member progress")
    def st(p): return {s["key"]: s["done"] for s in p["steps"]}
    pa, pb, pc, pd, pe = [await onboarding.member_progress(bot, g, m) for m in (A, B, C, D, E)]
    check("A: joined only", st(pa) == {"joined": True, "join_roles": False, "verification": False, "after_verification": False} and not pa["complete"] and pa["done"] == 1 and pa["total"] == 4)
    check("A: details name what is missing", "Newbie" in pa["steps"][1]["detail"] and "VIP" in pa["steps"][2]["detail"] and pa["steps"][3]["detail"] == "Happens after you verify.")
    check("B: welcome role yes, not verified", st(pb) == {"joined": True, "join_roles": True, "verification": False, "after_verification": False})
    check("C: everything done -> complete", pc["complete"] and pc["done"] == 4 and all(s["detail"] is None for s in pc["steps"]))
    check("D: verified but after-verification role missing", st(pd)["verification"] and not st(pd)["after_verification"] and pd["steps"][3]["detail"] == "Still to be given: Member")
    check("E: verified but 'Unverified' still held", not st(pe)["after_verification"] and pe["steps"][3]["detail"] == "Still to be taken away: Unverified")
    check("joined_at is a unix timestamp", isinstance(pa["joined_at"], int) and pa["verification_configured"] is True)
    g._roles.pop(member_r.id)
    pc2 = await onboarding.member_progress(bot, g, C)
    check("deleted 'verified_add' role no longer blocks completion", pc2["complete"] is True, pc2)
    g._roles[member_r.id] = member_r

    print("staff overview")
    now = int(time.time())
    o = await onboarding.progress_overview(bot, g, "incomplete", 1, now)
    check("counts", o["counts"] == {"members": 6, "verified": 3, "not_verified": 3, "not_verified_24h": 2, "incomplete": 5}, o["counts"])
    names = [i["name"] for i in o["items"]]
    check("incomplete list: everyone with an open step, bot excluded, oldest join first, unknown join date last", names == ["erin", "bob", "alice", "dave", "hank"], names)
    check("each row says which steps are open", [m["key"] for m in o["items"][2]["missing"]] == ["join_roles", "verification", "after_verification"] and o["items"][0]["id"] == "105" and isinstance(o["items"][0]["id"], str))
    o2 = await onboarding.progress_overview(bot, g, "not_verified", 1, now)
    check("not_verified filter", [i["name"] for i in o2["items"]] == ["bob", "alice", "hank"] and o2["total"] == 3)
    try: await onboarding.progress_overview(bot, g, "everything", 1, now); bad = False
    except onboarding.OnboardingError: bad = True
    check("unknown filter refused", bad)
    check("computing progress wrote nothing", await counts(db) == before)

    print("paging")
    for i in range(30): m = g.add(200 + i, f"u{i}"); m.joined_at = ts(20 + i * 0.01)
    o = await onboarding.progress_overview(bot, g, "incomplete", 1, now); o2 = await onboarding.progress_overview(bot, g, "incomplete", 2, now)
    o9 = await onboarding.progress_overview(bot, g, "incomplete", 9, now)
    check("25 per page, total counted, page 2 holds the rest, far page is empty", len(o["items"]) == 25 and o["total"] == 35 and len(o2["items"]) == 10 and o9["items"] == [], (len(o["items"]), o["total"], len(o2["items"])))
    check("no row repeats across pages", not set(i["id"] for i in o["items"]) & set(i["id"] for i in o2["items"]))

    print("no verification role configured")
    await db.execute("DELETE FROM verification_panels WHERE guild_id=1")
    o = await onboarding.progress_overview(bot, g, "not_verified", 1, now)
    check("not_verified is empty, counts are None, flag False", o["items"] == [] and o["total"] == 0 and o["counts"]["verified"] is None and not o["verification_configured"])
    pa = await onboarding.member_progress(bot, g, A)
    check("only the welcome-role step applies", [s["key"] for s in pa["steps"]] == ["joined", "join_roles"])
    await db.execute("INSERT INTO verification_panels (guild_id, role_id, captcha) VALUES (1, ?, 0)", (g.r_vip.id,))

    print("staff route: capabilities and input")
    for tier, want in (("readonly", 403), ("trial", 403), ("moderator", 200), ("senior", 200), ("admin", 200)):
        s, _ = await call(mapi.onboarding_progress(Req(g, tier))); check(f"GET progress {tier} -> {want}", s == want, s)
    s, d = await call(mapi.onboarding_progress(Req(g, "moderator", {"filter": "not_verified", "page": "1"})))
    check("filter + page accepted", s == 200 and d["filter"] == "not_verified" and d["page"] == 1)
    for q in ({"filter": "x"}, {"page": "0"}, {"page": "-3"}, {"page": "abc"}, {"page": "9999999"}, {"page": "1.5"}):
        s, d = await call(mapi.onboarding_progress(Req(g, "moderator", q))); check(f"bad query {q} -> 400", s == 400, (s, d))
    s, d = await call(mapi.onboarding_progress(Req(g, "moderator")))
    check("default filter is incomplete", d["filter"] == "incomplete")
    check("staff route wrote nothing (no audit row)", await counts(db) == before)

    print("member route: own progress only")
    s, d = await call(sapi.onboarding(Req(g, member=C)))
    check("C sees C's checklist", s == 200 and d["complete"] is True and "id" not in d and "members" not in d)
    s, d = await call(sapi.onboarding(Req(g, member=A, query={"user_id": "103", "member": "103", "id": "103"}, body={"user_id": 103})))
    check("a user id in the query/body is ignored: A still sees A's own checklist", d["complete"] is False and d["done"] == 1)
    check("the answer has no other member's data", set(d) == {"configured", "steps", "done", "total", "complete", "joined_at", "verification_configured"}, set(d))
    check("member route wrote nothing", await counts(db) == before)
    print(f"\n{passed} passed, {failed} failed"); sys.exit(1 if failed else 0)

asyncio.run(main())

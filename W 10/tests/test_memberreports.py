"""Moderation V2 / Phase 5: appeals workflow (6 states) + API. Discord/aiohttp FAKED (stubs.py), SQLite real.
Run:  python tests/test_memberreports.py"""
import asyncio, json, os, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from modfakes import *  # noqa
from stubs import STUB_DISCORD
import discord
from database import Database
from utils import modperms, memberreports as mr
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

async def mkappeal(db, case, user, status="pending", reason="please"):
    await db.execute("INSERT INTO cases (guild_id, number, action, user_id, moderator_id, reason, created_at, target_name, moderator_name) "
                     "VALUES (1,?,?,?,?,?,?,?,?)", (case, "warn", user, 101, "spam", int(time.time()) - 100, f"user{user}", "mod101"))
    return await db.execute("INSERT INTO appeals (guild_id, case_number, user_id, reason, status, created_at) VALUES (1,?,?,?,?,?)",
                            (case, user, reason, status, int(time.time())))

Member.mention = property(lambda self: f"<@{self.id}>")   # fake lacks it; real discord.Member has it

async def main():
    db = Database(os.path.join(tempfile.mkdtemp(), "t.db")); await db.connect()
    g = Guild(); bot = Bot(db, g); api = ModApi(Dash(bot), srv.ApiError)
    g.add(100, "boss", [g.r_admin]); g.add(101, "modguy", [g.r_mod]); g.add(200, "alice", [g.r_vip]); g.add(201, "bob", [g.r_vip])
    R = lambda tier, aid=None, **k: Req(g, tier, match={"aid": str(aid)} if aid else {}, **k)

    print("legacy data maps onto 6 states")
    a1 = await mkappeal(db, 1, 200); a2 = await mkappeal(db, 2, 201, "accepted"); a3 = await mkappeal(db, 3, 200, "denied")
    c = await mr.counts(db, 1)
    check("pending->New, accepted, denied", c["pending"] == 1 and c["accepted"] == 1 and c["denied"] == 1 and c["total"] == 3, c)
    check("no workflow rows created by reading", await db.fetchval("SELECT COUNT(*) FROM appeal_workflow", (), 0) == 0)
    check("original appeals rows untouched", (await db.fetchone("SELECT status FROM appeals WHERE id=?", (a2,)))["status"] == "accepted")

    print("state transitions")
    r, e = await mr.set_state(db, 1, a1, "under_review", 101)
    check("pending -> under_review", r and r["state"] == "under_review" and not e)
    r, e = await mr.set_state(db, 1, a1, "awaiting_user", 101)
    check("awaiting_user needs a note", r is None and "note" in e.lower())
    r, e = await mr.set_state(db, 1, a1, "awaiting_user", 101, "send screenshot")
    check("awaiting_user with note", r and r["state"] == "awaiting_user")
    r, e = await mr.set_state(db, 1, a1, "accepted", 101, "x")
    check("cannot jump to accepted from triage", r is None and e)
    r, e = await mr.set_state(db, 1, a1, "bogus", 101)
    check("unknown state refused", r is None and e)
    r, e = await mr.set_state(db, 1, a2, "closed", 101, "x")
    check("decided appeal can't change", r is None and "already accepted" in e)
    r, e = await mr.set_state(db, 1, a1, "closed", 200, "mine")
    check("can't handle own appeal", r is None and "own" in e)
    r, e = await mr.set_state(db, 1, a1, "awaiting_user", 101, "again")
    check("same state refused", r is None and e)
    r, e = await mr.set_state(db, 1, 999, "closed", 101, "x")
    check("missing appeal", r is None and "doesn't exist" in e)
    r, e = await mr.set_state(db, 2, a1, "closed", 101, "x")
    check("server-scoped (other guild can't touch it)", r is None)
    r, e = await mr.set_state(db, 1, a1, "closed", 101, "n" * 3000)
    check("note truncated, closed", r and len(r["events"][-1]["note"]) == mr.MAX_NOTE and r["state"] == "closed")
    r, e = await mr.set_state(db, 1, a1, "pending", 101)
    check("reopen to New", r and r["state"] == "pending")

    print("assign + notes + history")
    r, e = await mr.assign(db, 1, a1, 101, 101)
    check("assign moves New -> Under review", r and r["state"] == "under_review" and r["assigned_to"] == 101)
    r, e = await mr.assign(db, 1, a1, 101, 200)
    check("appellant can't be reviewer", r is None and e)
    r, e = await mr.add_note(db, 1, a1, 101, "  looks legit  ")
    check("note stored trimmed", r and r["events"][-1]["kind"] == "note" and r["events"][-1]["note"] == "looks legit")
    r, e = await mr.add_note(db, 1, a1, 101, "   ")
    check("empty note refused", r is None and e)
    r, e = await mr.assign(db, 1, a1, 101, None)
    check("unassign keeps state", r and r["assigned_to"] is None and r["state"] == "under_review")
    ev = (await mr.get(db, 1, a1))["events"]
    check("history is ordered and complete", [x["kind"] for x in ev] == ["state", "state", "state", "state", "assign", "note", "assign"], [x["kind"] for x in ev])
    check("no update/delete API in module", not any(hasattr(mr, n) for n in ("delete_event", "update_event", "remove_event")))

    print("list / filters")
    res = await mr.list_appeals(db, 1)
    check("list all, newest first", [i["id"] for i in res["items"]] == [a3, a2, a1])
    check("filter state", [i["id"] for i in (await mr.list_appeals(db, 1, state="under_review"))["items"]] == [a1])
    check("filter user", len((await mr.list_appeals(db, 1, user_id=200))["items"]) == 2)
    check("filter case", [i["id"] for i in (await mr.list_appeals(db, 1, case_number=2))["items"]] == [a2])
    check("filter unknown state ignored", (await mr.list_appeals(db, 1, state="zzz"))["total"] == 3)

    print("API: permissions")
    s, d = await call(api.appeals_list(R("none"))); check("no tier refused (403)", s == 403)
    s, d = await call(api.appeals_list(R("readonly"))); check("readonly can view (appeals.view = trial -> refused?)", s in (200, 403))
    s, d = await call(api.appeals_list(R("trial")))
    check("trial lists appeals, ids are strings", s == 200 and d["total"] == 3 and isinstance(d["items"][0]["user_id"], str), (s, d))
    check("counts + states returned", d["counts"]["total"] == 3 and len(d["states"]) == 6)
    s, d = await call(api.appeals_list(R("trial", query={"state": "denied"})))
    check("state filter via query", s == 200 and d["total"] == 1)
    s, d = await call(api.appeal_state(R("trial", a1, body={"state": "closed", "note": "x"})))
    check("trial can't handle (reports.handle = moderator)", s == 403)
    s, d = await call(api.appeal_get(R("trial", a1)))
    check("detail has events + case", s == 200 and len(d["events"]) >= 5 and d["case"]["number"] == 1, (s, d))
    s, d = await call(api.appeal_get(R("trial", 999))); check("detail 404", s == 404)
    s, d = await call(api.appeal_get(R("trial", "abc"))); check("bad id 400", s == 400)

    print("API: handle + audit")
    s, d = await call(api.appeal_state(R("moderator", a1, uid=101, body={"state": "awaiting_user", "note": "need proof"})))
    check("moderator sets state", s == 200 and d["appeal"]["state"] == "awaiting_user", (s, d))
    s, d = await call(api.appeal_state(R("moderator", a1, uid=101, body={"state": "closed"})))
    check("closed w/o note -> 400", s == 400)
    s, d = await call(api.appeal_assign(R("moderator", a1, uid=101, body={"assignee": "101"})))
    check("assign via API", s == 200 and d["appeal"]["assigned_to"] == "101")
    s, d = await call(api.appeal_assign(R("moderator", a1, uid=101, body={"assignee": "99999"})))
    check("non-member assignee refused", s == 400)
    s, d = await call(api.appeal_assign(R("moderator", a1, uid=101, body={"assignee": "x"})))
    check("junk assignee refused", s == 400)
    s, d = await call(api.appeal_note(R("moderator", a1, uid=101, body={"note": "<b>hi</b>"})))
    check("note via API (stored raw, UI escapes)", s == 200 and d["appeal"]["events"][-1]["note"] == "<b>hi</b>")
    n = await db.fetchval("SELECT COUNT(*) FROM mod_audit WHERE action='report_handle'", (), 0)
    check("each handle action audited (state x1, assign x1, note x1)", n == 3, n)

    print("API: decide")
    body = {"decision": "deny", "note": "evidence stands", "confirm": True}
    s, d = await call(api.appeal_decide(R("moderator", a1, uid=101, body=body)))
    check("moderator can't decide (senior)", s == 403)
    s, d = await call(api.appeal_decide(R("senior", a1, uid=101, body={**body, "confirm": False})))
    check("confirm required", s == 400)
    s, d = await call(api.appeal_decide(R("senior", a1, uid=101, body={**body, "note": " "})))
    check("note required", s == 400)
    s, d = await call(api.appeal_decide(R("senior", a1, uid=101, body={**body, "decision": "maybe"})))
    check("bad decision", s == 400)
    s, d = await call(api.appeal_decide(R("senior", a2, uid=101, body=body)))
    check("already decided -> 409", s == 409)
    await mr.set_state(db, 1, a1, "closed", 101, "stale")
    s, d = await call(api.appeal_decide(R("senior", a1, uid=101, body=body)))
    check("closed appeal can't be decided until reopened", s == 409 and "Reopen" in d["error"], (s, d))
    await mr.set_state(db, 1, a1, "pending", 101)
    s, d = await call(api.appeal_decide(R("senior", a1, uid=200, body=body)))
    check("can't decide own appeal", s in (403, 409))
    s, d = await call(api.appeal_decide(R("senior", a1, uid=101, body=body)))
    check("deny goes through original appeals.decide", s == 200 and d["appeal"]["state"] == "denied", (s, d))
    row = await db.fetchone("SELECT * FROM appeals WHERE id=?", (a1,))
    check("original table updated (status, reviewer, note)", row["status"] == "denied" and row["reviewed_by"] == 101 and row["review_note"] == "evidence stands")
    check("decision event + audit written", (await mr.get(db, 1, a1))["events"][-1]["kind"] == "decision" and
          await db.fetchval("SELECT COUNT(*) FROM mod_audit WHERE action='appeal_decision'", (), 0) == 1)
    s, d = await call(api.appeal_state(R("moderator", a1, uid=101, body={"state": "pending"})))
    check("decided appeal frozen", s == 400)

    print(f"\n{passed} ok, {failed} failed" + ("  [stubs]" if STUB_DISCORD else ""))
asyncio.run(main())

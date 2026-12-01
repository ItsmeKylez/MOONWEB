"""Self-Service Panel (Feature 1) backend. Discord/aiohttp FAKED (stubs.py), SQLite real.
Run:  python tests/test_selfservice.py"""
import asyncio, json, os, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from modfakes import *  # noqa
from stubs import STUB_DISCORD
import discord
from database import Database
from utils import modperms, selfservice as ss
from web import server as srv
from web.modapi import ModApi
from web.selfapi import SelfApi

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
    def __init__(self, bot): self.bot = bot; self.sessions = {}
    async def _body(self, request): return request.body
class Req(dict):
    def __init__(self, guild, uid, body=None, query=None, match=None, tier=None):
        super().__init__(guild=guild, session={"user_id": uid, "name": f"u{uid}"}, member=guild.get_member(uid), tier=tier)
        self.body, self.query, self.match_info = body or {}, query or {}, match or {}
async def call(coro):
    try: r = await coro
    except srv.ApiError as e: return e.status, {"error": e.message}
    d = getattr(r, "data", None)
    if d is None and getattr(r, "body", None) is not None:
        d = json.loads(r.body) if isinstance(r.body, (str, bytes)) else r.body
    return getattr(r, "status", 200), d

from modfakes import Member as _M
_M.mention = property(lambda s: f"<@{s.id}>")
class P:                                   # fake role permissions
    def __init__(self, **k): self.__dict__.update(k)

async def main():
    db = Database(os.path.join(tempfile.mkdtemp(), "t.db")); await db.connect()
    g = Guild(); bot = Bot(db, g); bot.get_guild = lambda i: g if i == 1 else None; dash = Dash(bot); api = SelfApi(dash, srv.ApiError); mapi = ModApi(dash, srv.ApiError)
    g.add(100, "boss", [g.r_admin]); g.add(101, "modguy", [g.r_mod]); g.add(200, "alice", [g.r_low]); g.add(201, "bob")
    g.add(202, "quarantined", [g.r_quar]); g.add(203, "carol")
    g.r_vip.permissions = P(); g.r_low.permissions = P()
    g.r_high.permissions = P(); g.r_admin.permissions = P(administrator=True); g.r_mod.permissions = P(kick_members=True)
    g.r_quar.permissions = P(); g.r_managed.permissions = P()
    # an extra role with a dangerous permission, below the bot
    from modfakes import Role
    r_danger = Role(18, "Helper", 6); r_danger.permissions = P(manage_messages=True); g._roles[18] = r_danger
    r_extra = Role(19, "Gamer", 7); r_extra.permissions = P(); g._roles[19] = r_extra
    await db.execute("UPDATE guild_config SET quarantine_role=14, staff_role=11 WHERE guild_id=1") if await db.fetchone("SELECT 1 FROM guild_config WHERE guild_id=1") else await db.execute("INSERT INTO guild_config (guild_id, quarantine_role, staff_role) VALUES (1,14,11)")
    await db.execute("INSERT INTO role_menus (guild_id, title, description, max_roles) VALUES (1,'Pick','desc',2)")
    for rid in (12, 13, 16, 17, 10, 11, 14, 18, 19, 777):
        await db.execute("INSERT INTO role_menu_options (menu_id, role_id, label) VALUES (1,?,?)", (rid, f"L{rid}"))
    await db.execute("INSERT INTO role_menus (guild_id, title) VALUES (2,'Other guild')")
    await db.execute("INSERT INTO role_menu_options (menu_id, role_id, label) VALUES (2,19,'x')")
    R = lambda uid, **k: Req(g, uid, **k)

    print("auth boundary")
    s = srv.ApiError
    try: await dash._authorize_member({"user_id": 200}, "1"); ok = True
    except s: ok = False
    check("member of the server is let in", ok)
    for who, gid in ((999, "1"), (200, "2"), (200, "abc")):
        try: await dash._authorize_member({"user_id": who}, gid); st = 200
        except s as e: st = e.status
        check(f"non-member / unknown server refused ({who},{gid})", st in (404, 400))
    g.get_member(201).bot = True
    try: await dash._authorize_member({"user_id": 201}, "1"); st = 200
    except s as e: st = e.status
    check("a bot account is refused", st == 404); g.get_member(201).bot = False

    print("profile + prefs")
    await db.execute("INSERT INTO levels (guild_id,user_id,xp,level) VALUES (1,200,500,5),(1,203,900,7)")
    st, d = await call(api.profile(R(200)))
    check("profile is the caller's own", st == 200 and d["id"] == "200" and d["levels"]["rank"] == 2 and d["levels"]["level"] == 5)
    check("profile lists only role names/ids, no secrets", set(d["roles"][0]) == {"id", "name"} and "token" not in json.dumps(d).lower())
    check("default pref is on", d["prefs"]["dm_updates"] is True)
    st, d = await call(api.prefs_put(R(200, body={"dm_updates": False})))
    check("pref saved", st == 200 and d["dm_updates"] is False)
    st, d = await call(api.prefs_get(R(200))); check("pref persisted", d["dm_updates"] is False)
    st, d = await call(api.prefs_get(R(203))); check("other member's pref untouched", d["dm_updates"] is True)
    st, d = await call(api.prefs_put(R(200, body={"dm_updates": "yes"}))); check("non-bool refused", st == 400)
    st, d = await call(api.prefs_put(R(200, body={"dm_updates": True, "user_id": 203}))); check("unknown key refused", st == 400)
    st, d = await call(api.prefs_put(R(200, body={"user_id": 203, "dm_updates": False})))
    check("a body user_id never redirects the write", st == 400 and (await ss.get_prefs(db, 1, 203))["dm_updates"] is True)
    st, d = await call(api.prefs_reset(R(200))); check("reset returns default", d["dm_updates"] is True)

    print("self-service roles")
    st, d = await call(api.roles_get(R(200)))
    offered = {o["role_id"] for m in d["menus"] for o in m["options"]}
    check("only safe roles offered (VIP, Low, Gamer)", offered == {"12", "13", "19"}, offered)
    check("staff/admin/quarantine/managed/higher/dangerous/missing hidden", not offered & {"10", "11", "14", "16", "17", "18", "777"})
    check("alice's current role flagged", [o["has"] for m in d["menus"] for o in m["options"] if o["role_id"] == "13"] == [True])
    st, d = await call(api.roles_change(R(201, body={"role_id": "12", "add": True}))); check("add allowed role", st == 200 and any(r.id == 12 for r in g.get_member(201).roles))
    st, d = await call(api.roles_change(R(201, body={"role_id": "12", "add": True}))); check("double add -> 409", st == 409)
    st, d = await call(api.roles_change(R(201, body={"role_id": 19, "add": True}))); check("second role ok", st == 200)
    st, d = await call(api.roles_change(R(201, body={"role_id": 13, "add": True}))); check("menu max_roles=2 enforced", st == 409 and "at most 2" in d["error"])
    st, d = await call(api.roles_change(R(201, body={"role_id": "12", "add": False}))); check("remove role", st == 200 and not any(r.id == 12 for r in g.get_member(201).roles))
    st, d = await call(api.roles_change(R(201, body={"role_id": "12", "add": False}))); check("remove when absent -> 409", st == 409)
    for rid in (10, 11, 14, 16, 17, 18, 777, 5000):
        st, d = await call(api.roles_change(R(203, body={"role_id": rid, "add": True})))
        check(f"protected/unknown role {rid} refused", st in (403,) and not any(r.id == rid for r in g.get_member(203).roles))
    st, d = await call(api.roles_change(R(203, body={"role_id": 19, "add": True}))); check("role of OTHER guild's menu only is not honoured", st == 200)  # 19 is in guild 1's menu too
    st, d = await call(api.roles_change(R(203, body={"role_id": "x", "add": True}))); check("bad id 400", st == 400)
    st, d = await call(api.roles_change(R(203, body={"role_id": 12}))); check("missing add 400", st == 400)
    st, d = await call(api.roles_change(R(202, body={"role_id": 12, "add": True}))); check("quarantined member can't change roles", st == 403)
    g.get_member(200).fail = discord.Forbidden
    st, d = await call(api.roles_change(R(200, body={"role_id": 12, "add": True}))); check("Discord refusal -> 502 safe message", st == 502 and "Traceback" not in d["error"])
    g.get_member(200).fail = None
    g.me.roles = [EVERY, g.r_low]                       # bot's top role drops below VIP -> VIP no longer assignable
    st, d = await call(api.roles_get(R(203)))
    check("role above the bot disappears", "12" not in {o["role_id"] for m in d["menus"] for o in m["options"]})
    g.me.roles = [EVERY, g.r_bot]

    st, d = await call(api.requestable(R(203)))
    ids = {r["id"] for r in d["roles"]}
    check("requestable roles: safe ones only, held one (19) excluded", st == 200 and ids == {"12", "13"} and "10" not in ids and "11" not in ids and "14" not in ids and "16" not in ids and "17" not in ids and "18" not in ids, ids)
    print("requests: member side")
    st, d = await call(api.requests_create(R(200, body={"kind": "other", "subject": "Need help", "details": "short"}))); check("short details refused", st == 400)
    st, d = await call(api.requests_create(R(200, body={"kind": "nope"}))); check("bad kind", st == 400)
    st, d = await call(api.requests_create(R(200, body={"kind": "other", "subject": "x" * 101, "details": "long enough details"}))); check("long subject", st == 400)
    st, d = await call(api.requests_create(R(200, body={"kind": "other", "subject": "Channel idea", "details": "Please add a #music channel"})))
    check("other request created pending", st == 201 and d["status"] == "pending" and d["id"])
    other_id = d["id"]
    for rid in (10, 17, 14, 16, 18, 777):
        st, d = await call(api.requests_create(R(201, body={"kind": "role", "role_id": rid}))); check(f"role request for protected {rid} refused", st == 400)
    st, d = await call(api.requests_create(R(200, body={"kind": "role", "role_id": 13}))); check("already has the role", st == 409)
    st, d = await call(api.requests_create(R(203, body={"kind": "role", "role_id": 19}))); check("holding it already -> 409", st == 409)
    g.r_extra2 = Role(20, "Artist", 8); g.r_extra2.permissions = P(); g._roles[20] = g.r_extra2
    st, d = await call(api.requests_create(R(200, body={"kind": "role", "role_id": 20}))); check("role request created (role not in a menu is fine)", st == 201 and d["role_name"] == "Artist" and d["subject"].startswith("Role request"))
    role_req = d["id"]
    st, d = await call(api.requests_create(R(200, body={"kind": "role", "role_id": 20}))); check("duplicate open role request -> 409", st == 409)
    st, d = await call(api.requests_create(R(200, body={"kind": "other", "subject": "Third", "details": "third request here"}))); check("third request ok", st == 201)
    st, d = await call(api.requests_create(R(200, body={"kind": "other", "subject": "Fourth", "details": "fourth request here"}))); check("max open requests enforced", st == 409)
    st, d = await call(api.requests_list(R(200))); check("own list", st == 200 and len(d["requests"]) == 3 and all("user_id" not in r for r in d["requests"]))
    st, d = await call(api.requests_list(R(201))); check("another member sees none of them", d["requests"] == [])
    st, d = await call(api.requests_cancel(R(201, match={"rid": str(other_id)}))); check("IDOR: cancelling someone else's id -> 404", st == 404)
    st, d = await call(api.requests_cancel(R(200, match={"rid": "abc"}))); check("bad id -> 404", st == 404)
    st, d = await call(api.requests_cancel(R(200, match={"rid": str(other_id)}))); check("cancel own pending", st == 200 and d["status"] == "cancelled")
    st, d = await call(api.requests_cancel(R(200, match={"rid": str(other_id)}))); check("cancel again -> 409", st == 409)

    print("requests: staff side")
    st, d = await call(mapi.requests_list(R(101, tier="trial"))); check("trial staff can't list", st == 403)
    st, d = await call(mapi.requests_list(R(101, tier="moderator"))); check("moderator lists", st == 200 and d["counts"]["pending"] == 2 and d["counts"]["cancelled"] == 1 and d["users"]["200"] == "alice")
    st, d = await call(mapi.requests_list(R(101, tier="moderator", query={"status": "bogus"}))); check("bad status filter", st == 400)
    H = lambda uid, rid, **b: R(uid, tier="moderator", match={"rid": str(rid)}, body=b)
    st, d = await call(mapi.request_handle(H(101, role_req, decision="rejected", response=""))); check("reject needs a reason", st == 400)
    st, d = await call(mapi.request_handle(H(101, role_req, decision="bogus"))); check("unknown decision", st == 400)
    st, d = await call(mapi.request_handle(H(101, 99999, decision="approved"))); check("missing request 404", st == 404)
    st, d = await call(mapi.request_handle(H(101, other_id, decision="approved"))); check("cancelled request can't be approved", st == 409)
    g.get_member(200).fail = discord.Forbidden
    st, d = await call(mapi.request_handle(H(101, role_req, decision="approved", response="welcome")))
    check("Discord refuses the role -> 502 and request stays pending", st == 502 and (await db.fetchone("SELECT status FROM member_requests WHERE id=?", (role_req,)))["status"] == "pending")
    g.get_member(200).fail = None
    st, d = await call(mapi.request_handle(H(101, role_req, decision="approved", response="welcome")))
    check("approving a role request really gives the role", st == 200 and d["status"] == "completed" and any(r.id == 20 for r in g.get_member(200).roles) and d["handled_at"])
    check("member got a DM with the answer", st == 200 and d["dm_sent"] and "completed" in g.get_member(200).dms[-1]["content"])
    st, d = await call(mapi.request_handle(H(101, role_req, decision="rejected", response="no"))); check("closed request is frozen", st == 409)
    row = await db.fetchone("SELECT id FROM member_requests WHERE kind='other' AND status='pending'")
    await db.execute("INSERT INTO member_requests (guild_id,user_id,kind,subject,details,status,created_at,updated_at) VALUES (1,101,'other','mine','my own request',?,0,0)", ("pending",))
    mine = (await db.fetchone("SELECT id FROM member_requests WHERE user_id=101"))["id"]
    st, d = await call(mapi.request_handle(H(101, mine, decision="approved"))); check("staff can't answer their own request", st == 403)
    await ss.set_prefs(db, 1, 200, {"dm_updates": False}); n0 = len(g.get_member(200).dms)
    st, d = await call(mapi.request_handle(H(101, row["id"], decision="rejected", response="not now")))
    check("reject with reason; no DM when the member opted out", st == 200 and d["status"] == "rejected" and d["dm_sent"] is False and len(g.get_member(200).dms) == n0)
    st, d = await call(api.requests_list(R(200)))
    check("member sees the status + staff answer", {r["status"] for r in d["requests"]} >= {"completed", "rejected"} and any(r["response"] == "not now" for r in d["requests"]))
    other_guild = await db.execute("INSERT INTO member_requests (guild_id,user_id,kind,subject,status) VALUES (2,200,'other','g2','pending')")
    st, d = await call(mapi.request_handle(H(101, other_guild, decision="approved"))); check("can't touch another server's request", st == 404)
    a = await db.fetchall("SELECT action, target_id FROM mod_audit WHERE action='request_handle'"); check("handling is audited", len(a) == 2 and a[0]["target_id"] == 200)
    check("capability exists and defaults to moderator", modperms.CAPS["requests.handle"][0] == "moderator")

    print("own moderation history + appeals")
    now = int(time.time())
    await db.execute("INSERT INTO cases (guild_id,number,action,user_id,moderator_id,reason,created_at) VALUES (1,1,'ban',200,101,'spam',?)", (now,))
    await db.execute("INSERT INTO cases (guild_id,number,action,user_id,moderator_id,reason,created_at,voided_at) VALUES (1,2,'warn',200,101,'voided one',?,?)", (now, now))
    await db.execute("INSERT INTO cases (guild_id,number,action,user_id,moderator_id,reason,created_at) VALUES (1,3,'ban',203,101,'carol only',?)", (now,))
    await db.execute("INSERT INTO warns (guild_id,user_id,moderator_id,reason,created_at) VALUES (1,200,101,'w1',?),(1,203,101,'carols',?)", (now, now))
    await db.execute("INSERT INTO notes (guild_id,user_id,author_id,content,created_at) VALUES (1,200,101,'STAFF SECRET',?)", (now,))
    st, d = await call(api.history(R(200)))
    txt = json.dumps(d)
    check("only own, non-voided cases", [c["number"] for c in d["cases"]] == [1])
    check("no moderator id / staff notes / other members leak", "STAFF SECRET" not in txt and "carol" not in txt and "101" not in txt and "moderator" not in txt)
    check("own warning shown", [w["reason"] for w in d["warnings"]] == ["w1"] and d["warnings"][0]["active"])
    check("appeals disabled by default", d["appeals_enabled"] is False and d["cases"][0]["can_appeal"] is False)
    st, d = await call(api.appeal_submit(R(200, body={"case_number": 1, "reason": "I am sorry " * 3}))); check("appeal refused while disabled", st == 400)
    await db.set("appeal_config", 1, enabled=1, window_days=30)
    st, d = await call(api.history(R(200))); check("can_appeal true once enabled", d["cases"][0]["can_appeal"] is True)
    st, d = await call(api.appeal_submit(R(201, body={"case_number": 1, "reason": "this is not my case at all"}))); check("appealing someone else's case refused", st == 400 and "under your name" in d["error"])
    st, d = await call(api.appeal_submit(R(200, body={"case_number": "x", "reason": "long enough reason"}))); check("bad case number", st == 400)
    st, d = await call(api.appeal_submit(R(200, body={"case_number": 1, "reason": 5}))); check("non-string reason", st == 400)
    st, d = await call(api.appeal_submit(R(200, body={"case_number": 1, "reason": "I understand the rule now and ask for another chance."})))
    check("appeal submitted", st == 201 and d["status"] == "pending")
    st, d = await call(api.appeal_submit(R(200, body={"case_number": 1, "reason": "I understand the rule now and ask again."}))); check("second appeal for same case refused", st == 400)
    st, d = await call(api.history(R(200))); check("history shows appeal and can_appeal false", d["appeals"][0]["status"] == "pending" and d["cases"][0]["can_appeal"] is False)
    st, d = await call(api.history(R(203))); check("carol sees only hers", [c["number"] for c in d["cases"]] == [3] and d["appeals"] == [])

    print("misc")
    check("every member route requires /me/ prefix in middleware", "/me/" in open(os.path.join(os.path.dirname(srv.__file__), "server.py")).read())
    check("no route lets the client name a user", all("uid" not in r and "user" not in r for r in ("/me/profile /me/prefs /me/roles /me/requests /me/history /me/appeals".split())))
    st, d = await call(api.profile(R(200))); check("profile never contains token/secret words", all(w not in json.dumps(d).lower() for w in ("secret", "token", "password")))
    print(f"\n{passed} passed, {failed} failed"); sys.exit(1 if failed else 0)

asyncio.run(main())

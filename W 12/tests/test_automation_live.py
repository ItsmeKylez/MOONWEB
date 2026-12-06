"""Feature 6 / stage 6B: automation executors, event dispatch, loop guard through the member-event hook, and the /mod/automations API.
Discord and aiohttp are FAKED (stubs.py / modfakes.py), SQLite is real.  Run:  python tests/test_automation_live.py
Proves the logic only; NOTHING here has run on a real Discord server."""
import asyncio, json, os, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from modfakes import *  # noqa
from stubs import STUB_DISCORD  # noqa
import discord  # noqa
from database import Database
from utils import automation as au, automation_exec as ax, membertrack, modperms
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
    def __init__(self, guild, tier, body=None, rid=None, query=None):
        super().__init__(guild=guild, session={"user_id": 1, "name": "u1"}, tier=tier)
        self.body, self.query, self.match_info = body if body is not None else {}, query or {}, ({"id": str(rid)} if rid is not None else {})
async def call(coro):
    try: r = await coro
    except srv.ApiError as e: return e.status, {"error": e.message}
    return getattr(r, "status", 200), (r.data if hasattr(r, "data") else json.loads(r.body))
class FakePerms:
    def __init__(self, view=True, send=True): self.view_channel, self.send_messages = view, send
class FakeChan:
    def __init__(self, i, name, send=True): self.id, self.name, self.sent, self._send = i, name, [], send
    def permissions_for(self, me): return FakePerms(True, self._send)
    async def send(self, **kw): self.sent.append(kw)
def rule(**k):
    d = {"version": 1, "name": "R", "trigger": {"type": "member_joined"}, "conditions": [], "actions": [{"type": "add_role", "role_id": 12}]}
    d.update(k); return d
async def store(db, defn, enabled=True, gid=1):
    rid = await db.execute("INSERT INTO automations (guild_id,name,enabled,definition_json,version,created_at,updated_at) VALUES (?,?,?,?,1,0,0)", (gid, defn["name"], int(enabled), json.dumps(defn)))
    return rid
async def runs(db, w="1=1", p=()): return await db.fetchall(f"SELECT * FROM automation_runs WHERE {w} ORDER BY id", p)
async def reset(db):
    await db.execute("DELETE FROM automations"); await db.execute("DELETE FROM automation_runs"); au.reset_guard()

async def main():
    db = Database(os.path.join(tempfile.mkdtemp(), "t.db")); await db.connect()
    g = Guild(); bot = Bot(db, g); bot.get_guild = lambda i: g if i == 1 else None; bot.user = Obj(555)
    chan = FakeChan(900, "welcome"); nosend = FakeChan(901, "locked", send=False)
    g.get_channel = lambda i: {900: chan, 901: nosend}.get(i)
    g.text_channels = [chan, nosend]
    await db.set("guild_config", 1, staff_role=g.r_mod.id)
    alice = g.add(200, "alice"); NOW = int(time.time())
    VIP, LOW = g.r_vip, g.r_low
    ev = lambda kind="join", uid=200, rid=None, eid=1, data=None, at=None: dict(bot=bot, guild_id=1, user_id=uid, kind=kind, event_id=eid, data=({"role_id": rid} if rid else data), at=at)
    async def run(**k):
        a = ev(**k); return await ax.run_event(a["bot"], a["guild_id"], a["user_id"], a["kind"], a["event_id"], a["data"], a["at"])

    print("add_role / remove_role")
    r1 = await store(db, rule(name="Give VIP"))
    out = await run(eid=1)
    check("join rule gives the role", out and out[0]["status"] == "ok" and VIP in alice.roles and alice.calls == [("add", [12])], out)
    check("run is logged with the member and trigger", (await runs(db))[0]["status"] == "ok" and (await runs(db))[0]["user_id"] == 200 and (await runs(db))[0]["trigger"] == "member_joined")
    out = await run(eid=2)
    check("member already has it: Skip (ok run with a note), no second Discord call, no failure counted", out[0]["status"] == "ok" and "skipped" in out[0]["detail"] and len(alice.calls) == 1 and (await db.fetchval("SELECT consecutive_failures FROM automations WHERE id=?", (r1,))) == 0)
    out = await run(eid=1)
    check("the same event again (replay) is a duplicate", out[0]["status"] == "duplicate" and len(alice.calls) == 1)
    await reset(db); alice.roles = [EVERY]; alice.calls.clear()
    for bad_role, why in ((g.r_admin, "higher"), (g.r_high, "Higher"), (g.r_managed, "Managed"), (g.r_mod, "Staff")):
        rid = await store(db, rule(name="Unsafe", actions=[{"type": "add_role", "role_id": bad_role.id}]))
        out = await run(eid=10 + bad_role.id)
        check(f"unsafe role {bad_role.name} refused at run time (stored rule bypassing the API): nothing given", out[0]["status"] == "failed" and why.lower() in out[0]["detail"].lower() and bad_role not in alice.roles and not alice.calls, out)
        await db.execute("DELETE FROM automations")
    await reset(db)
    await store(db, rule(name="Timed", actions=[{"type": "add_role", "role_id": 13, "duration_seconds": 3600}]))
    await run(eid=20)
    tr = await db.fetchall("SELECT * FROM temp_roles")
    check("duration schedules the existing temp-role timer", LOW in alice.roles and len(tr) == 1 and tr[0]["role_id"] == 13 and abs(tr[0]["expires_at"] - (NOW + 3600)) < 30 and tr[0]["created_by"] == 555)
    await reset(db); alice.roles = [EVERY, VIP]; alice.calls.clear()
    await store(db, rule(name="Take VIP", trigger={"type": "member_verified"}, actions=[{"type": "remove_role", "role_id": 12}]))
    out = await run(kind="verified", rid=99, eid=30)
    check("remove_role takes the role away", out[0]["status"] == "ok" and VIP not in alice.roles and alice.calls == [("remove", [12])])
    out = await run(kind="verified", rid=99, eid=31)
    check("role not held: skipped, not an error", out[0]["status"] == "ok" and "skipped" in out[0]["detail"] and len(alice.calls) == 1)
    await reset(db); alice.roles = [EVERY]; alice.calls.clear(); alice.fail = discord.Forbidden
    r2 = await store(db, rule(name="Fails"))
    out = await run(eid=40); alice.fail = None
    check("a Discord error is a failure: logged, counted, never raised", out[0]["status"] == "failed" and (await db.fetchval("SELECT consecutive_failures FROM automations WHERE id=?", (r2,))) == 1)

    print("send_dm / post_message / add_note")
    await reset(db); alice.roles = [EVERY]; alice.calls.clear(); alice.dms.clear()
    await store(db, rule(name="Hello", actions=[{"type": "send_dm", "text": "Welcome!"}, {"type": "post_message", "channel_id": 900, "text": "Say hi"}, {"type": "add_note", "text": "joined"}]))
    out = await run(eid=50)
    note = await db.fetchone("SELECT * FROM notes")
    check("DM has the text + automatic footer and no mentions", out[0]["status"] == "ok" and alice.dms and alice.dms[0]["content"].startswith("Welcome!") and "Automatic message" in alice.dms[0]["content"] and alice.dms[0]["allowed_mentions"] is None)
    check("channel post: text only, allowed_mentions none", chan.sent and chan.sent[0]["content"] == "Say hi" and chan.sent[0]["allowed_mentions"] is None)
    check("note is written as the bot with the rule name", note and note["author_id"] == 555 and note["user_id"] == 200 and note["content"] == "[Automation: Hello] joined")
    await reset(db); alice.dms.clear()
    async def closed(**kw): raise discord.Forbidden("closed")
    alice.send = closed
    await store(db, rule(name="DM closed", actions=[{"type": "send_dm", "text": "hi"}, {"type": "add_note", "text": "after"}]))
    out = await run(eid=51)
    check("closed DMs are a Skip: run ok, later actions still run, no failure", out[0]["status"] == "ok" and "DMs closed" in out[0]["detail"] and (await db.fetchval("SELECT consecutive_failures FROM automations")) == 0 and await db.fetchval("SELECT COUNT(*) FROM notes WHERE content LIKE '%after%'") == 1)
    async def http(**kw): raise discord.HTTPException("boom")
    alice.send = http; await db.execute("DELETE FROM automation_runs")
    out = await run(eid=52); check("other DM errors are skipped too", out[0]["status"] == "ok" and "could not be sent" in out[0]["detail"])
    await reset(db); chan.sent.clear()
    await store(db, rule(name="Locked post", actions=[{"type": "post_message", "channel_id": 901, "text": "x"}]))
    out = await run(eid=53); check("bot can't send there: failure, nothing sent", out[0]["status"] == "failed" and not nosend.sent)
    await reset(db)
    await store(db, rule(name="Gone chan", actions=[{"type": "post_message", "channel_id": 777, "text": "x"}]))
    out = await run(eid=54); check("deleted channel: failure", out[0]["status"] == "failed" and "no longer exists" in out[0]["detail"])

    print("conditions and facts")
    await reset(db); alice.roles = [EVERY, LOW]; alice.calls.clear()
    await store(db, rule(name="Lacks", conditions=[{"type": "lacks_role", "role_id": 13}, {"type": "account_older_than_days", "days": 30}]))
    out = await run(eid=60)
    check("lacks_role: member has it -> rule does not fire", out[0]["status"] == "skipped_conditions" and not alice.calls)
    alice.roles = [EVERY]; out = await run(eid=61)
    check("no role held + old account (snowflake) -> fires", out[0]["status"] == "ok" and VIP in alice.roles)
    await reset(db); alice.roles = [EVERY]; alice.calls.clear()
    await db.execute("INSERT INTO member_invites (guild_id,user_id,joined_at,code,confidence) VALUES (1,200,0,'abc','exact')")
    await store(db, rule(name="Invite", conditions=[{"type": "invite_code_is", "code": "abc"}]))
    check("invite_code_is uses the recorded invite", (await run(eid=62))[0]["status"] == "ok")
    await reset(db); alice.roles = [EVERY]
    await store(db, rule(name="Role trig", trigger={"type": "role_added", "role_id": 13}, actions=[{"type": "add_note", "text": "got low"}]))
    check("role trigger: other role does not fire", (await run(kind="role_add", rid=12, eid=63)) == [])
    check("role trigger: right role fires", (await run(kind="role_add", rid=13, eid=64))[0]["status"] == "ok")

    print("dispatch guards")
    await reset(db); await store(db, rule(name="Any"))
    n = await db.fetchval("SELECT COUNT(*) FROM automation_runs")
    check("old event (import / back-fill) never triggers", await run(eid=70, at=NOW - 1000) == [])
    check("bot join never triggers", await run(eid=71, data={"bot": True}) == [])
    check("member who left: nothing", await run(uid=999, eid=72) == [] and await db.fetchval("SELECT COUNT(*) FROM automation_runs") == n)
    check("event kinds without trigger (nickname) ignored", await ax.run_event(bot, 1, 200, "nickname", 1, None, None) == [])
    await db.execute("UPDATE automations SET enabled=0")
    check("no enabled rule: nothing", await run(eid=73) == [])
    check("other server: nothing", await ax.run_event(bot, 2, 200, "join", 1, None, None) == [])

    print("loop guard (no chains)")
    await reset(db); alice.roles = [EVERY]; alice.calls.clear()
    await store(db, rule(name="A: join gives VIP"))
    await store(db, rule(name="B: on VIP added", trigger={"type": "role_added", "role_id": 12}, actions=[{"type": "add_role", "role_id": 13}]))
    await run(eid=80)
    out = await run(kind="role_add", rid=12, eid=81)
    check("A's role grant does NOT fire B", out and out[0]["status"] == "skipped_loop" and LOW not in alice.roles and alice.calls == [("add", [12])], (out, alice.calls))
    await reset(db); alice.roles = [EVERY]; alice.calls.clear(); au.reset_guard()
    await store(db, rule(name="B alone", trigger={"type": "role_added", "role_id": 12}, actions=[{"type": "add_role", "role_id": 13}]))
    out = await run(kind="role_add", rid=12, eid=82)
    check("a role added by a human (no mark) fires B normally", out and out[0]["status"] == "ok" and LOW in alice.roles)
    await reset(db); alice.roles = [EVERY]; alice.calls.clear(); au.reset_guard()
    await store(db, rule(name="A: join gives VIP"))
    await store(db, rule(name="B: on VIP added", trigger={"type": "role_added", "role_id": 12}, actions=[{"type": "add_role", "role_id": 13}]))
    await reset(db); alice.roles = [EVERY]; alice.calls.clear()
    await db.set("guild_config", 1, verified_role=LOW.id)
    await store(db, rule(name="Gives the verification role", actions=[{"type": "add_role", "role_id": 13}]))
    await store(db, rule(name="On verified", trigger={"type": "member_verified"}, actions=[{"type": "add_note", "text": "verified"}]))
    await run(eid=83)
    out = await run(kind="verified", rid=13, eid=84)
    check("giving the verification role does NOT fire the 'verified' rule", out and out[0]["status"] == "skipped_loop" and not await db.fetchval("SELECT COUNT(*) FROM notes WHERE content LIKE '%On verified%'"))
    await db.set("guild_config", 1, verified_role=None)

    print("hook from membertrack.record_event")
    await reset(db); alice.roles = [EVERY]; alice.calls.clear()
    hook = ax.make_hook(bot); membertrack.EVENT_HOOKS.append(hook)
    await store(db, rule(name="Hooked"))
    eid = await membertrack.record_event(db, 1, 200, "join")
    await asyncio.sleep(0.1)
    check("a stored join event triggers the rule (event id is the dedupe key)", VIP in alice.roles and (await runs(db))[0]["dedupe_key"] == f"member_joined:200:{eid}", await runs(db))
    n = len(await runs(db)); await membertrack.record_event(db, 1, 200, "nickname"); await membertrack.record_event(db, 1, 200, "join", at=NOW - 5000); await asyncio.sleep(0.1)
    check("nickname events and old joins don't trigger", len(await runs(db)) == n)
    def broken(*a): raise RuntimeError("hook bug")
    membertrack.EVENT_HOOKS.insert(0, broken)
    ok = await membertrack.record_event(db, 1, 200, "voice_join", channel_id=1)
    eid2 = await membertrack.record_event(db, 1, 200, "role_add", data={"role_id": 12})
    check("a broken hook never breaks event recording", ok and eid2 and await db.fetchval("SELECT COUNT(*) FROM member_events WHERE kind='role_add'") == 1)
    membertrack.EVENT_HOOKS.clear()
    check("hook list is empty again after the test", not membertrack.EVENT_HOOKS)

    print("API: capabilities, create, validation, audit")
    await reset(db)
    mapi = ModApi(Dash(bot), srv.ApiError)
    check("caps exist; manage is admin-locked", modperms.CAPS["automations.view"][0] == "moderator" and "automations.manage" in modperms.LOCKED_CAPS)
    for tier, want in (("readonly", 403), ("trial", 403), ("moderator", 200), ("admin", 200)):
        st, _ = await call(mapi.automations_list(Req(g, tier))); check(f"GET list {tier} -> {want}", st == want, st)
    for tier, want in (("moderator", 403), ("senior", 403), ("admin", 201)):
        st, d = await call(mapi.automations_create(Req(g, tier, rule(name=f"c-{tier}")))); check(f"POST create {tier} -> {want}", st == want, (st, d))
    items = (await call(mapi.automations_list(Req(g, "moderator"))))[1]
    it = items["items"][0]
    check("saved DISABLED; ids go out as strings; vocabulary and limits present; moderator cannot manage", len(items["items"]) == 1 and it["enabled"] is False and it["definition"]["actions"][0]["role_id"] == "12" and "kick" not in items["vocabulary"]["actions"] and items["limits"]["max_rules"] == 20 and items["can"]["manage"] is False)
    # 6C: the builder's picker (roles + channels) is only sent to people who can manage rules
    pk = (await call(mapi.automations_list(Req(g, "admin"))))[1].get("picker")
    check("6C picker: admin gets roles (id strings, with the reason an unsafe role can't be used) and channels (can_send)", pk is not None
          and {r["id"] for r in pk["roles"]} >= {"12", "10"} and all(isinstance(r["id"], str) for r in pk["roles"])
          and next(r for r in pk["roles"] if r["id"] == "12")["problem"] is None and next(r for r in pk["roles"] if r["id"] == "10")["problem"]
          and "1" not in {r["id"] for r in pk["roles"]}
          and {c["id"]: c["can_send"] for c in pk["channels"]} == {"900": True, "901": False}, str(pk))
    nm = (await call(mapi.automations_list(Req(g, "moderator"))))[1]
    check("6C names: view-only staff get the names of roles used by rules (strings) + the note limit", nm["names"]["roles"].get("12") == "VIP" and nm["limits"]["max_note"] == 300 and nm["limits"]["max_name"] == 60, str(nm["names"]))
    check("6C picker: NOT sent to a moderator (view only)", "picker" not in (await call(mapi.automations_list(Req(g, "moderator"))))[1])
    st, d = await call(mapi.automations_create(Req(g, "admin", {"name": "x", "trigger": {"type": "member_joined"}, "actions": [{"type": "kick"}]})))
    check("invalid rule -> 400 with a readable message, nothing saved", st == 400 and "actions" in d["error"].lower() or "action" in d["error"].lower())
    for label, defn, frag in (("unsafe role", rule(actions=[{"type": "add_role", "role_id": g.r_admin.id}]), "can't be used"),
                              ("staff role", rule(actions=[{"type": "add_role", "role_id": g.r_mod.id}]), "Staff"),
                              ("missing role", rule(actions=[{"type": "add_role", "role_id": 424242}]), "can't be used"),
                              ("missing trigger role", rule(trigger={"type": "role_added", "role_id": 424242}), "trigger"),
                              ("missing condition role", rule(conditions=[{"type": "has_role", "role_id": 424242}]), "condition"),
                              ("missing channel", rule(actions=[{"type": "post_message", "channel_id": 5, "text": "x"}]), "channel"),
                              ("channel bot can't send in", rule(actions=[{"type": "post_message", "channel_id": 901, "text": "x"}]), "can't send"),
                              ("mention in text", rule(actions=[{"type": "send_dm", "text": "hi @everyone"}]), "mention")):
        st, d = await call(mapi.automations_create(Req(g, "admin", defn)))
        check(f"server refuses: {label}", st == 400 and frag.lower() in d["error"].lower(), (st, d))
    check("refused rules were not stored", await db.fetchval("SELECT COUNT(*) FROM automations") == 1)
    aud = await db.fetchall("SELECT * FROM mod_audit WHERE action='automation_change'")
    check("create is audited with ids/names/types only (no message text)", len(aud) == 1 and json.loads(aud[0]["new_state"])["name"] == "c-admin" and "text" not in aud[0]["new_state"])
    st, d = await call(mapi.automations_create(Req(g, "admin", rule(name="secret", actions=[{"type": "send_dm", "text": "TOPSECRETTEXT"}]))))
    aud = await db.fetchall("SELECT * FROM mod_audit WHERE action='automation_change'")
    check("DM text never reaches the audit log", st == 201 and not any("TOPSECRETTEXT" in (a["new_state"] or "") + (a["reason"] or "") for a in aud))

    print("API: edit / enable / disable / delete")
    rid = it["id"]
    st, d = await call(mapi.automations_enable(Req(g, "senior", rid=rid))); check("enable needs admin (senior 403)", st == 403)
    st, d = await call(mapi.automations_enable(Req(g, "admin", rid=rid))); check("enable works and is audited", st == 200 and d["enabled"] is True and await db.fetchval("SELECT COUNT(*) FROM mod_audit WHERE reason='Automation turned on'") == 1)
    st, d = await call(mapi.automations_update(Req(g, "admin", rule(name="Edited"), rid=rid)))
    check("edit turns the rule OFF again", st == 200 and d["enabled"] is False and d["name"] == "Edited" and "enable it again" in d["disabled_reason"])
    g._roles[12] = Role(12, "VIP", 5, managed=True)
    st, d = await call(mapi.automations_enable(Req(g, "admin", rid=rid)))
    check("enable re-checks references: a role that became unsafe blocks it", st == 400 and "can't be used" in d["error"] and not (await db.fetchval("SELECT enabled FROM automations WHERE id=?", (rid,))))
    g._roles[12] = VIP
    await call(mapi.automations_enable(Req(g, "admin", rid=rid)))
    st, d = await call(mapi.automations_disable(Req(g, "admin", rid=rid))); check("disable works", st == 200 and d["enabled"] is False)
    for bad in ("abc", 99999):
        st, _ = await call(mapi.automations_update(Req(g, "admin", rule(), rid=bad))); check(f"update unknown id {bad!r} -> 404", st == 404)
    await store(db, rule(name="Other guild"), gid=2)
    other = await db.fetchval("SELECT id FROM automations WHERE guild_id=2")
    st, _ = await call(mapi.automations_delete(Req(g, "admin", rid=other))); check("another server's rule can't be deleted (404)", st == 404 and await db.fetchval("SELECT COUNT(*) FROM automations WHERE guild_id=2") == 1)
    st, _ = await call(mapi.automations_delete(Req(g, "senior", rid=rid))); check("delete needs admin", st == 403)
    st, d = await call(mapi.automations_delete(Req(g, "admin", rid=rid))); check("delete works, audited", st == 200 and await db.fetchval("SELECT COUNT(*) FROM mod_audit WHERE reason='Automation deleted'") == 1)
    await reset(db)
    for i in range(20): await call(mapi.automations_create(Req(g, "admin", rule(name=f"n{i}"))))
    st, d = await call(mapi.automations_create(Req(g, "admin", rule(name="21st")))); check("21st rule refused", st == 400 and "At most 20" in d["error"])

    print("API: preview (read only) and runs")
    await reset(db); await db.execute("DELETE FROM member_events")
    for i in range(3): await membertrack.record_event(db, 1, 200 + i, "join")
    alice.calls.clear(); before = [await db.fetchval(f"SELECT COUNT(*) FROM {t}") for t in ("member_events", "automations", "automation_runs", "notes")]
    st, d = await call(mapi.automations_preview(Req(g, "moderator", {**rule(), "preview_days": 7})))
    after = [await db.fetchval(f"SELECT COUNT(*) FROM {t}") for t in ("member_events", "automations", "automation_runs", "notes")]
    check("preview: moderator may call it, counts joins, writes nothing, sends nothing", st == 200 and d["would_fire"] == 3 and d["side_effects"] is False and before == after and alice.calls == [] and all(isinstance(e["user_id"], str) for e in d["events"]) and d["reference_problem"] is None, d)
    st, d = await call(mapi.automations_preview(Req(g, "moderator", rule(actions=[{"type": "add_role", "role_id": g.r_admin.id}]))))
    check("preview shows the reference problem instead of failing", st == 200 and d["reference_problem"] and "can't be used" in d["reference_problem"])
    st, d = await call(mapi.automations_preview(Req(g, "trial", rule()))); check("preview: trial tier -> 403", st == 403)
    st, d = await call(mapi.automations_preview(Req(g, "admin", {"name": "x"}))); check("preview: invalid rule -> 400", st == 400)
    for i in range(30): await db.execute("INSERT INTO automation_runs (guild_id,automation_id,user_id,trigger,status,created_at) VALUES (1,7,?,'member_joined','ok',?)", (1100000000000000000 + i, NOW + i))
    st, d = await call(mapi.automations_runs(Req(g, "moderator", query={"rule": "7"})))
    check("runs: paged (25), newest first, user ids as strings", st == 200 and d["total"] == 30 and len(d["items"]) == 25 and d["items"][0]["created_at"] > d["items"][-1]["created_at"] and isinstance(d["items"][0]["user_id"], str))
    st, d = await call(mapi.automations_runs(Req(g, "moderator", query={"rule": "7", "page": "2"}))); check("runs: page 2", len(d["items"]) == 5)
    st, d = await call(mapi.automations_runs(Req(g, "moderator", query={"page": "x"}))); check("runs: bad page -> 400", st == 400)
    st, d = await call(mapi.automations_runs(Req(g, "trial"))); check("runs: trial -> 403", st == 403)
    st, d = await call(mapi.automations_runs(Req(g, "moderator", query={"rule": "8"}))); check("runs: other rule id -> empty", d["total"] == 0)

    print("API: run history (6D)")
    import time as _t
    await db.execute("DELETE FROM automation_runs"); await db.execute("DELETE FROM automations"); au.reset_guard()
    rid_a = await store(db, rule(name="Hist A"), enabled=True); rid_b = await store(db, rule(name="Hist B"), enabled=False)
    await db.execute("UPDATE automations SET consecutive_failures=3, disabled_reason='Turned itself off after 5 failures.' WHERE id=?", (rid_b,))
    tnow = int(_t.time())
    for i, (stt, ago) in enumerate([("ok", 10), ("failed", 20), ("failed", 30), ("rate_limited", 40), ("ok", 2 * 86400)]):
        await db.execute("INSERT INTO automation_runs (guild_id,automation_id,user_id,trigger,status,detail,created_at) VALUES (1,?,200,'member_joined',?,?,?)", (rid_a if i % 2 == 0 else rid_b, stt, "note" + str(i), tnow - ago))
    await db.execute("INSERT INTO automation_runs (guild_id,automation_id,user_id,trigger,status,created_at) VALUES (2,?,200,'member_joined','failed',?)", (rid_a, tnow))
    st, d = await call(mapi.automations_runs(Req(g, "moderator")))
    check("6D: other server's runs never appear; total counts only this guild", st == 200 and d["total"] == 5, d.get("total"))
    check("6D: 24 h counts exclude old runs and other servers", d["counts_24h"] == {"ok": 1, "failed": 2, "rate_limited": 1}, d.get("counts_24h"))
    check("6D: rules health is returned (name, enabled, failures, reason)", {r["name"] for r in d["rules"]} == {"Hist A", "Hist B"} and any(r["consecutive_failures"] == 3 and r["disabled_reason"] and not r["enabled"] for r in d["rules"]))
    check("6D: names map holds the display name of members in the server only", set(d["names"]) == {"200"} and d["names"]["200"] in (getattr(alice, "display_name", None), alice.name), d["names"])
    st, d = await call(mapi.automations_runs(Req(g, "moderator", query={"status": "failed"}))); check("6D: status filter", st == 200 and d["total"] == 2 and all(i["status"] == "failed" for i in d["items"]))
    st, d = await call(mapi.automations_runs(Req(g, "moderator", query={"status": "failed", "rule": str(rid_b)}))); check("6D: status + rule filters combine", d["total"] == 1)
    st, d = await call(mapi.automations_runs(Req(g, "moderator", query={"status": "bogus"}))); check("6D: unknown status -> 400", st == 400)
    st, d = await call(mapi.automations_runs(Req(g, "moderator", query={"page": "0"}))); check("6D: page 0 -> 400", st == 400)
    st, d = await call(mapi.automations_runs(Req(g, "moderator", query={"rule": "-3"}))); check("6D: negative rule -> 400", st == 400)
    st, d = await call(mapi.automations_runs(Req(g, "moderator", query={"rule": "1; DROP TABLE automations"}))); check("6D: injection-looking rule -> 400, table intact", st == 400 and await db.fetchval("SELECT COUNT(*) FROM automations") == 2)
    n0 = [await db.fetchval(f"SELECT COUNT(*) FROM {t}") for t in ("automations", "automation_runs")]
    await call(mapi.automations_runs(Req(g, "moderator"))); check("6D: reading history writes nothing", n0 == [await db.fetchval(f"SELECT COUNT(*) FROM {t}") for t in ("automations", "automation_runs")])
    st, d = await call(mapi.automations_runs(Req(g, "trial"))); check("6D: staff below moderator -> 403", st == 403)

    print("wiring")
    src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bot.py")).read()
    check("cog is in the bot's extension list", '"cogs.automations"' in src)
    check("executors expose no kick / ban / timeout", set(ax.make_executors(bot, g, alice)) == {"add_role", "remove_role", "send_dm", "post_message", "add_note"})
    await db.close()
    print(f"\n{passed} passed, {failed} failed"); sys.exit(1 if failed else 0)
asyncio.run(main())

"""Activity Feed gap closing (Stage 4A): message text from the opt-in message log + audit-log actors.
Discord is FAKED, SQLite is real. Run:  python tests/test_actfeed_gaps.py"""
import asyncio, json, os, sys, tempfile, time, types
from datetime import datetime, timedelta, timezone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from modfakes import *  # noqa
from stubs import STUB_DISCORD
import discord
from database import Database
from utils import activityfeed as feed, activityactor as aa, modaudit, modperms, msglog
from web import server as srv
from web.modapi import ModApi
if STUB_DISCORD:
    class _Loop:
        def __init__(self, f): self.f = f
        def start(self, *a): pass
        def cancel(self): pass
        def before_loop(self, f): return f
    sys.modules["discord.ext"].tasks = types.SimpleNamespace(loop=lambda **k: (lambda f: _Loop(f)))
    sys.modules["discord.ext.commands"].Cog = type("Cog", (), {"listener": staticmethod(lambda *a, **k: (lambda f: f)),
                                                               "__init_subclass__": classmethod(lambda cls, **k: None)})
    sys.modules["discord.ext.commands"].Bot = object
    sys.modules["discord.ext"].commands = sys.modules["discord.ext.commands"]
from cogs.activityfeed import ActivityFeed

modaudit._action = lambda name: name            # the stub makes every AuditLogAction identical: keep the names apart
modaudit.AUDIT_DELAYS = (0,)                    # no waiting in tests

passed = failed = 0
def check(name, cond, extra=""):
    global passed, failed
    if cond: passed += 1; print("  ok  ", name)
    else: failed += 1; print("  FAIL", name, extra)
class Dash(srv.Dashboard):
    def __init__(self, bot): self.bot = bot; self.sessions = {}
    async def _body(self, request): return request.body
class Req(dict):
    def __init__(self, guild, uid, query=None, tier="readonly"):
        super().__init__(guild=guild, session={"user_id": uid, "name": f"u{uid}"}, tier=tier)
        self.query, self.match_info, self.body = query or {}, {}, {}
async def call(coro):
    try: r = await coro
    except srv.ApiError as e: return e.status, {"error": e.message}
    return getattr(r, "status", 200), getattr(r, "data", None)
NS = types.SimpleNamespace
def utc(ago=0): return datetime.now(timezone.utc) - timedelta(seconds=ago)
def ent(user, target, ago=1, before=None, after=None):
    return NS(user=NS(id=user) if user is not None else None, target=NS(id=target), created_at=utc(ago),
              before=before or NS(), after=after or NS())

class AGuild(Guild):
    """Guild with a controllable audit log: audit[action] = [entries]."""
    def __init__(self):
        super().__init__(); self.audit, self.audit_error, self.calls = {}, None, 0
        self.me.guild_permissions.view_audit_log = True
    async def audit_logs(self, limit=10, action=None):
        self.calls += 1
        if self.audit_error: raise self.audit_error
        for e in list(self.audit.get(action, []))[:limit]: yield e

async def settle(cog):
    while cog._tasks: await asyncio.gather(*list(cog._tasks), return_exceptions=True)

async def main():
    db = Database(os.path.join(tempfile.mkdtemp(), "t.db")); await db.connect()
    g = AGuild(); bot = Bot(db, g); mapi = ModApi(Dash(bot), srv.ApiError)
    g.add(100, "boss", [g.r_admin]); g.add(200, "alice"); g.add(201, "bob")
    now = int(time.time())
    R = lambda uid=100, tier="readonly", **q: Req(g, uid, q, tier=tier)

    # ------------------------------------------------------------------ message text
    print("message text from messages_log")
    ev = lambda uid, kind, mid, at, ch=31: db.execute(
        "INSERT INTO member_events (guild_id,user_id,kind,channel_id,data,created_at) VALUES (1,?,?,?,?,?)",
        (uid, kind, ch, json.dumps({"message_id": mid}), at))
    await ev(200, "message_delete", 5001, now - 50)           # logged + deleted
    await ev(200, "message_edit", 5002, now - 40)             # logged + edited (original kept)
    await ev(201, "message_delete", 5003, now - 30)           # NOT in the log
    await ev(201, "message_delete", 5004, now - 20)           # only exists in ANOTHER guild's log
    await ev(201, "message_edit", 5005, now - 10)             # long text
    await db.execute("INSERT INTO member_events (guild_id,user_id,kind,channel_id,data,created_at) VALUES (1,200,'message_delete',31,'{\"message_id\":\"x\"}',?)", (now - 5,))   # bad id
    await db.execute("INSERT INTO member_events (guild_id,user_id,kind,channel_id,data,created_at) VALUES (1,200,'message_delete',31,NULL,?)", (now - 4,))                       # no data
    await db.execute("INSERT INTO member_events (guild_id,user_id,kind,data,created_at) VALUES (1,200,'join',NULL,?)", (now - 3,))
    await msglog.set_settings(db, 1, enabled=True, retention_days=14, by=100)
    await msglog.record_message(db, 1, 31, 5001, 200, "alice", "hello <b>world</b>", json.dumps([{"name": "a.png", "size": 3}]), now - 60)
    await msglog.mark_deleted(db, 1, [5001], now - 50)
    await msglog.record_message(db, 1, 31, 5002, 200, "alice", "first version", None, now - 60)
    await msglog.record_edit(db, 1, 5002, "second version", now - 40)
    await msglog.record_message(db, 2, 31, 5004, 201, "bob", "SECRET of another server", None, now - 60)
    await msglog.record_message(db, 1, 31, 5005, 201, "bob", "x" * 3000, None, now - 60)
    await msglog.record_edit(db, 1, 5005, "y" * 3000, now - 10)

    ALL = list(feed.CATEGORIES)
    its = (await feed.query(db, 1, categories=["messages"], limit=100))["items"]
    check("plain feed query still carries no text", "hello" not in json.dumps(its) and all("message" not in i for i in its))
    await feed.attach_messages(db, 1, its)
    by = {i["data"]["message_id"]: i for i in its if isinstance((i["data"] or {}).get("message_id"), int)}
    m = by[5001]["message"]
    check("deleted message: text + deleted_at + attachment names", m["state"] == "logged" and m["content"] == "hello <b>world</b>" and m["deleted_at"] == now - 50 and m["attachments"] == ["a.png"] and m["original"] is None)
    m = by[5002]["message"]
    check("edited message: first version and current text", m["state"] == "logged" and m["original"] == "first version" and m["content"] == "second version" and m["edited_at"] == now - 40)
    check("recorded nowhere -> not_logged (log is on)", by[5003]["message"] == {"state": "not_logged"})
    check("another server's text never shown", by[5004]["message"] == {"state": "not_logged"} and "SECRET" not in json.dumps(its))
    m = by[5005]["message"]
    check("long text is clipped and flagged", m["truncated"] and len(m["content"]) == feed.MSG_TEXT_MAX and len(m["original"]) == feed.MSG_TEXT_MAX)
    bad = [i for i in its if not isinstance((i["data"] or {}).get("message_id"), int)]
    check("bad / missing message_id rows exist and get no `message` key", len(bad) == 2 and all("message" not in i for i in bad))
    allits = (await feed.query(db, 1, categories=ALL, limit=100))["items"]; await feed.attach_messages(db, 1, allits)
    check("join row untouched by attach", all("message" not in i for i in allits if i["kind"] == "join"))
    await msglog.set_settings(db, 1, enabled=False, retention_days=14, by=100); msglog._ENABLED.clear()
    its2 = (await feed.query(db, 1, categories=["messages"], limit=100))["items"]; await feed.attach_messages(db, 1, its2)
    b2 = {i["data"]["message_id"]: i for i in its2 if isinstance((i["data"] or {}).get("message_id"), int)}
    check("log turned off: rows still kept show their text, missing ones say log_off", b2[5001]["message"]["state"] == "logged" and b2[5003]["message"] == {"state": "log_off"})
    await msglog.set_settings(db, 1, enabled=True, retention_days=14, by=100); msglog._ENABLED.clear()
    check("attach on an empty list is a no-op", await feed.attach_messages(db, 1, []) is None)

    print("API gate (messages.view)")
    check("messages.view is stricter than activity.view", modperms.RANK[modperms.CAPS["messages.view"][0]] > modperms.RANK[modperms.CAPS["activity.view"][0]])
    st, d = await call(mapi.activity_list(R(tier="readonly", categories="messages")))
    check("activity.view only: 200, can_message_text false, NO text anywhere", st == 200 and d["can_message_text"] is False and all("message" not in i for i in d["items"]) and "hello" not in json.dumps(d) and "version" not in json.dumps(d), d if st != 200 else "")
    st, d = await call(mapi.activity_list(R(tier="trial", categories="messages")))
    check("messages.view tier: text included", st == 200 and d["can_message_text"] is True and any((i.get("message") or {}).get("content") == "second version" for i in d["items"]))
    st, d = await call(mapi.activity_list(R(tier="admin", categories="messages")))
    check("admin also", st == 200 and d["can_message_text"] is True)
    st, d = await call(mapi.activity_list(R(tier="trial", categories="members,voice")))
    check("other categories carry no message key", st == 200 and all("message" not in i for i in d["items"]))
    top = (await call(mapi.activity_list(R(tier="trial", categories="messages", limit="1"))))[1]["items"][0]
    await ev(200, "message_delete", 5001, now + 5)
    st, d = await call(mapi.activity_list(R(tier="trial", categories="messages", after=top["cursor"])))
    check("live polling (after=) is enriched too", st == 200 and d["items"] and (d["items"][0].get("message") or {}).get("state") == "logged")
    st, d = await call(mapi.activity_list(R(tier="readonly", categories="messages", after=top["cursor"])))
    check("live polling without the cap stays text-free", st == 200 and d["items"] and "message" not in d["items"][0] and "hello" not in json.dumps(d))
    st, d = await call(mapi.activity_list(Req(g, 200, {"categories": "messages"}, tier=None)))
    check("no staff tier -> refused", st in (401, 403, 404), st)

    # ------------------------------------------------------------------ audit actors
    print("audit-log actors: channels and roles")
    cog = ActivityFeed.__new__(ActivityFeed); cog.bot = bot
    ch = NS(id=40, name="news", guild=g, type="text", category=None)
    g.audit = {"channel_create": [ent(100, 40, ago=2)]}
    await cog.on_guild_channel_create(ch); await settle(cog)
    row = await db.fetchone("SELECT * FROM activity_events WHERE kind='channel_create' AND subject_id=40")
    check("channel created: actor filled from the audit log", row and row["actor_id"] == 100, row)
    g.audit = {"channel_delete": [ent(200, 41, ago=1), ent(100, 40, ago=1)]}
    await cog.on_guild_channel_delete(NS(id=40, name="news", guild=g, type="text", category=None)); await settle(cog)
    check("channel deleted: the entry for THIS channel is used (not the other target)", (await db.fetchone("SELECT actor_id FROM activity_events WHERE kind='channel_delete'"))["actor_id"] == 100)
    b = NS(id=40, name="news", guild=g, topic=None, nsfw=False, slowmode_delay=0, bitrate=0, user_limit=0, category=None)
    a = NS(id=40, name="news2", guild=g, topic=None, nsfw=False, slowmode_delay=0, bitrate=0, user_limit=0, category=None)
    g.audit = {"channel_update": [ent(201, 40, ago=3)]}
    await cog.on_guild_channel_update(b, a); await settle(cog)
    check("channel changed: actor filled", (await db.fetchone("SELECT actor_id FROM activity_events WHERE kind='channel_update'"))["actor_id"] == 201)
    rb = NS(id=12, name="VIP", guild=g, colour=1, permissions=1, hoist=False, mentionable=False)
    ra = NS(id=12, name="VIP", guild=g, colour=2, permissions=1, hoist=False, mentionable=False)
    g.audit = {"role_update": [ent(100, 12, ago=2)]}
    await cog.on_guild_role_update(rb, ra); await settle(cog)
    check("role changed: actor filled", (await db.fetchone("SELECT actor_id FROM activity_events WHERE kind='role_update'"))["actor_id"] == 100)
    g.audit = {"role_create": [ent(100, 99, ago=1)], "role_delete": [ent(100, 77, ago=1)]}
    await cog.on_guild_role_create(NS(id=77, name="r", guild=g)); await settle(cog)
    check("no entry for this target -> actor stays unknown (never guessed)", (await db.fetchone("SELECT actor_id FROM activity_events WHERE kind='role_create'"))["actor_id"] is None)
    await cog.on_guild_role_delete(NS(id=77, name="r", guild=g)); await settle(cog)
    check("role deleted: matching entry used", (await db.fetchone("SELECT actor_id FROM activity_events WHERE kind='role_delete'"))["actor_id"] == 100)
    g.audit = {"role_create": [ent(100, 78, ago=300)]}
    await cog.on_guild_role_create(NS(id=78, name="old", guild=g)); await settle(cog)
    check("entry older than the window -> unknown", (await db.fetchone("SELECT actor_id FROM activity_events WHERE subject_id=78"))["actor_id"] is None)
    g.audit = {"role_create": [ent(100, 79, ago=-60)]}
    await cog.on_guild_role_create(NS(id=79, name="future", guild=g)); await settle(cog)
    check("entry from the future -> unknown", (await db.fetchone("SELECT actor_id FROM activity_events WHERE subject_id=79"))["actor_id"] is None)
    g.audit = {"role_create": [ent(None, 80, ago=1)]}
    await cog.on_guild_role_create(NS(id=80, name="deleted-user", guild=g)); await settle(cog)
    check("entry without a user -> unknown", (await db.fetchone("SELECT actor_id FROM activity_events WHERE subject_id=80"))["actor_id"] is None)
    g.audit = {"channel_create": [ent(100, 81, ago=1)]}                       # a role event must not use a channel entry
    await cog.on_guild_role_create(NS(id=81, name="x", guild=g)); await settle(cog)
    check("an entry of another action type is ignored", (await db.fetchone("SELECT actor_id FROM activity_events WHERE subject_id=81"))["actor_id"] is None)

    print("audit-log actors: failure modes")
    g.me.guild_permissions.view_audit_log = False; g.audit = {"role_create": [ent(100, 82, ago=1)]}; c0 = g.calls
    await cog.on_guild_role_create(NS(id=82, name="np", guild=g)); await settle(cog)
    check("bot cannot read the audit log: row stays, nothing queried", (await db.fetchone("SELECT actor_id FROM activity_events WHERE subject_id=82"))["actor_id"] is None and g.calls == c0)
    g.me.guild_permissions.view_audit_log = True; g.audit_error = discord.HTTPException("boom")
    await cog.on_guild_role_create(NS(id=83, name="err", guild=g)); await settle(cog)
    check("Discord error: row kept, no exception", (await db.fetchone("SELECT actor_id FROM activity_events WHERE subject_id=83")) is not None)
    g.audit_error = discord.Forbidden("no")
    await cog.on_guild_role_create(NS(id=84, name="forb", guild=g)); await settle(cog)
    check("Forbidden: row kept, actor unknown", (await db.fetchone("SELECT actor_id FROM activity_events WHERE subject_id=84"))["actor_id"] is None)
    g.audit_error = RuntimeError("weird")
    await cog.on_guild_role_create(NS(id=85, name="weird", guild=g)); await settle(cog)
    check("unexpected error inside the lookup is logged, never raised", (await db.fetchone("SELECT id FROM activity_events WHERE subject_id=85")) is not None)
    g.audit_error = None
    rid = await feed.record(db, 1, "role_create", subject_id=86, subject_name="pre", actor_id=555)
    check("record() returns the row id", isinstance(rid, int) and rid > 0)
    check("an existing actor is never overwritten", not await aa.set_activity_actor(db, rid, 100) and (await db.fetchone("SELECT actor_id FROM activity_events WHERE id=?", (rid,)))["actor_id"] == 555)
    orig = feed.record
    async def boom(*a, **k): raise RuntimeError("db down")
    feed.record = boom
    try:
        await cog.on_guild_role_create(NS(id=87, name="x", guild=g)); ok = not cog._tasks
    finally: feed.record = orig
    check("a failing write schedules no lookup and never raises", ok)
    cog.MAX_PENDING = 2
    g.audit = {}
    gate = asyncio.Event()
    async def slow(): await gate.wait()
    for _ in range(5): cog._later(slow())
    check("pending lookups are capped (extra ones are dropped, not queued)", len(cog._tasks) == 2)
    gate.set(); await settle(cog); cog.MAX_PENDING = 40

    print("audit-log actors: member roles and nicknames")
    # the rows are written by cogs/membertrack.py; here we insert them the same way
    mt = lambda uid, kind, data: db.execute("INSERT INTO member_events (guild_id,user_id,kind,data,created_at) VALUES (1,?,?,?,?)", (uid, kind, json.dumps(data), int(time.time())))
    await mt(200, "role_add", {"role_id": 12, "role": "VIP"}); await mt(200, "role_add", {"role_id": 13, "role": "Low"})
    mem_b = NS(guild=g, id=200, nick=None, roles=[EVERY]); mem_a = NS(guild=g, id=200, nick=None, roles=[EVERY, g.r_vip, g.r_low])
    g.audit = {"member_role_update": [ent(100, 200, ago=1, after=NS(roles=[g.r_vip])), ent(201, 200, ago=1, after=NS(roles=[g.r_low]))]}
    await cog.on_member_update(mem_b, mem_a); await settle(cog)
    rows = {r["data"]: r["actor_id"] for r in await db.fetchall("SELECT data, actor_id FROM member_events WHERE kind='role_add'")}
    check("two roles added by different people: each row gets ITS actor", {json.loads(k)["role_id"]: v for k, v in rows.items() if json.loads(k).get("role_id") in (12, 13)} == {12: 100, 13: 201}, rows)
    await mt(200, "role_remove", {"role_id": 12, "role": "VIP"})
    g.audit = {"member_role_update": [ent(100, 200, ago=1, before=NS(roles=[g.r_vip]))]}
    await cog.on_member_update(NS(guild=g, id=200, nick=None, roles=[EVERY, g.r_vip]), NS(guild=g, id=200, nick=None, roles=[EVERY])); await settle(cog)
    check("role removed: matched through the entry's `before` roles", (await db.fetchone("SELECT actor_id FROM member_events WHERE kind='role_remove'"))["actor_id"] == 100)
    await mt(201, "role_add", {"role_id": 12, "role": "VIP"})
    g.audit = {"member_role_update": [ent(100, 200, ago=1, after=NS(roles=[g.r_vip]))]}       # entry is about ANOTHER member
    await cog.on_member_update(NS(guild=g, id=201, nick=None, roles=[EVERY]), NS(guild=g, id=201, nick=None, roles=[EVERY, g.r_vip])); await settle(cog)
    check("entry for another member is not used", (await db.fetchone("SELECT actor_id FROM member_events WHERE user_id=201 AND kind='role_add'"))["actor_id"] is None)
    await mt(200, "nickname", {"old": None, "new": "Ally"})
    g.audit = {"member_update": [ent(100, 200, ago=1, after=NS(nick="Ally"))]}
    await cog.on_member_update(NS(guild=g, id=200, nick=None, roles=[EVERY]), NS(guild=g, id=200, nick="Ally", roles=[EVERY])); await settle(cog)
    check("nickname change: actor filled", (await db.fetchone("SELECT actor_id FROM member_events WHERE kind='nickname'"))["actor_id"] == 100)
    await mt(201, "nickname", {"old": None, "new": "Bobby"})
    g.audit = {"member_update": [ent(100, 201, ago=1, after=NS(nick="Other"))]}
    await cog.on_member_update(NS(guild=g, id=201, nick=None, roles=[EVERY]), NS(guild=g, id=201, nick="Bobby", roles=[EVERY])); await settle(cog)
    check("entry with a different nickname is not used", (await db.fetchone("SELECT actor_id FROM member_events WHERE user_id=201 AND kind='nickname'"))["actor_id"] is None)
    g.audit = {"member_update": [ent(100, 201, ago=1, after=NS())]}
    await mt(201, "nickname", {"old": "Bobby", "new": None})
    await cog.on_member_update(NS(guild=g, id=201, nick="Bobby", roles=[EVERY]), NS(guild=g, id=201, nick=None, roles=[EVERY])); await settle(cog)
    check("entry without a nick field is not used for a cleared nickname", (await db.fetchone("SELECT actor_id FROM member_events WHERE user_id=201 AND kind='nickname' AND data LIKE '%Bobby%' ORDER BY id DESC LIMIT 1"))["actor_id"] is None)
    await cog.on_member_update(NS(guild=g, id=1, nick="a", roles=[EVERY]), NS(guild=g, id=1, nick="a", roles=[EVERY]))
    check("no change -> nothing scheduled", not cog._tasks)
    old = int(time.time()) - 3600
    await db.execute("INSERT INTO member_events (guild_id,user_id,kind,data,created_at) VALUES (1,202,'role_add',?,?)", (json.dumps({"role_id": 12}), old))
    ok = await aa.set_member_event_actor(db, 1, 202, "role_add", int(time.time()) - 5, 100, role_id=12)
    check("an old row (before the event window) is never attributed", not ok)

    print("feed shows the actors")
    st, d = await call(mapi.activity_list(R(tier="readonly", categories="server,members")))
    acts = {(i["kind"], i["name"]): i["actor_id"] for i in d["items"] if i["category"] == "server"}
    check("API: server rows carry actor_id as a string", acts.get(("channel_create", "news")) == "100" and acts.get(("role_create", "r")) is None, acts)
    check("API: actor names resolved", d["users"].get("100") == "boss" and d["users"].get("201") == "bob")
    st, d = await call(mapi.activity_list(R(tier="readonly", user="100", categories="server")))
    check("filtering by the actor now finds what they did", st == 200 and {i["kind"] for i in d["items"]} >= {"channel_create", "role_update"})

    print(f"\n{passed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
asyncio.run(main())

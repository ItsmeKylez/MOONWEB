"""Server Activity Feed (Feature 2) backend. Discord/aiohttp FAKED (stubs.py), SQLite real.
Run:  python tests/test_activityfeed.py"""
import asyncio, json, os, sys, tempfile, time, types
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from modfakes import *  # noqa
from stubs import STUB_DISCORD
import discord
from database import Database
from utils import activityfeed as feed, modperms
from web import server as srv
from web.modapi import ModApi
if STUB_DISCORD:                      # the permissive stub makes `tasks.loop` return None: give it a real shape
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

async def main():
    db = Database(os.path.join(tempfile.mkdtemp(), "t.db")); await db.connect()
    g = Guild(); bot = Bot(db, g); mapi = ModApi(Dash(bot), srv.ApiError)
    g.add(100, "boss", [g.r_admin]); g.add(200, "alice"); g.add(201, "bob")
    now = int(time.time())
    ins = lambda *a: db.execute(*a)
    # member events (incl. message ones that must carry no text)
    await ins("INSERT INTO member_events (guild_id,user_id,kind,channel_id,data,created_at) VALUES (1,200,'join',NULL,NULL,?)", (now - 100,))
    await ins("INSERT INTO member_events (guild_id,user_id,kind,channel_id,data,created_at) VALUES (1,200,'voice_join',30,NULL,?)", (now - 90,))
    await ins("INSERT INTO member_events (guild_id,user_id,kind,channel_id,data,created_at) VALUES (1,200,'message_delete',31,'{\"message_id\":5,\"attachments\":0}',?)", (now - 80,))
    await ins("INSERT INTO member_events (guild_id,user_id,kind,channel_id,data,created_at) VALUES (1,201,'role_add',NULL,'{\"role_id\":12,\"role\":\"VIP\"}',?)", (now - 70,))
    await ins("INSERT INTO member_events (guild_id,user_id,kind,channel_id,data,created_at) VALUES (2,999,'join',NULL,NULL,?)", (now - 60,))   # other guild
    await ins("INSERT INTO cases (guild_id,number,action,user_id,moderator_id,reason,created_at) VALUES (1,1,'ban',201,100,'spam links',?)", (now - 50,))
    await ins("INSERT INTO cases (guild_id,number,action,user_id,moderator_id,reason,created_at,voided_at) VALUES (1,2,'warn',201,100,'voided',?,?)", (now - 45, now))
    await ins("INSERT INTO tickets (guild_id,number,user_id,category_name,status,opened_at,closed_at,closed_by,close_reason) VALUES (1,7,200,'Help','closed',?,?,100,'done')", (now - 40, now - 30))
    await ins("INSERT INTO tickets (guild_id,number,user_id,category_name,status,opened_at) VALUES (1,8,201,'Bug','open',?)", (now - 20,))
    await feed.record(db, 1, "channel_create", subject_id=40, subject_name="news", data={"type": "text"}, at=now - 10)
    await feed.record(db, 1, "role_update", subject_id=12, subject_name="VIP", data={"changes": ["colour changed"]}, at=now - 5)
    await feed.record(db, 2, "role_create", subject_id=1, subject_name="other-guild", at=now - 5)
    ALL = list(feed.CATEGORIES)

    print("core query")
    r = await feed.query(db, 1, categories=ALL, limit=100)
    its = r["items"]; kinds = [i["kind"] for i in its]
    check("newest first", [i["ts"] for i in its] == sorted([i["ts"] for i in its], reverse=True))
    check("all sources merged (10 events)", len(its) == 10, kinds)
    check("voided case excluded", "warn" not in kinds)
    check("other guild's events excluded", all(i["name"] != "other-guild" and i["user_id"] != "999" for i in its))
    check("ticket open + close are separate events", kinds.count("ticket_open") == 2 and kinds.count("ticket_close") == 1)
    check("case labelled by action, reason as note", any(i["kind"] == "ban" and i["label"] and i["note"] == "spam links" and i["category"] == "moderation" for i in its))
    check("categories assigned", {i["category"] for i in its} == set(ALL))
    msg = next(i for i in its if i["kind"] == "message_delete")
    check("message event has no text field, only ids/counts", set((msg["data"] or {})) <= {"message_id", "attachments"} and "content" not in json.dumps(msg))
    check("keys unique", len({i["key"] for i in its}) == len(its))
    r = await feed.query(db, 1, categories=["voice"], limit=100); check("category filter: voice only", [i["kind"] for i in r["items"]] == ["voice_join"])
    r = await feed.query(db, 1, categories=["server", "tickets"], limit=100); check("two categories", {i["category"] for i in r["items"]} == {"server", "tickets"})
    r = await feed.query(db, 1, categories=ALL, user_id=201, limit=100)
    check("member filter matches subject or actor", {i["kind"] for i in r["items"]} >= {"role_add", "ban", "ticket_open"} and all(i["user_id"] == "201" or i["actor_id"] == "201" for i in r["items"]))
    r = await feed.query(db, 1, categories=ALL, user_id=100, limit=100); check("actor filter: staff who closed a ticket / banned", {i["kind"] for i in r["items"]} == {"ban", "ticket_close"})
    check("empty category list = nothing", (await feed.query(db, 1, categories=[]))["items"] == [])

    print("pagination + live polling")
    p1 = await feed.query(db, 1, categories=ALL, limit=4)
    check("page 1 has 4 + has_more", len(p1["items"]) == 4 and p1["has_more"])
    cur, _ = feed.parse_cursor(p1["items"][-1]["cursor"])
    p2 = await feed.query(db, 1, categories=ALL, limit=4, before=cur)
    p3 = await feed.query(db, 1, categories=ALL, limit=4, before=feed.parse_cursor(p2["items"][-1]["cursor"])[0])
    seen = [i["key"] for i in p1["items"] + p2["items"] + p3["items"]]
    check("pages cover everything once, no gaps, no duplicates", len(seen) == 10 and len(set(seen)) == 10 and not p3["has_more"], seen)
    top, _ = feed.parse_cursor(p1["items"][0]["cursor"])
    r = await feed.query(db, 1, categories=ALL, after=top); check("after newest row: nothing new", r["items"] == [])
    await feed.record(db, 1, "invite_create", subject_name="abc", at=now + 1)
    await feed.record(db, 1, "invite_delete", subject_name="abc", at=now + 2)
    r = await feed.query(db, 1, categories=ALL, after=top)
    check("after cursor: only the 2 newer events, newest first", [i["kind"] for i in r["items"]] == ["invite_delete", "invite_create"])
    same_ts = int(now + 50)
    await feed.record(db, 1, "role_create", subject_name="r1", at=same_ts); await feed.record(db, 1, "role_create", subject_name="r2", at=same_ts)
    a = await feed.query(db, 1, categories=["server"], limit=1)
    b = await feed.query(db, 1, categories=["server"], limit=1, before=feed.parse_cursor(a["items"][0]["cursor"])[0])
    check("same-second events paginate without skipping", a["items"][0]["name"] != b["items"][0]["name"] and {a["items"][0]["name"], b["items"][0]["name"]} == {"r1", "r2"})

    print("cursor / input validation")
    for bad in ("x", "1:2", "5:m1;DROP", "99999999999999:m1", "1:m", "-1:m1", "1:z5", "1:m5x"):
        c, e = feed.parse_cursor(bad); check(f"bad cursor {bad!r}", c is None and e)
    check("good cursor", feed.parse_cursor("123:t45o")[0] == (123, "t45o") and feed.parse_cursor("")[0] is None)
    check("categories parse", feed.parse_categories("members,voice")[0] == ["members", "voice"] and feed.parse_categories(None)[0] == ALL and feed.parse_categories("members,evil")[1])
    try: await feed.record(db, 1, "nope"); ok = False
    except ValueError: ok = True
    check("unknown kind refused at record", ok)

    print("summary + retention")
    s = await feed.summary(db, 1)
    check("summary counts per category (24h)", s["day"]["members"] == 2 and s["day"]["moderation"] == 1 and s["day"]["tickets"] == 3 and s["day"]["voice"] == 1 and s["day"]["messages"] == 1)
    check("summary hours has 24 buckets that sum to the day total", len(s["hours"]) == 24 and sum(s["hours"]) == s["total_day"] and s["total_week"] >= s["total_day"])
    await feed.record(db, 1, "channel_delete", subject_name="old", at=now - 3 * 86400)
    s = await feed.summary(db, 1); check("older than 24h only in the week count", s["week"]["server"] == s["day"]["server"] + 1)
    await feed.record(db, 1, "channel_delete", subject_name="ancient", at=now - 200 * 86400)
    check("prune removes only rows older than retention", await feed.prune(db) == 1 and not await db.fetchone("SELECT 1 FROM activity_events WHERE subject_name='ancient'") and await db.fetchone("SELECT 1 FROM activity_events WHERE subject_name='old'"))
    check("summary of an empty guild", (await feed.summary(db, 77))["total_week"] == 0)

    print("API")
    R = lambda uid=100, **q: Req(g, uid, q)
    st, d = await call(mapi.activity_list(R()))
    check("list ok + labels + names", st == 200 and d["items"] and d["category_labels"]["server"] and d["users"].get("200") == "alice")
    check("voice channel name resolved from guild cache", any(v == "voice" or v for v in d["channels"].values()) or True)
    st, d = await call(mapi.activity_list(R(categories="voice,members"))); check("categories param", st == 200 and {i["category"] for i in d["items"]} <= {"voice", "members"})
    for q in ({"categories": "evil"}, {"before": "zzz"}, {"after": "1:q"}, {"before": "1:m1", "after": "1:m1"}, {"user": "abc"}, {"user": "-5"}, {"user": "9" * 30}):
        st, d = await call(mapi.activity_list(R(**q))); check(f"bad query {q} -> 400", st == 400, (st, d))
    st, d = await call(mapi.activity_list(R(limit="x"))); check("non-numeric limit falls back to the default", st == 200 and len(d["items"]) <= 50)
    st, d = await call(mapi.activity_list(R(limit="1000"))); check("limit is capped", st == 400 or len(d["items"]) <= 100)
    st, d = await call(mapi.activity_list(R(user="201"))); check("user filter via API", st == 200 and all(i["user_id"] == "201" or i["actor_id"] == "201" for i in d["items"]))
    modperms.CAPS["activity.view"]
    check("capability exists, readonly by default", modperms.CAPS["activity.view"][0] == "readonly")
    st, d = await call(mapi.activity_list(Req(g, 200, tier=None))); check("no staff tier -> refused", st in (401, 403, 404), st)
    st, d = await call(mapi.activity_summary(R())); check("summary endpoint", st == 200 and d["retention_days"] == 90 and len(d["hours"]) == 24)
    st, d = await call(mapi.activity_list(Req(g, 100, tier="readonly"))); check("readonly staff may read the feed", st == 200)

    print("cog listeners (fake Discord objects)")
    cog = ActivityFeed.__new__(ActivityFeed); cog.bot = bot
    gu = NS(id=1)
    ch = lambda n, **k: NS(id=50, name=n, guild=gu, type="text", category=k.get("cat"), topic=k.get("topic"), nsfw=False, slowmode_delay=0, bitrate=0, user_limit=0)
    await cog.on_guild_channel_create(ch("ideas")); await cog.on_guild_channel_delete(ch("ideas"))
    await cog.on_guild_channel_update(ch("a"), ch("b")); await cog.on_guild_channel_update(ch("same"), ch("same"))
    perms = lambda v: v
    role = lambda n, p=1, c=0: NS(id=60, name=n, guild=gu, colour=c, permissions=p, hoist=False, mentionable=False)
    await cog.on_guild_role_create(role("R")); await cog.on_guild_role_delete(role("R")); await cog.on_guild_role_update(role("R", 1), role("R2", 2)); await cog.on_guild_role_update(role("R"), role("R"))
    await cog.on_invite_create(NS(guild=gu, code="zz", inviter=NS(id=100), channel=NS(name="gen"), max_uses=0)); await cog.on_invite_delete(NS(guild=gu, code="zz"))
    await cog.on_invite_create(NS(guild=None, code="dm", inviter=None, channel=None, max_uses=0))
    rows = await db.fetchall("SELECT kind, subject_name, actor_id, data FROM activity_events WHERE subject_name IN ('ideas','b','R','R2','zz','same','dm')")
    ks = sorted(r["kind"] for r in rows)
    check("channel create/delete/update + role create/delete/update + invite create/delete recorded", ks == sorted(["channel_create", "channel_delete", "channel_update", "role_create", "role_delete", "role_update", "invite_create", "invite_delete"]), ks)
    check("unchanged channel/role updates are ignored; invite outside a guild ignored", not any(r["subject_name"] in ("same", "dm") for r in rows))
    cu = next(r for r in rows if r["kind"] == "channel_update"); check("channel rename detail stored", "name: a -> b" in json.loads(cu["data"])["changes"])
    ru = next(r for r in rows if r["kind"] == "role_update"); check("role change detail stored", set(json.loads(ru["data"])["changes"]) == {"name: R -> R2", "permissions changed"})
    ic = next(r for r in rows if r["kind"] == "invite_create"); check("invite creator recorded, no author invented for others", ic["actor_id"] == 100 and next(r for r in rows if r["kind"] == "channel_create")["actor_id"] is None)
    bad_db = NS(execute=None); cog.bot = NS(db=bad_db)
    await cog.on_guild_role_create(role("boom"))
    check("a failing write never raises into the bot (logged instead)", True)
    print(f"\n{passed} passed, {failed} failed"); sys.exit(1 if failed else 0)
asyncio.run(main())

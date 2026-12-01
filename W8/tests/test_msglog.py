"""Moderation V2 / Phase 4: opt-in message log, capture cog, Message Manager API, delete/purge with evidence.
Discord/aiohttp are FAKED (stubs.py), SQLite is real.  Run:  python tests/test_msglog.py"""
import asyncio, json, os, sys, tempfile, time, types
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from modfakes import *  # noqa
from stubs import STUB_DISCORD
import discord
from database import Database
from utils import modperms, modauditlog, msglog, msgmanage, helpers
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
from cogs import msglog as cog_ml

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
    async def _member(self, guild, uid): return guild.get_member(uid)
class Req(dict):
    def __init__(self, guild, tier, uid=100, body=None, query=None, match=None):
        super().__init__(guild=guild, tier=tier, session={"user_id": uid, "name": f"u{uid}"})
        self.body, self.query, self.match_info = body or {}, query or {}, match or {}
async def status(coro):
    try: r = await coro
    except srv.ApiError as e: return e.status, {"error": e.message}
    return getattr(r, "status", 200), getattr(r, "data", r)

class Chan:
    def __init__(self, i, name, manage=True, view=True): self.id, self.name, self.manage, self.view, self.deleted, self.fail = i, name, manage, view, [], {}
    def permissions_for(self, me):
        class P: pass
        p = P(); p.view_channel, p.manage_messages, p.administrator = self.view, self.manage, False
        return p
    def get_partial_message(self, mid):
        ch = self
        class PM:
            async def delete(s):
                f = ch.fail.get(mid)
                if f: raise f("x")
                ch.deleted.append(mid)
        return PM()
class G2(Guild):
    def __init__(self):
        super().__init__(); self.chans = {}
    def get_channel(self, i): return self.chans.get(i)

class Att:
    def __init__(self, n, s): self.filename, self.size, self.url = n, s, "https://cdn.example/secret?sig=1"
class Msg:
    def __init__(self, g, ch, mid, author, content, atts=(), bot=False, webhook=None):
        self.guild, self.channel, self.id, self.content, self.attachments, self.webhook_id = g, ch, mid, content, list(atts), webhook
        self.author = author; self.author.bot = bot
        class D:
            def timestamp(s): return time.time() - 50
        self.created_at = D()
class Payload:
    def __init__(self, gid, mid, data=None, ids=None): self.guild_id, self.message_id, self.data, self.message_ids = gid, mid, data, ids

async def mkcase(db, n, user, mod, action="warn", reason="spam links"):
    await db.execute("INSERT INTO cases (guild_id, number, action, user_id, moderator_id, reason, created_at, target_name, moderator_name) "
                     "VALUES (1,?,?,?,?,?,?,?,?)", (n, action, user, mod, reason, int(time.time()) - 100, f"user{user}", f"mod{mod}"))
async def count(db, w="1=1"): return await db.fetchval(f"SELECT COUNT(*) FROM messages_log WHERE {w}", (), 0)

async def main():
    db = Database(os.path.join(tempfile.mkdtemp(), "t.db")); await db.connect()
    g = G2(); bot = Bot(db, g); api = ModApi(Dash(bot), srv.ApiError)
    c1, c2, c3 = Chan(501, "general"), Chan(502, "locked", manage=False), Chan(503, "hidden", view=False)
    g.chans = {501: c1, 502: c2, 503: c3}
    boss = g.add(100, "boss", [g.r_admin]); g.add(101, "modguy", [g.r_mod]); alice = g.add(200, "alice", [g.r_vip]); bob = g.add(201, "bob", [g.r_vip])
    R = lambda tier, **k: Req(g, tier, **k)
    cog = cog_ml.MsgLog(bot)
    ign = {"v": False}
    async def fake_ignored(*a, **k): return ign["v"]
    helpers.is_ignored = fake_ignored

    print("settings + defaults")
    s = await msglog.get_settings(db, 1)
    check("default = OFF, 14 days", s["enabled"] is False and s["retention_days"] == 14)
    check("retention validation", [msglog.clamp_retention(v) for v in (0, 1, 90, 91, True, "7", 14.0)] == [None, 1, 90, None, None, None, None])

    print("capture is opt-in")
    await cog.on_message(Msg(g, c1, 1001, alice, "hello before opt-in"))
    check("nothing recorded while OFF", await count(db) == 0)
    s = await msglog.set_settings(db, 1, enabled=True, by=100)
    check("enable keeps 14 days", s["enabled"] and s["retention_days"] == 14)
    await cog.on_message(Msg(g, c1, 1001, alice, "hello world 100% sure_thing", [Att("a.png", 123)]))
    await cog.on_message(Msg(g, c1, 1002, bob, "second message"))
    await cog.on_message(Msg(g, c1, 1003, alice, "bot says", bot=True))
    await cog.on_message(Msg(g, c1, 1004, alice, "hook", webhook=9))
    await cog.on_message(Msg(g, c1, 1001, alice, "duplicate delivery"))
    check("2 human messages recorded; bots/webhooks/duplicates skipped", await count(db) == 2)
    ign["v"] = True
    await cog.on_message(Msg(g, c1, 1005, alice, "ignored channel"))
    ign["v"] = False
    check("ignore list respected", await count(db) == 2)
    row = await db.fetchone("SELECT * FROM messages_log WHERE message_id=1001")
    check("attachments: name+size only, no URL", json.loads(row["attachments"]) == [{"name": "a.png", "size": 123}] and "cdn.example" not in row["attachments"])
    await cog.on_message(Msg(g, c1, 1006, alice, "x" * 6000))
    check("long content truncated", len((await db.fetchone("SELECT content FROM messages_log WHERE message_id=1006"))["content"]) == msglog.MAX_CONTENT)

    print("edits and deletions")
    await cog.on_raw_message_edit(Payload(1, 1001, {"content": "hello EDITED"}))
    await cog.on_raw_message_edit(Payload(1, 1001, {"content": "hello EDITED again"}))
    row = await db.fetchone("SELECT * FROM messages_log WHERE message_id=1001")
    check("edit keeps FIRST version in original", row["content"] == "hello EDITED again" and row["original"] == "hello world 100% sure_thing" and row["edited_at"])
    await cog.on_raw_message_edit(Payload(1, 1001, {"embeds": []}))
    await cog.on_raw_message_edit(Payload(1, 9999, {"content": "never seen"}))
    check("embed-only update ignored; unknown message not invented", await count(db, "message_id=9999") == 0 and (await db.fetchone("SELECT content FROM messages_log WHERE message_id=1001"))["content"] == "hello EDITED again")
    await cog.on_raw_message_delete(Payload(1, 1002))
    row = await db.fetchone("SELECT * FROM messages_log WHERE message_id=1002")
    check("delete marks deleted_at, no deleted_by (author / unknown)", row["deleted_at"] and row["deleted_by"] is None)
    await cog.on_raw_bulk_message_delete(Payload(1, None, ids={1001, 4242}))
    check("bulk delete marks known rows", (await db.fetchone("SELECT deleted_at FROM messages_log WHERE message_id=1001"))["deleted_at"])
    check("other server's data untouched by id collision", await msglog.mark_deleted(db, 2, [1006]) == 1 and (await db.fetchone("SELECT deleted_at FROM messages_log WHERE message_id=1006"))["deleted_at"] is None)

    print("search")
    rows, total = await msglog.search(db, 1)
    check("newest first, string ids", total == 3 and isinstance(rows[0]["message_id"], str))
    _, n = await msglog.search(db, 1, q="100% sure_thing"); check("LIKE wildcards are literal (original text found)", n == 1)
    _, n = await msglog.search(db, 1, q="%"); check("a bare % matches only rows that contain %", n == 1)
    _, n = await msglog.search(db, 1, q="'; DROP TABLE messages_log;--"); check("SQL injection is just text", n == 0 and await count(db) == 3)
    _, n = await msglog.search(db, 1, user_id=201); check("filter by member", n == 1)
    _, n = await msglog.search(db, 1, state="deleted"); check("state deleted", n == 2)
    _, n = await msglog.search(db, 1, state="edited"); check("state edited", n == 1)
    _, n = await msglog.search(db, 1, channel_id=502); check("filter by channel", n == 0)
    _, n = await msglog.search(db, 2); check("server isolation", n == 0)

    print("permissions")
    for fn, kw in ((api.messages, {}), (api.messages_preview, dict(body={"ids": [1]})), (api.messages_delete, dict(body={"ids": [1]})),
                   (api.messages_preserve, dict(body={"ids": [1]})), (api.messages_release, dict(body={"ids": [1]})),
                   (api.messages_settings_put, dict(body={"enabled": False})), (api.messages_clear, dict(body={"confirm": True}))):
        check(f"{fn.__name__}: no tier -> 403", (await status(fn(R(None, **kw))))[0] == 403)
    check("readonly can't search (trial cap)", (await status(api.messages(R("readonly"))))[0] == 403)
    check("trial can search", (await status(api.messages(R("trial"))))[0] == 200)
    check("trial can't delete (moderator cap)", (await status(api.messages_delete(R("trial", body={"ids": [1006], "reason": "r", "confirm": True, "confirm_count": 1}))))[0] == 403)
    check("moderator can't change settings (admin, locked)", (await status(api.messages_settings_put(R("moderator", body={"enabled": False}))))[0] == 403)
    check("override can't lower messages.settings", not modperms.allowed("senior", "messages.settings", {"messages.settings": "readonly"}))
    check("senior can't clear the log", (await status(api.messages_clear(R("senior", body={"confirm": True}))))[0] == 403)

    print("API: search / settings")
    st, d = await status(api.messages(R("trial", query={"q": "EDITED"})))
    check("search finds current text", d["total"] == 1 and d["items"][0]["message_id"] == "1001" and d["users"]["200"]["name"] == "alice" and d["channels"]["501"] == "general")
    st, d = await status(api.messages(R("trial", query={"q": "world"})))
    check("search also finds the ORIGINAL text of an edit", d["total"] == 1)
    check("settings + stats included", d["settings"]["enabled"] and d["stats"]["total"] == 3 and d["page_size"] == 25)
    check("bad filters rejected", all([(await status(api.messages(R("trial", query=q))))[0] == 400 for q in ({"user": "abc"}, {"channel": "-5"}, {"state": "zzz"}, {"case": "x"})]))
    check("settings: invalid values 400", all([(await status(api.messages_settings_put(R("admin", body=b))))[0] == 400 for b in ({"retention_days": 0}, {"retention_days": 91}, {"retention_days": "7"}, {"enabled": "yes"}, {})]))
    st, d = await status(api.messages_settings_put(R("admin", body={"retention_days": 30})))
    check("settings: change retention", st == 200 and d["settings"]["retention_days"] == 30 and d["settings"]["enabled"])
    entries, _ = await modauditlog.list_entries(db, 1, 1, 10, action="messages_settings")
    check("settings change audited", len(entries) == 1 and entries[0]["previous_state"]["retention_days"] == 14)
    await status(api.messages_settings_put(R("admin", body={"retention_days": 14})))

    print("preview / delete / evidence")
    # fresh messages for deletion tests
    for i, (ch, who, txt) in enumerate(((c1, alice, "spam one"), (c1, alice, "spam two"), (c1, bob, "bob spam"), (c2, alice, "in locked"), (c3, alice, "in hidden"))):
        await cog.on_message(Msg(g, ch, 2001 + i, who, txt))
    st, d = await status(api.messages_preview(R("moderator", body={"ids": ["2001", "2002", "2003", "2004", "2005", "999999"]})))
    check("preview: counts + per-channel problems", st == 200 and d["count"] == 5 and d["deletable"] == 3 and d["skipped_count"] == 2)
    check("preview: skipped have reasons", {x["message_id"] for x in d["skipped"]} == {"2004", "2005"} and all(x["reason"] for x in d["skipped"]))
    check("preview writes nothing", await count(db, "preserved=1") == 0 and await count(db, "message_id BETWEEN 2001 AND 2005 AND deleted_at IS NOT NULL") == 0)
    check("selection must be ids XOR filter", (await status(api.messages_preview(R("moderator", body={}))))[0] == 400 and (await status(api.messages_preview(R("moderator", body={"ids": [1], "filter": {"user": "200"}}))))[0] == 400)
    check("purge needs a real filter", (await status(api.messages_preview(R("moderator", body={"filter": {}}))))[0] == 400 and (await status(api.messages_preview(R("moderator", body={"filter": {"state": "all"}}))))[0] == 400)
    check("ids list validated", all([(await status(api.messages_preview(R("moderator", body={"ids": v}))))[0] == 400 for v in ([], "x", [True], [{}], list(range(1, 300)))]))
    st, d = await status(api.messages_preview(R("moderator", body={"filter": {"user": "200", "channel": "501"}})))
    check("preview by filter (member+channel)", d["count"] == 3 and d["by_user"] == {"200": 3})

    base = {"ids": ["2001", "2002", "2003"], "reason": "spam run", "confirm": True, "confirm_count": 3}
    check("needs confirm", (await status(api.messages_delete(R("moderator", body={**base, "confirm": False}))))[0] == 400)
    check("needs reason", (await status(api.messages_delete(R("moderator", body={**base, "reason": "  "}))))[0] == 400)
    check("case must exist", (await status(api.messages_delete(R("moderator", body={**base, "case_number": 77}))))[0] == 400)
    check("nothing deleted by rejected requests", c1.deleted == [] and await count(db, "preserved=1") == 0)
    st, d = await status(api.messages_delete(R("moderator", uid=101, body={**base, "confirm_count": 2})))
    check("stale count -> 409, nothing happens", st == 409 and d["code"] == "stale" and c1.deleted == [] and await count(db, "preserved=1") == 0)
    await mkcase(db, 5, 200, 101)
    st, d = await status(api.messages_delete(R("moderator", uid=101, body={**base, "case_number": 5})))
    check("delete ok", st == 200 and d["code"] == "ok" and d["deleted"] == 3 and sorted(c1.deleted) == [2001, 2002, 2003], d)
    rows = await db.fetchall("SELECT * FROM messages_log WHERE message_id IN (2001,2002,2003)")
    check("evidence preserved: text kept, flagged, by actor, linked to case + reason", all(r["preserved"] == 1 and r["preserved_by"] == 101 and r["case_number"] == 5 and r["reason"] == "spam run" and r["content"] for r in rows))
    check("rows marked deleted BY the staff member", all(r["deleted_at"] and r["deleted_by"] == 101 for r in rows))
    await cog.on_raw_message_delete(Payload(1, 2001))
    check("the Discord delete event doesn't overwrite deleted_by", (await db.fetchone("SELECT deleted_by FROM messages_log WHERE message_id=2001"))["deleted_by"] == 101)
    entries, _ = await modauditlog.list_entries(db, 1, 1, 10, action="bulk_delete")
    check("audited as bulk_delete with case + reason", len(entries) == 1 and entries[0]["case_number"] == 5 and entries[0]["reason"] == "spam run" and entries[0]["actor_id"] == 101)
    st, d = await status(api.messages_delete(R("moderator", body={**base})))
    check("deleting again -> nothing to do (409)", st == 409 and d["code"] == "nothing")

    print("partial failures are reported honestly")
    for i, m in enumerate((3001, 3002, 3003, 3004)):
        await cog.on_message(Msg(g, c1, m, alice, f"batch {m}"))
    c1.fail = {3002: discord.Forbidden, 3003: discord.NotFound, 3004: discord.HTTPException}
    st, d = await status(api.messages_delete(R("moderator", body={"ids": [3001, 3002, 3003, 3004, 2004], "reason": "cleanup", "confirm": True, "confirm_count": 5})))
    check("partial: counts per outcome", st == 200 and d["code"] == "partial" and d["deleted"] == 1 and d["already_gone"] == 1 and d["failed"] == 2 and d["skipped"] == 1, d)
    check("per-message results", d["results"]["3001"] == "deleted" and d["results"]["3002"] == "forbidden" and d["results"]["3003"] == "already_gone" and d["results"]["2004"] == "skipped")
    r = await db.fetchall("SELECT message_id, deleted_at, preserved FROM messages_log WHERE message_id IN (3001,3002,3003,3004)")
    mp = {x["message_id"]: x for x in r}
    check("failed deletions stay NOT deleted in the log; evidence still kept", mp[3002]["deleted_at"] is None and mp[3004]["deleted_at"] is None and mp[3001]["deleted_at"] and mp[3003]["deleted_at"] and all(x["preserved"] for x in r))
    c1.fail = {}
    st, d = await status(api.messages_delete(R("moderator", body={"filter": {"user": "200", "channel": "501", "q": "batch"}, "reason": "retry", "confirm": True, "confirm_count": 2})))
    check("purge by filter: retries only the ones still present", st == 200 and d["deleted"] == 2, d)
    check("purge needs a filter on execute too", (await status(api.messages_delete(R("moderator", body={"filter": {"state": "all"}, "reason": "x", "confirm": True, "confirm_count": 1}))))[0] == 400)

    print("preserve / release")
    st, d = await status(api.messages_preserve(R("trial", uid=101, body={"ids": ["1001", "424242"], "reason": "evidence for case", "case_number": 5})))
    check("trial can preserve (without deleting)", st == 200 and d["preserved"] == 1 and (await db.fetchone("SELECT preserved, case_number FROM messages_log WHERE message_id=1001"))["case_number"] == 5)
    check("preserve of unknown ids -> 404", (await status(api.messages_preserve(R("trial", body={"ids": ["424242"]}))))[0] == 404)
    _, n = await msglog.search(db, 1, case_number=5); check("filter by case lists linked messages", n == 4)
    _, n = await msglog.search(db, 1, state="preserved"); check("state preserved", n >= 4)
    check("release needs reason + moderator", (await status(api.messages_release(R("trial", body={"ids": ["1001"], "reason": "x"}))))[0] == 403 and (await status(api.messages_release(R("moderator", body={"ids": ["1001"]}))))[0] == 400)
    st, d = await status(api.messages_release(R("moderator", body={"ids": ["1001"], "reason": "no longer needed"})))
    check("release", st == 200 and d["released"] == 1 and (await db.fetchone("SELECT preserved FROM messages_log WHERE message_id=1001"))["preserved"] == 0)
    acts = {e["action"] for e in (await modauditlog.list_entries(db, 1, 1, 50))[0]}
    check("preserve + release audited", {"message_preserve", "message_release"} <= acts)

    print("retention / privacy")
    old = int(time.time()) - 20 * 86400
    await db.execute("INSERT INTO messages_log (guild_id, channel_id, message_id, user_id, content, created_at, preserved) VALUES (1,501,5001,200,'old normal',?,0)", (old,))
    await db.execute("INSERT INTO messages_log (guild_id, channel_id, message_id, user_id, content, created_at, preserved) VALUES (1,501,5002,200,'old evidence',?,1)", (old,))
    await db.execute("INSERT INTO messages_log (guild_id, channel_id, message_id, user_id, content, created_at, preserved) VALUES (2,501,5003,200,'other guild default',?,0)", (old,))
    await msglog.set_settings(db, 2, retention_days=30)
    removed = await msglog.prune(db)
    check("prune removes expired, keeps preserved evidence", removed == 1 and await count(db, "message_id=5001") == 0 and await count(db, "message_id=5002") == 1)
    check("each server has its own retention (30 d keeps a 20-day-old row)", await count(db, "message_id=5003") == 1)
    await msglog.set_settings(db, 1, enabled=False)
    await db.execute("UPDATE messages_log SET created_at=? WHERE message_id=1006", (old,))
    check("prune still runs while logging is OFF", await msglog.prune(db) >= 1 and await count(db, "message_id=1006") == 0)
    await cog.on_message(Msg(g, c1, 6001, alice, "after off"))
    check("switching OFF stops capture immediately", await count(db, "message_id=6001") == 0)
    st, d = await status(api.messages_clear(R("admin", body={})))
    check("clear needs confirm", st == 400)
    before_pres = await count(db, "preserved=1")
    st, d = await status(api.messages_clear(R("admin", body={"confirm": True})))
    check("clear removes everything except preserved evidence (this server only)", st == 200 and await count(db, "guild_id=1 AND preserved=0") == 0 and await count(db, "guild_id=1 AND preserved=1") == before_pres and await count(db, "guild_id=2") == 1)

    print("member profile integration")
    await msglog.set_settings(db, 1, enabled=True)
    await cog.on_message(Msg(g, c1, 7001, alice, "profile msg"))
    st, d = await status(api.member(R("trial", match={"uid": "200"})))
    check("profile has message_log (enabled, recent, total) and no 'not yet' for messages", st == 200 and d["message_log"]["enabled"] and d["message_log"]["recent"][0]["content"] == "profile msg" and "messages" not in d["not_yet"], d.get("error"))
    st, d = await status(api.member(R("readonly", match={"uid": "200"})))
    check("readonly: message_log hidden (null)", st == 200 and d["message_log"] is None)

    print(f"\n{passed} ok, {failed} failed")
    sys.exit(1 if failed else 0)

asyncio.run(main())

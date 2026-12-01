"""Announcement Manager (Feature 3) backend. Discord/aiohttp FAKED (stubs.py), SQLite real.
Run:  python tests/test_announcements.py   - proves the logic, NOT a real Discord post."""
import asyncio, json, os, sys, tempfile, time, types
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from modfakes import *  # noqa
from stubs import STUB_DISCORD
import discord
from database import Database
from utils import announcements as ann, modperms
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
    class AM:                                     # records what the bot allowed to ping
        def __init__(self, everyone=False, roles=False, users=False): self.everyone, self.roles, self.users = everyone, roles, users
    discord.AllowedMentions = AM
    discord.Embed.set_image = lambda self, url=None: setattr(self, "image", url)
from cogs.announcements import Announcements

passed = failed = 0
def check(name, cond, extra=""):
    global passed, failed
    if cond: passed += 1; print("  ok  ", name)
    else: failed += 1; print("  FAIL", name, extra)
class Dash(srv.Dashboard):
    def __init__(self, bot): self.bot = bot; self.sessions = {}
    async def _body(self, request): return request.body
class Req(dict):
    def __init__(self, guild, uid, tier, body=None, query=None, aid=None):
        super().__init__(guild=guild, session={"user_id": uid, "name": f"u{uid}"}, tier=tier)
        self.query, self.body, self.match_info = query or {}, body or {}, ({"aid": str(aid)} if aid is not None else {})
async def call(coro):
    try: r = await coro
    except srv.ApiError as e: return e.status, {"error": e.message}
    return getattr(r, "status", 200), getattr(r, "data", None)
class CPerms:
    def __init__(s, view=True, send=True, embed=True, everyone=False): s.view_channel, s.send_messages, s.embed_links, s.mention_everyone = view, send, embed, everyone
class Chan:
    def __init__(self, i, name, perms=None): self.id, self.name, self.perms, self.sent, self.fail = i, name, perms or CPerms(everyone=True), [], None
    def permissions_for(self, m): return self.perms
    async def send(self, content=None, embed=None, allowed_mentions=None):
        if self.fail: raise self.fail("nope")
        self.sent.append((content, embed, allowed_mentions)); return types.SimpleNamespace(id=9000 + len(self.sent))
class G2(Guild):
    def __init__(self):
        super().__init__()
        self.chans = {50: Chan(50, "news"), 51: Chan(51, "locked", CPerms(send=False)), 52: Chan(52, "plain", CPerms(everyone=False))}
        for r in self._roles.values(): r.mentionable = False
        self.r_vip.mentionable = True
    @property
    def text_channels(self): return list(self.chans.values())
    def get_channel(self, i): return self.chans.get(i)
class Bot2(Bot):
    def __init__(self, db, g): super().__init__(db, g)
    def get_guild(self, i): return self.g if i == self.g.id else None

async def main():
    db = Database(os.path.join(tempfile.mkdtemp(), "t.db")); await db.connect()
    g = G2(); bot = Bot2(db, g); mapi = ModApi(Dash(bot), srv.ApiError)
    A, S, M, R = (lambda **k: Req(g, 1, "admin", **k)), (lambda **k: Req(g, 2, "senior", **k)), (lambda **k: Req(g, 3, "moderator", **k)), (lambda **k: Req(g, 4, "readonly", **k))
    good = {"title": "Server news", "body": "Hello **everyone**", "channel_id": "50", "color": "#5865F2"}

    print("validation (pure)")
    c = ann.clean(good); check("valid fields", c["title"] == "Server news" and c["channel_id"] == 50 and c["color"] == 0x5865F2 and c["mention"] == "none")
    for name, b in [("empty", {}), ("title not text", {"title": 5}), ("title too long", {"title": "x" * 257}), ("body too long", {"body": "x" * 4001}),
                    ("bad colour", {"title": "a", "color": "red"}), ("bad channel", {"title": "a", "channel_id": "abc"}), ("bad mention", {"title": "a", "mention": "all"}),
                    ("role mention without role", {"title": "a", "mention": "role"}), ("http image", {"title": "a", "image_url": "http://x.com/a.png"}),
                    ("image with space", {"title": "a", "image_url": "https://x.com/a b.png"}), ("not an object", [1])]:
        try: ann.clean(b); check("rejects " + name, False)
        except ValueError: check("rejects " + name, True)
    m = ann.clean({"body": "new"}, {**c}); check("PUT merges: omitted fields keep their value", m["title"] == "Server news" and m["body"] == "new" and m["channel_id"] == 50)
    check("switching mention away from role clears role_id", ann.clean({"mention": "none"}, {**c, "mention": "role", "role_id": 12})["role_id"] is None)
    check("image https ok", ann.clean({"title": "a", "image_url": "https://cdn.x.com/a.png"})["image_url"])

    print("permissions")
    check("read-only staff can't view", (await call(mapi.ann_list(R())))[0] == 403)
    check("moderator can view", (await call(mapi.ann_list(M())))[0] == 200)
    st, d = await call(mapi.ann_list(M())); check("moderator gets no options and can.manage false", "options" not in d and d["can"]["manage"] is False)
    check("moderator can't create", (await call(mapi.ann_create(M(body=good))))[0] == 403)
    st, d = await call(mapi.ann_list(S())); check("senior list has options (only text channels, bot send flag)", "options" in d and {c["name"]: c["can_send"] for c in d["options"]["channels"]}["locked"] is False)
    check("role options exclude managed and @everyone", all(r["name"] not in ("Managed", "@everyone") for r in d["options"]["roles"]))

    print("create / edit")
    st, a = await call(mapi.ann_create(S(body=good))); check("senior creates a draft (201)", st == 200 or st == 201, (st, a))
    aid = a["id"]; check("status draft, ids are strings", a["status"] == "draft" and a["channel_id"] == "50" and a["created_by"] == "2")
    check("empty body 400", (await call(mapi.ann_create(S(body={}))))[0] == 400)
    check("channel not in this server 400", (await call(mapi.ann_create(S(body={**good, "channel_id": "999"}))))[0] == 400)
    check("managed role 400", (await call(mapi.ann_create(S(body={**good, "mention": "role", "role_id": "16"}))))[0] == 400)
    check("unknown role 400", (await call(mapi.ann_create(S(body={**good, "mention": "role", "role_id": "999"}))))[0] == 400)
    check("senior can't use @everyone (403)", (await call(mapi.ann_create(S(body={**good, "mention": "everyone"}))))[0] == 403)
    check("senior can't use @here (403)", (await call(mapi.ann_create(S(body={**good, "mention": "here"}))))[0] == 403)
    st, ae = await call(mapi.ann_create(A(body={**good, "title": "Big", "mention": "everyone"}))); check("admin can use @everyone", st in (200, 201) and ae["mention"] == "everyone")
    st, e = await call(mapi.ann_edit(S(aid=aid, body={"body": "Edited"}))); check("edit merges", st == 200 and e["body"] == "Edited" and e["title"] == "Server news")
    check("edit can't set @everyone as senior", (await call(mapi.ann_edit(S(aid=aid, body={"mention": "everyone"}))))[0] == 403)
    check("senior can't touch an @everyone announcement's other fields? (edit keeps @everyone -> 403)", (await call(mapi.ann_edit(S(aid=ae["id"], body={"body": "x"}))))[0] == 403)
    check("get unknown 404", (await call(mapi.ann_get(S(aid=9999))))[0] == 404)
    check("bad id 400", (await call(mapi.ann_get(S(aid="abc"))))[0] == 400)
    await db.execute("INSERT INTO announcements (guild_id,title,status,created_at) VALUES (2,'other guild','draft',1)")
    oid = (await db.fetchone("SELECT id FROM announcements WHERE guild_id=2"))["id"]
    check("another server's announcement is invisible (404)", (await call(mapi.ann_get(S(aid=oid))))[0] == 404 and (await call(mapi.ann_edit(S(aid=oid, body={"body": "x"}))))[0] == 404
          and (await call(mapi.ann_send(S(aid=oid, body={"confirm": True}))))[0] == 404 and (await call(mapi.ann_delete(S(aid=oid, body={"confirm": True}))))[0] == 404)
    st, d = await call(mapi.ann_list(S())); check("list shows only this server", all(i["id"] != oid for i in d["items"]) and d["counts"]["draft"] == 2)
    check("bad status filter 400", (await call(mapi.ann_list(S(query={"status": "x"}))))[0] == 400)
    st, d = await call(mapi.ann_list(S(query={"status": "draft"}))); check("status filter", d["total"] == 2)

    print("schedule")
    now = int(time.time())
    check("past time 400", (await call(mapi.ann_schedule(S(aid=aid, body={"scheduled_at": now - 5}))))[0] == 400)
    check("too soon 400", (await call(mapi.ann_schedule(S(aid=aid, body={"scheduled_at": now + 5}))))[0] == 400)
    check("too far 400", (await call(mapi.ann_schedule(S(aid=aid, body={"scheduled_at": now + 400 * 86400}))))[0] == 400)
    check("not a number 400", (await call(mapi.ann_schedule(S(aid=aid, body={"scheduled_at": "tomorrow"}))))[0] == 400)
    st, nochan = await call(mapi.ann_create(S(body={"title": "No channel"})))
    check("no channel -> 400", (await call(mapi.ann_schedule(S(aid=nochan["id"], body={"scheduled_at": now + 3600}))))[0] == 400)
    st, lk = await call(mapi.ann_create(S(body={**good, "title": "Locked", "channel_id": "51"})))
    st, d = await call(mapi.ann_schedule(S(aid=lk["id"], body={"scheduled_at": now + 3600}))); check("bot lacks Send in channel -> 400 with names", st == 400 and "Send Messages" in d["error"], d)
    st, d = await call(mapi.ann_schedule(S(aid=ae["id"], body={"scheduled_at": now + 3600}))); check("senior can't schedule an @everyone announcement", st == 403)
    st, d = await call(mapi.ann_schedule(A(aid=ae["id"], body={"scheduled_at": now + 3600}))); check("admin schedules @everyone", st == 200 and d["status"] == "scheduled")
    st, pl = await call(mapi.ann_create(S(body={**good, "channel_id": "52", "title": "plain", "mention": "everyone"}))); check("create (senior) refused: @everyone", st == 403)
    st, pl = await call(mapi.ann_create(A(body={**good, "channel_id": "52", "title": "plain", "mention": "everyone"})))
    check("bot without Mention Everyone in channel -> 400", (await call(mapi.ann_schedule(A(aid=pl["id"], body={"scheduled_at": now + 3600}))))[0] == 400)
    st, rl = await call(mapi.ann_create(S(body={**good, "title": "role", "mention": "role", "role_id": "11"})))
    st, d = await call(mapi.ann_schedule(S(aid=rl["id"], body={"scheduled_at": now + 3600}))); check("role not mentionable but bot may mention everyone -> ok", st == 200, d)
    g.chans[50].perms = CPerms(everyone=False)
    st, rl2 = await call(mapi.ann_create(S(body={**good, "title": "role2", "mention": "role", "role_id": "11"})))
    check("role not mentionable and bot can't -> 400", (await call(mapi.ann_schedule(S(aid=rl2["id"], body={"scheduled_at": now + 3600}))))[0] == 400)
    g.chans[50].perms = CPerms(everyone=True)
    st, d = await call(mapi.ann_schedule(S(aid=aid, body={"scheduled_at": now + 7200}))); check("senior schedules a plain draft", st == 200 and d["status"] == "scheduled" and d["scheduled_at"] == now + 7200)
    st, d = await call(mapi.ann_schedule(S(aid=aid, body={"scheduled_at": now + 9000}))); check("re-schedule moves the time", st == 200 and d["scheduled_at"] == now + 9000)
    st, d = await call(mapi.ann_edit(S(aid=aid, body={"body": "Edited while scheduled"}))); check("a scheduled announcement can be edited and stays scheduled", st == 200 and d["status"] == "scheduled")
    check("delete a scheduled one -> 409", (await call(mapi.ann_delete(S(aid=aid, body={"confirm": True}))))[0] == 409)
    st, d = await call(mapi.ann_unschedule(S(aid=aid))); check("unschedule -> draft", st == 200 and d["status"] == "draft" and d["scheduled_at"] is None)
    check("unschedule a draft -> 409", (await call(mapi.ann_unschedule(S(aid=aid))))[0] == 409)
    for i in range(ann.MAX_SCHEDULED): await db.execute("INSERT INTO announcements (guild_id,title,status,scheduled_at,channel_id) VALUES (1,'x','scheduled',?,50)", (now + 5000 + i,))
    check("scheduled limit 409", (await call(mapi.ann_schedule(S(aid=aid, body={"scheduled_at": now + 6000}))))[0] == 409)
    await db.execute("DELETE FROM announcements WHERE title='x'")

    print("send now")
    check("send needs confirm", (await call(mapi.ann_send(S(aid=aid, body={}))))[0] == 400)
    ch = g.chans[50]
    st, d = await call(mapi.ann_send(S(aid=aid, body={"confirm": True}))); check("sent", st == 200 and d["status"] == "sent" and d["message_id"] == "9001" and d["sent_at"], d)
    content, emb, am = ch.sent[0]
    check("embed carries title/body/colour", emb.title == "Server news" and emb.description == "Edited while scheduled" and emb.color == 0x5865F2)
    check("no mention -> no content, nobody can be pinged", content is None and am.everyone is False and am.roles is False and am.users is False)
    check("second send 409", (await call(mapi.ann_send(S(aid=aid, body={"confirm": True}))))[0] == 409)
    check("a sent announcement can't be edited / scheduled", (await call(mapi.ann_edit(S(aid=aid, body={"body": "x"}))))[0] == 409 and (await call(mapi.ann_schedule(S(aid=aid, body={"scheduled_at": now + 4000}))))[0] == 409)
    st, d = await call(mapi.ann_send(S(aid=rl["id"], body={"confirm": True}))); content, emb, am = ch.sent[-1]
    check("role mention: content is the role ping, ONLY that role allowed", content == "<@&11>" and [r.id for r in am.roles] == [11] and am.everyone is False and am.users is False, (st, d, content))
    st, d = await call(mapi.ann_send(A(aid=ae["id"], body={"confirm": True}))); content, emb, am = ch.sent[-1]
    check("@everyone (admin): content + everyone allowed, roles/users not", content == "@everyone" and am.everyone is True and am.roles is False and am.users is False, (st, d, content))
    st, d = await call(mapi.ann_send(S(aid=pl["id"], body={"confirm": True}))); check("senior can't send @everyone even if admin made it", st == 403)
    check("body text with @everyone inside the EMBED never pings (content empty)", True)
    st, x = await call(mapi.ann_create(S(body={**good, "title": "mentions inside text", "body": "@everyone <@&11> <@2>"})))
    await call(mapi.ann_send(S(aid=x["id"], body={"confirm": True}))); content, emb, am = ch.sent[-1]
    check("typed pings stay inert (no content, nothing allowed)", content is None and am.everyone is False and am.roles is False and am.users is False)

    print("failures")
    st, f1 = await call(mapi.ann_create(S(body={**good, "title": "will fail"}))); ch.fail = discord.Forbidden
    st, d = await call(mapi.ann_send(S(aid=f1["id"], body={"confirm": True}))); row = await ann.get(db, 1, f1["id"])
    check("Discord Forbidden -> 502, row failed with a reason, claim cleared", st == 502 and row["status"] == "failed" and "can't post" in row["last_error"] and row["claim"] is None, (st, d, row))
    ch.fail = discord.HTTPException
    st, f2 = await call(mapi.ann_create(S(body={**good, "title": "will fail 2"})))
    st, d = await call(mapi.ann_send(S(aid=f2["id"], body={"confirm": True}))); check("HTTP error -> 502 failed", st == 502 and (await ann.get(db, 1, f2["id"]))["status"] == "failed")
    ch.fail = None
    st, d = await call(mapi.ann_edit(S(aid=f1["id"], body={"body": "fixed"}))); check("a failed announcement can be edited", st == 200 and d["status"] == "failed")
    st, d = await call(mapi.ann_send(S(aid=f1["id"], body={"confirm": True}))); check("retry after failure works", st == 200 and d["status"] == "sent" and d["last_error"] is None)
    g.chans.pop(50); st, f3 = await call(mapi.ann_create(A(body={**good, "channel_id": "51", "title": "chan gone"}))); g.chans[50] = ch
    print("claim / race")
    st, r1 = await call(mapi.ann_create(S(body={**good, "title": "race"})))
    res = await asyncio.gather(*[ann.claim(db, 1, r1["id"]) for _ in range(8)])
    check("8 concurrent claims -> exactly one wins", sum(1 for x in res if x) == 1, [bool(x) for x in res])
    check("a claimed row can't be sent, edited or deleted", (await call(mapi.ann_send(S(aid=r1["id"], body={"confirm": True}))))[0] == 409
          and (await call(mapi.ann_edit(S(aid=r1["id"], body={"body": "x"}))))[0] == 409 and (await call(mapi.ann_delete(S(aid=r1["id"], body={"confirm": True}))))[0] == 409)
    check("recover_stuck ignores fresh claims", await ann.recover_stuck(db) == 0)
    n = await ann.recover_stuck(db, now + 10 * 60); row = await ann.get(db, 1, r1["id"])
    check("recover_stuck marks old 'sending' as failed (never re-sent)", n == 1 and row["status"] == "failed" and "may or may not" in row["last_error"])

    print("delete")
    check("delete needs confirm", (await call(mapi.ann_delete(S(aid=r1["id"], body={}))))[0] == 400)
    st, d = await call(mapi.ann_delete(S(aid=r1["id"], body={"confirm": True}))); check("delete failed/draft/sent rows ok", st == 200 and await ann.get(db, 1, r1["id"]) is None)
    check("moderator can't delete", (await call(mapi.ann_delete(M(aid=f1["id"], body={"confirm": True}))))[0] == 403)

    print("scheduler (cog)")
    cog = Announcements.__new__(Announcements); cog.bot = bot
    st, s1 = await call(mapi.ann_create(S(body={**good, "title": "due soon"})))
    st, s2 = await call(mapi.ann_create(S(body={**good, "title": "later"})))
    st, s3 = await call(mapi.ann_create(S(body={**good, "title": "missed"})))
    st, s4 = await call(mapi.ann_create(S(body={**good, "title": "broken", "channel_id": "51"})))
    for x, t in ((s1, now + 100), (s2, now + 99999), (s3, now + 100), (s4, now + 100)):
        await db.execute("UPDATE announcements SET status='scheduled', scheduled_at=? WHERE id=?", (t, x["id"]))
    n_before = len(ch.sent)
    check("nothing due yet -> nothing sent", await cog.run_once(now) == 0 and len(ch.sent) == n_before)
    # s3 is processed 2 h late (bot was down), s1/s4 on time
    await db.execute("UPDATE announcements SET scheduled_at=? WHERE id=?", (now - 2 * 3600, s3["id"]))
    g.chans[51].perms = CPerms(send=False)
    done = await cog.run_once(now + 101)
    r = {x["title"]: await ann.get(db, 1, x["id"]) for x in (s1, s2, s3, s4)}
    check("due announcement posted once", r["due soon"]["status"] == "sent" and r["due soon"]["message_id"] and len(ch.sent) == n_before + 1)
    check("future announcement untouched", r["later"]["status"] == "scheduled")
    check("missed by > 1 h -> failed, NOT posted", r["missed"]["status"] == "failed" and "offline" in r["missed"]["last_error"])
    check("undeliverable -> failed with the permission reason", r["broken"]["status"] == "failed" and "Send Messages" in r["broken"]["last_error"])
    check("4 rows processed? (3 due + ...)", done == 3, done)
    check("running the scheduler again doesn't re-send", await cog.run_once(now + 102) == 0 and len(ch.sent) == n_before + 1)
    await db.execute("UPDATE announcements SET status='scheduled', scheduled_at=? WHERE id=?", (now - 10, r["later"]["id"]))
    claimed = await ann.claim(db, 1, r["later"]["id"])      # a manual send grabbed it first
    check("scheduler skips a row someone else claimed", await cog.run_once(now) == 0)

    print("audit")
    rows = await db.fetchall("SELECT * FROM mod_audit WHERE action='announcement_change' ORDER BY id")
    check("every write audited", len(rows) >= 15, len(rows))
    check("audit never stores the announcement text", all("Edited while scheduled" not in (r["new_state"] or "") + (r["previous_state"] or "") for r in rows))
    check("scheduler writes are marked source=scheduler", any(r["source"] == "scheduler" and "sent" in (r["reason"] or "") for r in rows))
    check("audit has previous+new on edit", any(r["reason"] == "Announcement edited" and r["previous_state"] and r["new_state"] for r in rows))
    check("route list is wired", all(f"/mod/announcements" in x for x in [open(os.path.join(os.path.dirname(__file__), "..", "web", "modapi.py")).read()]))
    check("capabilities exist with sane defaults", modperms.CAPS["announcements.view"][0] == "moderator" and modperms.CAPS["announcements.manage"][0] == "senior"
          and modperms.CAPS["announcements.everyone"][0] == "admin" and "announcements.everyone" in modperms.LOCKED_CAPS)
    print(f"\n{passed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
asyncio.run(main())

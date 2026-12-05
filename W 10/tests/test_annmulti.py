"""Announcement multi-channel delivery (Stage 3 gap-closing) backend. Discord/aiohttp FAKED (stubs.py), SQLite real.
Run:  python tests/test_annmulti.py   - proves the logic, NOT a real Discord post."""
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
    import discord
    db = Database(os.path.join(tempfile.mkdtemp(), "t.db")); await db.connect()
    g = G2(); g.chans[53] = Chan(53, "extra"); g.chans[54] = Chan(54, "alerts")
    bot = Bot2(db, g); mapi = ModApi(Dash(bot), srv.ApiError); cog = Announcements(bot)
    S, M = (lambda **k: Req(g, 2, "senior", **k)), (lambda **k: Req(g, 3, "moderator", **k))
    now = int(time.time())
    base = {"title": "Multi", "body": "Hello", "color": "#5865F2"}

    print("validation (pure)")
    c = ann.clean({**base, "channel_ids": ["50", 53, "50"]}); check("channel_ids deduped, first mirrors channel_id", c["channel_ids"] == [50, 53] and c["channel_id"] == 50)
    c = ann.clean({**base, "channel_id": "50"}); check("old single channel_id still accepted", c["channel_ids"] == [50] and c["channel_id"] == 50)
    c = ann.clean({**base, "channel_id": "50", "channel_ids": ["53"]}); check("channel_ids wins over channel_id", c["channel_ids"] == [53] and c["channel_id"] == 53)
    check("PUT without channels keeps them", ann.clean({"body": "x"}, {**c, "title": "t"})["channel_ids"] == [53])
    check("legacy current (only channel_id) keeps its channel", ann.clean({"body": "x"}, {"title": "t", "body": "b", "color": 1, "channel_id": 50, "mention": "none", "role_id": None, "image_url": None})["channel_ids"] == [50])
    check("empty list clears", ann.clean({**base, "channel_ids": []})["channel_ids"] == [] and ann.clean({**base, "channel_ids": None})["channel_id"] is None)
    for name, b in [("not a list", {"channel_ids": "50"}), ("bad id", {"channel_ids": ["abc"]}), ("bool id", {"channel_ids": [True]}),
                    ("too many", {"channel_ids": [str(i) for i in range(1, ann.MAX_CHANNELS + 2)]})]:
        try: ann.clean({**base, **b}); check("rejects " + name, False)
        except ValueError: check("rejects " + name, True)

    print("create / API shape")
    st, a = await call(mapi.ann_create(S(body={**base, "channel_ids": ["50", "53", "54"]})))
    check("created with 3 channels", st == 201 and a["channel_ids"] == ["50", "53", "54"] and a["channel_id"] == "50" and len(a["targets"]) == 3, a)
    check("targets start pending with names", all(t["status"] == "pending" for t in a["targets"]) and [t["channel_name"] for t in a["targets"]] == ["news", "extra", "alerts"])
    check("delivery summary", a["delivery"] == {"total": 3, "sent": 0, "failed": 0})
    aid = a["id"]
    check("channel outside this server 400", (await call(mapi.ann_create(S(body={**base, "channel_ids": ["50", "999"]}))))[0] == 400)
    check("moderator can't create", (await call(mapi.ann_create(M(body={**base, "channel_ids": ["50"]}))))[0] == 403)
    st, d = await call(mapi.ann_list(S())); check("list exposes channels limit and per-channel targets", d["limits"]["channels"] == ann.MAX_CHANNELS and d["items"][0]["targets"])
    st, e = await call(mapi.ann_edit(S(aid=aid, body={"channel_ids": ["50", "54"]}))); check("edit replaces the channel list", st == 200 and e["channel_ids"] == ["50", "54"], e)
    check("row mirrors first channel", (await db.fetchone("SELECT channel_id FROM announcements WHERE id=?", (aid,)))["channel_id"] == 50)
    st, e = await call(mapi.ann_edit(S(aid=aid, body={"body": "text only"}))); check("text-only edit keeps channels", e["channel_ids"] == ["50", "54"])
    st, e = await call(mapi.ann_edit(S(aid=aid, body={"channel_ids": ["50", "53", "54"]}))); check("add a channel back", e["channel_ids"] == ["50", "53", "54"])
    n = await db.fetchval("SELECT COUNT(*) FROM announcement_targets WHERE announcement_id=?", (aid,)); check("no duplicate target rows", n == 3, n)

    print("send now: all channels")
    check("send needs confirm", (await call(mapi.ann_send(S(aid=aid, body={}))))[0] == 400)
    st, d = await call(mapi.ann_send(S(aid=aid, body={"confirm": True})))
    check("sent to all three", st == 200 and d["status"] == "sent" and d["delivery"] == {"total": 3, "sent": 3, "failed": 0}, d)
    check("one post per channel", all(len(g.chans[i].sent) == 1 for i in (50, 53, 54)) and not g.chans[51].sent)
    check("each target has its own message id", all(t["message_id"] for t in d["targets"]) and all(t["sent_at"] for t in d["targets"]))
    check("announcement message_id = first channel's", d["message_id"] == d["targets"][0]["message_id"])
    check("second send 409, nothing re-posted", (await call(mapi.ann_send(S(aid=aid, body={"confirm": True}))))[0] == 409 and all(len(g.chans[i].sent) == 1 for i in (50, 53, 54)))
    check("sent announcement not editable", (await call(mapi.ann_edit(S(aid=aid, body={"channel_ids": ["50"]}))))[0] == 409)

    print("pre-flight: one bad channel blocks send/schedule")
    st, b = await call(mapi.ann_create(S(body={**base, "channel_ids": ["50", "51"]})))
    bid = b["id"]
    st, d = await call(mapi.ann_send(S(aid=bid, body={"confirm": True}))); check("send refused (400) naming the problem", st == 400 and "locked" in d["error"], d)
    check("nothing was posted and row is still a draft", len(g.chans[50].sent) == 1 and (await db.fetchone("SELECT status FROM announcements WHERE id=?", (bid,)))["status"] == "draft")
    check("schedule refused too", (await call(mapi.ann_schedule(S(aid=bid, body={"scheduled_at": now + 4000}))))[0] == 400)
    st, nb = await call(mapi.ann_create(S(body=base))); check("no channel at all: send 400", (await call(mapi.ann_send(S(aid=nb["id"], body={"confirm": True}))))[0] == 400)

    print("partial failure at send time + retry only the missing ones")
    st, p = await call(mapi.ann_create(S(body={**base, "title": "Partial", "channel_ids": ["50", "53", "54"]})))
    pid = p["id"]
    g.chans[53].fail = discord.HTTPException          # Discord rejects only this channel
    sent_before = {i: len(g.chans[i].sent) for i in (50, 53, 54)}
    st, d = await call(mapi.ann_send(S(aid=pid, body={"confirm": True})))
    check("API answers 502 (not everything delivered)", st == 502 and "2 of 3" in d["error"] and "#extra" in d["error"], d)
    row = await db.fetchone("SELECT * FROM announcements WHERE id=?", (pid,)); check("announcement is failed (never 'sent' while a channel is missing)", row["status"] == "failed" and "2 of 3" in row["last_error"])
    st, d = await call(mapi.ann_get(S(aid=pid)))
    sm = {t["channel_id"]: t for t in d["targets"]}
    check("per-channel status: 50 sent, 53 failed with error, 54 sent", sm["50"]["status"] == "sent" and sm["53"]["status"] == "failed" and sm["53"]["error"] and sm["54"]["status"] == "sent", d["targets"])
    check("the other channels were still posted", len(g.chans[50].sent) == sent_before[50] + 1 and len(g.chans[54].sent) == sent_before[54] + 1 and len(g.chans[53].sent) == sent_before[53])
    check("delivery summary 2 sent 1 failed", d["delivery"] == {"total": 3, "sent": 2, "failed": 1})
    st, d = await call(mapi.ann_edit(S(aid=pid, body={"channel_ids": ["53", "54"]}))); check("an already-posted channel can't be removed (409)", st == 409 and "already posted" in d["error"], d)
    check("failed edit changed nothing", len((await call(mapi.ann_get(S(aid=pid))))[1]["targets"]) == 3)
    g.chans[53].fail = None
    st, d = await call(mapi.ann_send(S(aid=pid, body={"confirm": True})))
    check("retry succeeds", st == 200 and d["status"] == "sent" and d["delivery"]["sent"] == 3, d)
    check("retry posted ONLY to the missing channel (no duplicates)", len(g.chans[50].sent) == sent_before[50] + 1 and len(g.chans[54].sent) == sent_before[54] + 1 and len(g.chans[53].sent) == sent_before[53] + 1)

    print("a failed channel can be swapped for another before the retry")
    st, q = await call(mapi.ann_create(S(body={**base, "title": "Swap", "channel_ids": ["50", "53"]})))
    qid = q["id"]; g.chans[53].fail = discord.Forbidden
    await call(mapi.ann_send(S(aid=qid, body={"confirm": True})))
    g.chans[53].fail = None
    st, d = await call(mapi.ann_edit(S(aid=qid, body={"channel_ids": ["50", "54"]}))); check("failed channel replaced by #alerts", st == 200 and d["channel_ids"] == ["50", "54"] and d["targets"][0]["status"] == "sent", d)
    n50 = len(g.chans[50].sent); st, d = await call(mapi.ann_send(S(aid=qid, body={"confirm": True})))
    check("retry sends only to the new channel", st == 200 and d["status"] == "sent" and len(g.chans[50].sent) == n50, d)

    print("bot loses permission in one channel after scheduling (scheduler)")
    st, h = await call(mapi.ann_create(S(body={**base, "title": "Sched", "channel_ids": ["50", "53", "54"]})))
    hid = h["id"]
    st, d = await call(mapi.ann_schedule(S(aid=hid, body={"scheduled_at": now + 120}))); check("scheduled with 3 channels", st == 200 and d["status"] == "scheduled", d)
    g.chans[54].perms = CPerms(send=False)
    n = {i: len(g.chans[i].sent) for i in (50, 53, 54)}
    done = await cog.run_once(now + 125)
    check("scheduler processed it", done == 1)
    st, d = await call(mapi.ann_get(S(aid=hid))); sm = {t["channel_id"]: t for t in d["targets"]}
    check("2 sent, #alerts failed with the permission reason", d["status"] == "failed" and sm["54"]["status"] == "failed" and "Send Messages" in sm["54"]["error"] and sm["50"]["status"] == "sent" and sm["53"]["status"] == "sent", d)
    check("posted in the healthy channels only", len(g.chans[50].sent) == n[50] + 1 and len(g.chans[53].sent) == n[53] + 1 and len(g.chans[54].sent) == n[54])
    arow = (await db.fetchall("SELECT * FROM mod_audit WHERE action='announcement_change' AND source='scheduler' ORDER BY id DESC"))[0]
    check("scheduler audit says failed and lists channel ids, no text", "failed" in arow["reason"] and "Hello" not in (arow["new_state"] or "") and '"channel_ids"' in (arow["new_state"] or ""), arow)
    g.chans[54].perms = CPerms(everyone=True)
    st, d = await call(mapi.ann_send(S(aid=hid, body={"confirm": True}))); check("fix permission + retry delivers the rest", st == 200 and d["status"] == "sent" and len(g.chans[54].sent) == n[54] + 1 and len(g.chans[50].sent) == n[50] + 1, d)

    print("missed schedule (bot offline) marks every channel failed, posts nothing")
    st, m = await call(mapi.ann_create(S(body={**base, "title": "Missed", "channel_ids": ["50", "53"]})))
    mid_ = m["id"]; await call(mapi.ann_schedule(S(aid=mid_, body={"scheduled_at": now + 100})))
    n = {i: len(g.chans[i].sent) for i in (50, 53)}
    await cog.run_once(now + 100 + ann.MISSED_GRACE + 5)
    st, d = await call(mapi.ann_get(S(aid=mid_)))
    check("failed, both channels failed with the offline reason, nothing posted", d["status"] == "failed" and all(t["status"] == "failed" and "offline" in t["error"] for t in d["targets"]) and all(len(g.chans[i].sent) == n[i] for i in n), d)

    print("legacy single-channel rows (no target rows) still work")
    now_i = int(time.time())
    lid = await db.execute("INSERT INTO announcements (guild_id,title,body,color,channel_id,mention,status,created_by,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                           (g.id, "Legacy draft", "old row", 1, 50, "none", "draft", 2, now_i, now_i))
    st, d = await call(mapi.ann_get(S(aid=lid))); check("legacy draft shows one synthetic pending channel", st == 200 and d["channel_ids"] == ["50"] and d["targets"][0]["status"] == "pending")
    check("no rows written by merely viewing", await db.fetchval("SELECT COUNT(*) FROM announcement_targets WHERE announcement_id=?", (lid,)) == 0)
    n50 = len(g.chans[50].sent); st, d = await call(mapi.ann_send(S(aid=lid, body={"confirm": True})))
    check("legacy draft sends once to its channel and targets appear", st == 200 and d["status"] == "sent" and len(g.chans[50].sent) == n50 + 1 and d["targets"][0]["status"] == "sent", d)
    sid = await db.execute("INSERT INTO announcements (guild_id,title,body,color,channel_id,mention,status,message_id,sent_at,created_by,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                           (g.id, "Legacy sent", "old", 1, 50, "none", "sent", 777, now_i, 2, now_i, now_i))
    st, d = await call(mapi.ann_get(S(aid=sid))); check("legacy SENT row shows sent with its message id", d["targets"][0]["status"] == "sent" and d["targets"][0]["message_id"] == "777")
    fid = await db.execute("INSERT INTO announcements (guild_id,title,body,color,channel_id,mention,status,last_error,created_by,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                           (g.id, "Legacy failed", "old", 1, 53, "none", "failed", "Discord refused", 2, now_i, now_i))
    st, d = await call(mapi.ann_get(S(aid=fid))); check("legacy FAILED row shows failed + error", d["targets"][0]["status"] == "failed" and d["targets"][0]["error"] == "Discord refused")
    st, d = await call(mapi.ann_edit(S(aid=fid, body={"channel_ids": ["53", "54"]}))); check("legacy failed row can gain a channel", st == 200 and d["channel_ids"] == ["53", "54"], d)
    st, d = await call(mapi.ann_edit(S(aid=lid, body={"title": "x"}))); check("editing a sent legacy row is 409", st == 409)
    st, d = await call(mapi.ann_list(S())); check("list handles legacy + new rows together", st == 200 and all("targets" in i for i in d["items"]))

    print("stuck 'sending' recovery marks the in-flight channel failed")
    st, k = await call(mapi.ann_create(S(body={**base, "title": "Stuck", "channel_ids": ["50", "53"]})))
    kid = k["id"]; tg = await ann.ensure_targets(db, await ann.get(db, g.id, kid))
    await db.execute("UPDATE announcements SET status='sending', claim='x', claimed_at=? WHERE id=?", (now_i - 1000, kid))
    await db.execute("UPDATE announcement_targets SET status='sending' WHERE id=?", (tg[0]["id"],))
    check("recover_stuck handles it", await ann.recover_stuck(db) == 1)
    st, d = await call(mapi.ann_get(S(aid=kid))); check("announcement failed, interrupted channel failed, untouched channel still pending", d["status"] == "failed" and d["targets"][0]["status"] == "failed" and "interrupted" in d["targets"][0]["error"] and d["targets"][1]["status"] == "pending", d)

    print("delete / limits / audit")
    check("delete needs confirm", (await call(mapi.ann_delete(S(aid=aid, body={}))))[0] == 400)
    check("delete a sent multi-channel row", (await call(mapi.ann_delete(S(aid=aid, body={"confirm": True}))))[0] == 200)
    check("its target rows are gone too", await db.fetchval("SELECT COUNT(*) FROM announcement_targets WHERE announcement_id=?", (aid,)) == 0)
    check("other announcements' targets untouched", await db.fetchval("SELECT COUNT(*) FROM announcement_targets WHERE announcement_id=?", (pid,)) == 3)
    rows = await db.fetchall("SELECT * FROM mod_audit WHERE action='announcement_change' ORDER BY id")
    check("audit records channel_ids", any('"channel_ids"' in (r["new_state"] or "") and '"50"' in (r["new_state"] or "") for r in rows))
    check("audit never stores the announcement text", all("Hello" not in (r["new_state"] or "") + (r["previous_state"] or "") for r in rows))
    check("schema is additive (CREATE TABLE IF NOT EXISTS, idempotent)", "CREATE TABLE IF NOT EXISTS announcement_targets" in open(os.path.join(os.path.dirname(__file__), "..", "database", "schema.sql")).read())
    print(f"\n{passed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
asyncio.run(main())

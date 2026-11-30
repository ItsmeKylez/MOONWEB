"""Moderation V2 / import of old join history from a join-log channel. Discord/aiohttp FAKED, SQLite real.
Run:  python tests/test_joinimport.py"""
import asyncio, json, os, sys, tempfile, time
from datetime import datetime, timezone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from modfakes import *  # noqa
from stubs import STUB_DISCORD
import discord
from database import Database
from utils import joinimport as ji, modauditlog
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

BOT = 5000
class Fld:
    def __init__(s, n, v): s.name, s.value = n, v
class Auth:
    def __init__(s, name): s.name = name
class Emb:
    def __init__(s, title, author, fields): s.title, s.author, s.fields, s.timestamp = title, Auth(author) if author else None, [Fld(*f) for f in fields], None
class Msg:
    def __init__(s, mid, ts, embed=None, author=BOT, embeds=None):
        s.id, s.created_at, s.author = mid, datetime.fromtimestamp(ts, timezone.utc), Obj(author)
        s.embeds = embeds if embeds is not None else ([embed] if embed else [])
def join(mid, uid, ts, fields=(), title="Miembro nuevo", author=BOT, name="user"):
    return Msg(mid, ts, Emb(title, f"{name} ({uid})", list(fields)), author=author)
class ImpPerms:
    def __init__(s, view=True, hist=True): s.view_channel, s.read_message_history = view, hist
class LogChan:
    def __init__(s, i, name, msgs, perms=None, boom=None):
        s.id, s.name, s._m, s._p, s.boom = i, name, msgs, perms or ImpPerms(), boom
    def permissions_for(s, me): return s._p
    async def history(s, limit=100, oldest_first=False):
        if s.boom: raise s.boom("no")
        for m in sorted(s._m, key=lambda x: x.created_at, reverse=not oldest_first)[:limit]: yield m

NOW = int(time.time()); D = 86400
USED = ("Invitacion usada", "`abc123` de <@300> (`inviter` · `300`)")
UNSURE = ("Invitacion (no concluyente)", "ambiguous: `aa`, `bb`")
LIKELY1 = ("Invitacion (no concluyente)", "likely: `zz9`")

async def main():
    db = Database(os.path.join(tempfile.mkdtemp(), "t.db")); await db.connect()
    g = Guild(); bot = Bot(db, g); bot.user = Obj(BOT); api = ModApi(Dash(bot), srv.ApiError)
    g.add(100, "boss", [g.r_admin])
    msgs = [
        join(1, 201, NOW - 10 * D, [USED]),
        join(2, 202, NOW - 9 * D, [UNSURE]),
        join(3, 203, NOW - 8 * D, []),
        join(4, 204, NOW - 7 * D, [LIKELY1]),
        join(5, 205, NOW - 6 * D, [("Bot añadido por", "<@1>")]),                 # bot join: skipped
        join(6, 206, NOW - 5 * D, [USED], title="Entrada"),                       # not a join title
        join(7, 207, NOW - 4 * D, [USED], author=777),                            # NOT posted by the bot: forged
        Msg(8, NOW - 3 * D, embeds=[]),                                           # plain message
        Msg(9, NOW - 3 * D, Emb("Miembro nuevo", "no id here", [USED])),          # author without id
        join(10, 201, NOW - 10 * D + 30, [USED]),                                 # same member, 30 s later: duplicate
        join(11, 208, NOW - 2 * D, [("Cuenta creada", "x"), ("Invitacion usada", "`weird code with spaces` de x")]),   # unparseable code -> unknown
    ]
    ch = LogChan(900, "join-log", msgs)
    g.get_channel = lambda i: {900: ch}.get(i)
    R = lambda tier, body=None, **k: Req(g, tier, body=body, **k)

    print("parse")
    e = ji.parse_message(msgs[0], BOT)
    check("named invite -> likely (never exact), code + inviter", e and e["confidence"] == "likely" and e["code"] == "abc123" and e["inviter_id"] == 300 and e["user_id"] == 201)
    check("reason says it came from the old log", "old join log" in e["reason"])
    e = ji.parse_message(msgs[1], BOT)
    check("not conclusive -> ambiguous with candidates, no code", e["confidence"] == "ambiguous" and e["candidates"] == ["aa", "bb"] and e["code"] is None)
    e = ji.parse_message(msgs[2], BOT)
    check("no invite field -> unknown (join still known)", e["confidence"] == "unknown" and e["code"] is None)
    e = ji.parse_message(msgs[3], BOT)
    check("'likely' with one candidate keeps that code", e["confidence"] == "likely" and e["code"] == "zz9")
    check("bot-add join skipped", ji.parse_message(msgs[4], BOT) is None)
    check("other title skipped", ji.parse_message(msgs[5], BOT) is None)
    check("embed from someone else is ignored (can't forge history)", ji.parse_message(msgs[6], BOT) is None)
    check("message without embed / author id skipped", ji.parse_message(msgs[7], BOT) is None and ji.parse_message(msgs[8], BOT) is None)
    e = ji.parse_message(msgs[10], BOT)
    check("garbage in the invite field -> unknown, nothing invented", e["confidence"] == "unknown" and e["code"] is None and e["inviter_id"] is None)
    check("limit validation", ji.clamp_limit(None) == ji.DEFAULT_LIMIT and ji.clamp_limit(0) is None and ji.clamp_limit(True) is None and ji.clamp_limit("5") is None and ji.clamp_limit(ji.MAX_LIMIT + 1) is None and ji.clamp_limit(50) == 50)

    print("scan + plan")
    s = await ji.scan(ch, BOT, 3)
    check("scan respects limit and flags it", s["scanned"] == 3 and s["reached_limit"])
    s = await ji.scan(ch, BOT, 5000)
    check("scan reads everything, not flagged", s["scanned"] == len(msgs) and not s["reached_limit"] and len(s["entries"]) == 6)
    await db.execute("INSERT INTO member_invites (guild_id,user_id,joined_at,confidence) VALUES (1,203,?,'exact')", (NOW - 8 * D + 120,))
    p = await ji.plan(db, 1, s)
    check("member already recorded within 10 min is skipped", p["skipped_existing"] == 1 and all(i["user_id"] != 203 for i in p["items"]))
    check("same member twice in 10 min counted once", p["skipped_duplicate"] == 1 and sum(1 for i in p["items"] if i["user_id"] == 201) == 1)
    check("importable count + confidence breakdown", p["importable"] == 4 and p["by_confidence"] == {"likely": 2, "ambiguous": 1, "unknown": 1}, str(p["by_confidence"]))
    check("oldest first", [i["joined_at"] for i in p["items"]] == sorted(i["joined_at"] for i in p["items"]))
    before = await db.fetchval("SELECT COUNT(*) FROM member_invites", (), 0)
    check("plan writes nothing", before == 1)

    print("apply")
    n = await ji.apply(db, 1, p, 900)
    check("rows written", n == 4 and await db.fetchval("SELECT COUNT(*) FROM member_invites", (), 0) == 5)
    r = await db.fetchone("SELECT * FROM member_invites WHERE user_id=202")
    check("candidates stored as JSON", json.loads(r["candidates"]) == ["aa", "bb"] and r["confidence"] == "ambiguous")
    ev = await db.fetchall("SELECT * FROM member_events WHERE kind='join' ORDER BY user_id")
    check("one join event per import with imported flag + channel", len(ev) == 4 and all(json.loads(x["data"]).get("imported") for x in ev) and ev[0]["channel_id"] == 900 and ev[0]["created_at"] == p["items"][0]["joined_at"])
    s2 = await ji.scan(ch, BOT, 5000); p2 = await ji.plan(db, 1, s2)
    check("running it again imports nothing new", p2["importable"] == 0 and p2["skipped_existing"] >= 4)

    print("api: permissions")
    body = {"channel_id": "900"}
    for t in ("readonly", "trial", "moderator", "senior"):
        st, _ = await call(api.joinimport_preview(R(t, body)))
        check(f"{t} refused (403)", st == 403)
    st, _ = await call(api.joinimport_run(R("moderator", {**body, "confirm": True, "confirm_count": 1})))
    check("moderator can't run it either", st == 403)

    print("api: channel validation")
    for b, why in (({}, "no channel"), ({"channel_id": "abc"}, "non-numeric"), ({"channel_id": "1" * 30}, "too long"), ({"channel_id": "999"}, "unknown channel")):
        st, d = await call(api.joinimport_preview(R("admin", b)))
        check(f"{why} -> 400", st == 400 and d["error"])
    ch.boom = None
    class VoiceChan:
        id, name = 901, "voiceish"
        def permissions_for(self, me): return ImpPerms()
    chv = VoiceChan()
    g.get_channel = lambda i: {900: ch, 901: chv, 902: LogChan(902, "locked", [], ImpPerms(hist=False)), 903: LogChan(903, "denied", msgs, boom=discord.Forbidden), 904: LogChan(904, "flaky", msgs, boom=discord.HTTPException)}.get(i)
    st, d = await call(api.joinimport_preview(R("admin", {"channel_id": "901"})))
    check("channel without history (voice/category) -> 400", st == 400)
    st, d = await call(api.joinimport_preview(R("admin", {"channel_id": "902"})))
    check("missing Read Message History named in the error", st == 400 and "Read Message History" in d["error"])
    st, d = await call(api.joinimport_preview(R("admin", {"channel_id": "903"})))
    check("Discord Forbidden -> readable 400", st == 400 and "refused" in d["error"])
    st, d = await call(api.joinimport_preview(R("admin", {"channel_id": "904"})))
    check("Discord outage -> 502", st == 502)
    st, d = await call(api.joinimport_preview(R("admin", {"channel_id": "900", "limit": 0})))
    check("bad limit -> 400", st == 400)

    print("api: preview + run (fresh db state)")
    await db.execute("DELETE FROM member_invites"); await db.execute("DELETE FROM member_events")
    g.get_channel = lambda i: {900: ch}.get(i)
    st, d = await call(api.joinimport_preview(R("admin", body)))
    check("preview ok: counts, channel name, ids as strings", st == 200 and d["importable"] == 5 and d["channel"] == {"id": "900", "name": "join-log"} and d["sample"][0]["user_id"] == "201" and "items" not in d, str(d)[:200])
    check("preview wrote nothing", await db.fetchval("SELECT COUNT(*) FROM member_invites", (), 0) == 0 and await db.fetchval("SELECT COUNT(*) FROM mod_audit", (), 0) == 0)
    st, d2 = await call(api.joinimport_run(R("admin", {**body, "confirm_count": 5})))
    check("run needs confirm:true", st == 400)
    st, d2 = await call(api.joinimport_run(R("admin", {**body, "confirm": True})))
    check("run needs confirm_count", st == 400)
    st, d2 = await call(api.joinimport_run(R("admin", {**body, "confirm": True, "confirm_count": True})))
    check("confirm_count must be a number", st == 400)
    st, d2 = await call(api.joinimport_run(R("admin", {**body, "confirm": True, "confirm_count": 99})))
    check("stale count -> 409, nothing written", st == 409 and await db.fetchval("SELECT COUNT(*) FROM member_invites", (), 0) == 0)
    st, d2 = await call(api.joinimport_run(R("admin", {**body, "confirm": True, "confirm_count": 5})))
    check("run imports", st == 200 and d2["imported"] == 5 and await db.fetchval("SELECT COUNT(*) FROM member_invites", (), 0) == 5, str(d2))
    a = await db.fetchone("SELECT * FROM mod_audit WHERE action='join_import'")
    check("one audit entry with channel + counts", a and "join-log" in a["reason"] and json.loads(a["new_value"])["imported"] == 5 if a and "new_value" in a.keys() else bool(a))
    st, d2 = await call(api.joinimport_run(R("admin", {**body, "confirm": True, "confirm_count": 5})))
    check("second run -> 409 nothing new", st == 409)

    print("api: profile shows it")
    st, d = await call(api.member(Req(g, "admin", match={"uid": "202"})))
    txt = json.dumps(d, default=str)
    check("member profile carries the imported invite (ambiguous + reason)", st == 200 and "ambiguous" in txt and "old join log" in txt, txt[:200])
    st, d = await call(api.member(Req(g, "admin", match={"uid": "201"})))
    txt = json.dumps(d, default=str)
    check("named invite imported as likely with inviter id", st == 200 and "abc123" in txt and "likely" in txt and "300" in txt)
    check("join shows in the timeline as a join event", '"join"' in txt)
    check("audit action registered", "join_import" in modauditlog.ACTIONS)

    print(f"\n{passed} ok, {failed} failed" + ("  [stubs]" if STUB_DISCORD else ""))
    sys.exit(1 if failed else 0)
asyncio.run(main())

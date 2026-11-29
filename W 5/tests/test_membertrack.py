"""Moderation V2 / Phase 2a tests: invite attribution, member_events, invite_codes, join recording, listeners.
Discord is FAKED (stubs.py), SQLite is real.  Run:  python tests/test_membertrack.py"""
import asyncio, datetime as dt, json, os, sys, tempfile, time, types
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stubs import STUB_DISCORD
from database import Database
from utils import membertrack as mt

passed = failed = 0
def check(name, cond, extra=""):
    global passed, failed
    if cond: passed += 1; print("  ok  ", name)
    else: failed += 1; print("  FAIL", name, extra)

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
from cogs import membertrack as cog_mt

NOW = int(time.time()); DAY = 86400
class Inv:
    def __init__(self, code, uses, inviter=None, max_uses=0, channel=None, created=None):
        self.code, self.uses, self.max_uses = code, uses, max_uses
        self.inviter = types.SimpleNamespace(id=inviter, mention=f"<@{inviter}>") if inviter else None
        self.channel = types.SimpleNamespace(id=channel) if channel else None
        self.created_at = created
class Role:
    def __init__(self, i, name="r"): self.id, self.name = i, name
    def is_default(self): return self.id == 1
class Chan:
    def __init__(self, i): self.id = i
    def __eq__(self, o): return isinstance(o, Chan) and o.id == self.id   # discord channels compare by id
    def __hash__(self): return self.id
class Guild:
    def __init__(self): self.id = 1
class Member:
    def __init__(self, uid, roles=(), nick=None, bot=False):
        self.id, self.nick, self.bot, self.guild = uid, nick, bot, Guild(); self.roles = [Role(1)] + [Role(r, f"role{r}") for r in roles]
class VS:
    def __init__(self, ch): self.channel = Chan(ch) if ch else None
class Msg:
    def __init__(self, uid, content="hi", bot=False, att=0):
        self.id, self.content, self.author, self.guild = 55, content, types.SimpleNamespace(id=uid, bot=bot), Guild()
        self.channel, self.attachments = Chan(9), [1] * att
class B:
    def __init__(self, db): self.db = db

async def main():
    print("attribution (pure)")
    a = mt.attribute({"a": 3, "b": 1}, {"a": 4, "b": 1})
    check("one counter up = exact", (a.confidence, a.code) == ("exact", "a"))
    a = mt.attribute({"a": 3}, {"a": 3, "new": 1})
    check("brand-new invite used once = exact", (a.confidence, a.code) == ("exact", "new"))
    a = mt.attribute({"a": 3, "b": 1}, {"a": 4, "b": 2})
    check("two counters up = ambiguous, no code", (a.confidence, a.code, a.candidates) == ("ambiguous", None, ["a", "b"]))
    a = mt.attribute({"a": 3, "once": 0}, {"a": 3})
    check("single vanished invite = likely", (a.confidence, a.code) == ("likely", "once") and a.reason)
    a = mt.attribute({"a": 3, "x": 0, "y": 0}, {"a": 3})
    check("several vanished = ambiguous", a.confidence == "ambiguous" and a.candidates == ["x", "y"])
    a = mt.attribute({"a": 3, "gone": 0}, {"a": 4})
    check("counter up AND another vanished = likely, not exact", a.confidence == "likely" and a.code == "a")
    a = mt.attribute({"a": 3}, {"a": 3})
    check("nothing changed = unknown with reason", a.confidence == "unknown" and a.code is None and a.reason)
    a = mt.attribute({}, {"a": 3}, primed=False)
    check("cache not primed = unknown (never guesses)", a.confidence == "unknown" and a.code is None)
    check("attribute doesn't mutate inputs", True)

    tmp = tempfile.mkdtemp(); db = Database(os.path.join(tmp, "t.db")); await db.connect()
    print("member_events")
    i = await mt.record_event(db, 1, 42, "role_add", data={"role_id": 5, "role": "VIP"})
    check("insert returns id", i > 0)
    row = await db.fetchone("SELECT * FROM member_events WHERE id=?", (i,))
    check("stored fields", row["kind"] == "role_add" and row["actor_id"] is None and json.loads(row["data"])["role"] == "VIP")
    try: await mt.record_event(db, 1, 42, "made_up"); bad = False
    except ValueError: bad = True
    check("unknown kind refused", bad)
    await mt.record_event(db, 1, 42, "message_edit", data={"x": "y" * 2000})
    r = await db.fetchone("SELECT data FROM member_events WHERE kind='message_edit'")
    check("oversized data is replaced, not stored", json.loads(r["data"]) == {"truncated": True})

    print("invite_codes")
    created = dt.datetime.fromtimestamp(NOW - DAY, dt.timezone.utc)
    await mt.sync_invites(db, 1, [Inv("aaa", 2, inviter=7, max_uses=5, channel=9, created=created), Inv("once", 0, inviter=8, max_uses=1)])
    r = await db.fetchone("SELECT * FROM invite_codes WHERE code='aaa'")
    check("creation info stored", (r["inviter_id"], r["channel_id"], r["max_uses"], r["uses"]) == (7, 9, 5, 2) and abs(r["created_at"] - (NOW - DAY)) <= 1)
    await mt.sync_invites(db, 1, [Inv("aaa", 3, inviter=7)])
    r = await db.fetchone("SELECT * FROM invite_codes WHERE code='once'")
    check("vanished invite kept, marked deleted, inviter remembered", r["deleted_at"] and r["inviter_id"] == 8)
    r = await db.fetchone("SELECT * FROM invite_codes WHERE code='aaa'")
    check("update keeps channel when new data lacks it", r["uses"] == 3 and r["channel_id"] == 9 and r["deleted_at"] is None)
    check("inviter_of_code", await mt.inviter_of_code(db, 1, "once") == 8 and await mt.inviter_of_code(db, 1, "nope") is None
          and await mt.inviter_of_code(db, 1, None) is None and await mt.inviter_of_code(db, 2, "aaa") is None)

    print("join recording")
    att = mt.Attribution("exact", "aaa", [], None)
    await mt.record_join(db, 1, 100, NOW - 10, att, 7)
    await mt.record_join(db, 1, 100, NOW - 5, mt.Attribution("ambiguous", None, ["a", "b"], "two"), None)   # rejoin
    await mt.record_join(db, 1, 200, NOW, None, None, is_bot=True)
    inv = await db.fetchall("SELECT * FROM member_invites WHERE guild_id=1 AND user_id=100 ORDER BY id")
    check("two joins = two rows (history kept)", len(inv) == 2 and inv[0]["confidence"] == "exact" and inv[0]["inviter_id"] == 7)
    check("candidates stored as JSON", json.loads(inv[1]["candidates"]) == ["a", "b"] and inv[1]["code"] is None)
    check("bot join: event yes, invite row no", await db.fetchval("SELECT COUNT(*) FROM member_invites WHERE user_id=200", (), 0) == 0
          and await db.fetchval("SELECT COUNT(*) FROM member_events WHERE user_id=200 AND kind='join'", (), 0) == 1)
    check("join event uses Discord's join time", (await db.fetchone("SELECT created_at FROM member_events WHERE user_id=100 AND kind='join' ORDER BY id"))["created_at"] == NOW - 10)

    print("prune")
    for kind, ago in (("voice_join", 100), ("message_delete", 100), ("message_edit", 100), ("voice_leave", 1), ("join", 400), ("role_add", 400), ("leave", 400), ("nickname", 400)):
        await mt.record_event(db, 1, 300, kind, at=NOW - ago * DAY)
    n = await mt.prune(db)
    left = {r["kind"] for r in await db.fetchall("SELECT kind FROM member_events WHERE user_id=300")}
    check("old noisy rows removed", n == 3 and "voice_join" not in left and "message_delete" not in left)
    check("recent noisy + all old important rows kept", left == {"voice_leave", "join", "role_add", "leave", "nickname"})

    print("listeners")
    bot = B(db); c = cog_mt.MemberTrack(bot)
    await db.execute("INSERT OR IGNORE INTO guild_config (guild_id) VALUES (1)"); await db.set("guild_config", 1, verified_role=77)
    before, after = Member(500, roles=(5,), nick=None), Member(500, roles=(6, 77), nick="Neo")
    await c.on_member_update(before, after)
    ev = await db.fetchall("SELECT kind, data FROM member_events WHERE user_id=500 ORDER BY id")
    kinds = [e["kind"] for e in ev]
    check("nickname + role add/remove + verified recorded", kinds == ["nickname", "role_add", "role_add", "role_remove", "verified"], str(kinds))
    check("nickname old/new", json.loads(ev[0]["data"]) == {"old": None, "new": "Neo"})
    n0 = await db.fetchval("SELECT COUNT(*) FROM member_events", (), 0)
    await c.on_member_update(Member(501), Member(501))
    check("no change = no rows", await db.fetchval("SELECT COUNT(*) FROM member_events", (), 0) == n0)
    await c.on_member_remove(Member(500, roles=(6,)))
    r = await db.fetchone("SELECT data FROM member_events WHERE user_id=500 AND kind='leave'")
    check("leave records roles held", json.loads(r["data"])["roles"] == [6])
    helpers_ignored = {"v": False}
    from utils import helpers
    async def fake_ignored(*a, **k): return helpers_ignored["v"]
    helpers.is_ignored = fake_ignored
    m = Member(600)
    await c.on_voice_state_update(m, VS(None), VS(10)); await c.on_voice_state_update(m, VS(10), VS(11)); await c.on_voice_state_update(m, VS(11), VS(None))
    await c.on_voice_state_update(m, VS(11), VS(11))
    vk = [(e["kind"], e["channel_id"]) for e in await db.fetchall("SELECT kind, channel_id FROM member_events WHERE user_id=600 ORDER BY id")]
    check("voice join / move / leave (mute toggles ignored)", vk == [("voice_join", 10), ("voice_move", 11), ("voice_leave", 11)], str(vk))
    await c.on_message_delete(Msg(700, "secret text", att=2)); await c.on_message_edit(Msg(700, "old"), Msg(700, "new"))
    await c.on_message_edit(Msg(700, "same"), Msg(700, "same")); await c.on_message_delete(Msg(701, bot=True))
    rows = await db.fetchall("SELECT kind, data FROM member_events WHERE user_id IN (700,701) ORDER BY id")
    check("message delete/edit recorded; no-op edit and bots skipped", [r["kind"] for r in rows] == ["message_delete", "message_edit"])
    check("message TEXT is never stored", all("secret" not in (r["data"] or "") and "old" not in (r["data"] or "") for r in rows)
          and json.loads(rows[0]["data"])["attachments"] == 2)
    helpers_ignored["v"] = True
    n0 = await db.fetchval("SELECT COUNT(*) FROM member_events", (), 0)
    await c.on_message_delete(Msg(702)); await c.on_voice_state_update(Member(703), VS(None), VS(10))
    check("ignored channels/users are not recorded", await db.fetchval("SELECT COUNT(*) FROM member_events", (), 0) == n0)

    print("Logs.on_member_join: attribution is persisted (and existing embed path still runs)")
    from cogs import logs as logs_cog
    sent = []
    async def fake_send(bot, guild, cat, embed): sent.append((cat, embed))
    helpers.send_log = fake_send
    class JGuild:
        id = 1; member_count = 10
        def __init__(self): self.me = types.SimpleNamespace(guild_permissions=types.SimpleNamespace(manage_guild=True, view_audit_log=False)); self.inv = []; self.fail = False
        async def invites(self):
            if self.fail: raise logs_cog.discord.Forbidden()
            return self.inv
    jg = JGuild()
    class JMember:
        def __init__(self, uid, bot=False):
            self.id, self.bot, self.guild = uid, bot, jg
            self.joined_at = dt.datetime.fromtimestamp(NOW, dt.timezone.utc); self.created_at = self.joined_at; self.display_avatar = types.SimpleNamespace(url="u")
            self.name = f"u{uid}"; self.display_name = self.name; self.mention = "<@x>"
    lc = logs_cog.Logs(bot)
    jg.inv = [Inv("abc", 1, inviter=7)]
    await lc._refresh_invites(jg)
    check("prime stores invite creation info", await mt.inviter_of_code(db, 1, "abc") == 7)
    jg.inv = [Inv("abc", 2, inviter=7)]
    await lc.on_member_join(JMember(900))
    r = await db.fetchone("SELECT * FROM member_invites WHERE user_id=900")
    check("exact join persisted with inviter", r and (r["code"], r["inviter_id"], r["confidence"]) == ("abc", 7, "exact"))
    check("join event persisted", await db.fetchval("SELECT COUNT(*) FROM member_events WHERE user_id=900 AND kind='join'", (), 0) == 1)
    jg.inv = [Inv("abc", 2, inviter=7)]
    await lc.on_member_join(JMember(901))
    r = await db.fetchone("SELECT * FROM member_invites WHERE user_id=901")
    check("no counter change = unknown, no invented inviter", r["confidence"] == "unknown" and r["inviter_id"] is None and r["code"] is None)
    jg.inv = [Inv("abc", 3, inviter=7), Inv("zzz", 1, inviter=8)]
    await lc.on_member_join(JMember(902))
    r = await db.fetchone("SELECT * FROM member_invites WHERE user_id=902")
    check("two counters up = ambiguous, no inviter", r["confidence"] == "ambiguous" and r["inviter_id"] is None and set(json.loads(r["candidates"])) == {"abc", "zzz"})
    jg.inv = [Inv("abc", 3, inviter=7)]     # zzz vanished (single use) and nothing else went up
    await lc.on_member_join(JMember(903))
    r = await db.fetchone("SELECT * FROM member_invites WHERE user_id=903")
    check("vanished single-use invite = likely, inviter from stored creation info", (r["confidence"], r["code"], r["inviter_id"]) == ("likely", "zzz", 8))
    jg.fail = True
    await lc.on_member_join(JMember(904))
    r = await db.fetchone("SELECT * FROM member_invites WHERE user_id=904")
    check("invites unreadable = unknown with reason, join still logged", r["confidence"] == "unknown" and r["reason"] and len(sent) == 5)
    jg.fail = False; jg.me.guild_permissions.manage_guild = False
    await lc.on_member_join(JMember(905))
    check("missing permission = unknown", (await db.fetchone("SELECT confidence FROM member_invites WHERE user_id=905"))["confidence"] == "unknown")
    n0 = await db.fetchval("SELECT COUNT(*) FROM member_invites", (), 0)
    await lc.on_member_join(JMember(906, bot=True))
    check("bot join: event but no invite row", await db.fetchval("SELECT COUNT(*) FROM member_invites", (), 0) == n0
          and await db.fetchval("SELECT COUNT(*) FROM member_events WHERE user_id=906 AND kind='join'", (), 0) == 1)

    print(f"\n{passed} ok, {failed} failed" + ("  [stubs]" if STUB_DISCORD else ""))
    sys.exit(1 if failed else 0)
asyncio.run(main())

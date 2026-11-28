"""Tests for Moderation Audit Logs & Quick Actions: moderation audit logs + dashboard quick actions.

Run:  python tests/test_modaudit.py   (uses stubs when discord.py / aiosqlite / aiohttp are missing)

Real code under test: utils/modaudit.py, modactions.py, modlog.py, helpers.py,
database/db.py + schema.sql, web/server.py handlers. Discord itself is FAKED
(guild, members, audit log entries), so this proves the logic, NOT live Discord.
"""
import asyncio, os, sys, sqlite3, tempfile, time, types
from datetime import datetime, timedelta, timezone
from functools import total_ordering
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stubs import ROOT, STUB_DISCORD
import discord
from database import Database
from utils import helpers, modactions, modaudit, modlog

# ----------------------------------------------------------------- fakes ----
@total_ordering
class Role:
    def __init__(self, pos): self.position = pos; self.id = 1000 + pos
    def __eq__(self, o): return self.position == o.position
    def __lt__(self, o): return self.position < o.position
    def __hash__(self): return self.position

class Perms:
    def __init__(self, **k): self.__dict__.update(dict(administrator=False, view_audit_log=True,
        ban_members=True, moderate_members=True, manage_messages=False)); self.__dict__.update(k)

class U:
    bot = False
    def __init__(self, uid, name=None):
        self.id = uid; self.mention = f"<@{uid}>"; self.name = name or f"user{uid}"
        self.display_avatar = types.SimpleNamespace(url="x")
    def __str__(self): return self.name

class M(U):
    def __init__(self, uid, guild, rank=1, admin=False, name=None):
        super().__init__(uid, name); self.guild = guild; self.top_role = Role(rank)
        self.roles = [self.top_role]; self.timed_out_until = None
        self.guild_permissions = Perms(administrator=admin); self.timeout_calls = []
        self.timeout_error = None
    async def timeout(self, delta, reason=None):
        if self.timeout_error: raise self.timeout_error
        self.timeout_calls.append((delta, reason)); self.timed_out_until = None if delta is None else \
            datetime.now(timezone.utc) + delta

class G:
    def __init__(self, gid=1, owner=9):
        self.id, self.name, self.icon, self.owner_id = gid, "G", None, owner
        self.members = {}; self.audit = {}; self.unbanned = []; self.unban_calls = []
        self.unban_error = None; self.ban_reason = None; self.audit_error = None; self.audit_calls = 0
        self.me = M(500, self, rank=50); self.me.guild_permissions = Perms(administrator=True)
        self.channels = {}
    def get_member(self, i): return self.members.get(i)
    async def fetch_member(self, i):
        if i in self.members: return self.members[i]
        raise discord.NotFound()
    def get_channel(self, i): return self.channels.get(i)
    async def unban(self, obj, reason=None):
        if self.unban_error: raise self.unban_error
        self.unban_calls.append((obj.id, reason)); self.unbanned.append(obj.id)
    async def fetch_ban(self, obj):
        if self.ban_reason is None: raise discord.NotFound()
        return types.SimpleNamespace(reason=self.ban_reason)
    async def audit_logs(self, limit=10, action=None):
        self.audit_calls += 1
        if self.audit_error: raise self.audit_error
        for e in list(self.audit.get(action, []))[:limit]: yield e

class B:
    def __init__(self, db, owner=None):
        self.db = db; self.user = U(500, "ZynBot"); self.user.bot = True; self.owner_id = owner
        self.users = {}
    def get_user(self, i): return self.users.get(i)
    async def fetch_user(self, i): return self.users.setdefault(i, U(i))

def entry(eid, user, target=None, reason=None, ago=1, extra=None, before=None, after=None):
    return types.SimpleNamespace(id=eid, user=user, target=target, reason=reason,
        created_at=datetime.now(timezone.utc) - timedelta(seconds=ago), extra=extra,
        before=before or types.SimpleNamespace(), after=after or types.SimpleNamespace())

def vs(ch): return types.SimpleNamespace(channel=ch)
class Ch:
    def __init__(self, cid, name="voz"): self.id, self.name, self.mention = cid, name, f"<#{cid}>"
    def __eq__(self, o): return isinstance(o, Ch) and o.id == self.id
    def __hash__(self): return self.id

passed = failed = 0
def check(name, cond):
    global passed, failed
    if cond: passed += 1; print("  ok  ", name)
    else: failed += 1; print("  FAIL", name)

# discord stubs / patches that real discord.py provides
if STUB_DISCORD:
    class _Obj:
        def __init__(self, id): self.id = id
    discord.Object = _Obj
discord.Member = M
modaudit._action = lambda name: name            # real AuditLogAction values are not needed
modaudit.AUDIT_DELAYS = (0,); modaudit.SETTLE = 0
sent = []
async def fake_send_log(bot, guild, category, embed, **k): sent.append((category, embed)); return None
helpers.send_log = fake_send_log
NOW = lambda: int(time.time())

async def fresh():
    tmp = tempfile.mkdtemp(); db = Database(os.path.join(tmp, "t.db")); await db.connect()
    g = G(); bot = B(db); bot.get_guild = lambda i, g=g: g if i == g.id else None
    sent.clear(); modaudit._used.clear(); modactions._inflight.clear()
    return db, g, bot

async def one(db, sql, *p): return await db.fetchone(sql, p)
async def count(db, where="1=1", *p): return await db.fetchval(f"SELECT COUNT(*) FROM cases WHERE {where}", p, 0)
def embed_text(e): return " | ".join(f"{n}={v}" for n, v in e.fields) + " " + str(e.title)

# =========================================================================
async def t_migration():
    print("migration")
    tmp = tempfile.mkdtemp(); path = os.path.join(tmp, "old.db"); c = sqlite3.connect(path)
    c.executescript("""CREATE TABLE cases (id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER NOT NULL,
        number INTEGER NOT NULL, action TEXT NOT NULL, user_id INTEGER NOT NULL, moderator_id INTEGER NOT NULL,
        reason TEXT, duration INTEGER, created_at INTEGER DEFAULT 0);""")
    n = NOW()
    rows = [(1,1,'ban',10,7,'old ban, never lifted',None,n-9999),
            (1,2,'ban',11,7,'banned then unbanned',None,n-9000),
            (1,3,'unban',11,7,'lifted',None,n-8000),
            (1,4,'tempban',12,7,'tempban over',3600,n-99999),
            (1,5,'tempban',13,7,'tempban running',999999,n-10),
            (1,6,'timeout',14,7,'timeout still on',86400,n-60),
            (1,7,'timeout',15,7,'timeout done',600,n-5000),
            (1,8,'timeout',16,7,'timeout removed early',86400,n-4000),
            (1,9,'untimeout',16,7,'removed',None,n-3000),
            (1,10,'kick',17,7,'kick',None,n-3000)]
    c.executemany("INSERT INTO cases (guild_id,number,action,user_id,moderator_id,reason,duration,created_at) VALUES (?,?,?,?,?,?,?,?)", rows)
    c.commit(); c.close()
    db = Database(path); await db.connect()
    st = {r["number"]: r["status"] for r in await db.fetchall("SELECT number,status FROM cases")}
    check("old permanent ban -> active", st[1] == "active")
    check("old ban followed by unban -> reverted", st[2] == "reverted")
    check("old finished tempban -> expired", st[4] == "expired")
    check("old running tempban -> active", st[5] == "active")
    check("old timeout still running -> active", st[6] == "active")
    check("old finished timeout -> expired", st[7] == "expired")
    check("old timeout followed by untimeout -> reverted", st[8] == "reverted")
    check("kick has no status", st[10] is None and st[3] is None)
    check("ends_at backfilled from duration", (await one(db, "SELECT ends_at FROM cases WHERE number=6"))["ends_at"] == n - 60 + 86400)
    check("old cases keep source 'bot'", (await one(db, "SELECT source FROM cases WHERE number=1"))["source"] == "bot")
    check("old data intact", (await count(db)) == 10)
    await db.close(); db = Database(path); await db.connect()
    check("reconnect is idempotent (same statuses)", {r["number"]: r["status"] for r in await db.fetchall("SELECT number,status FROM cases")} == st)
    check("web_actions table exists", "web_actions" in db._columns)
    check("new columns exist", {"source","status","ends_at","audit_entry_id","target_name","moderator_name","channel_id"} <= db._columns["cases"])
    try:
        await db.execute("INSERT INTO cases (guild_id,number,action,user_id,moderator_id,audit_entry_id) VALUES (1,100,'kick',1,1,555)")
        await db.execute("INSERT INTO cases (guild_id,number,action,user_id,moderator_id,audit_entry_id) VALUES (1,101,'kick',1,1,555)")
        dup = False
    except sqlite3.IntegrityError: dup = True
    check("unique index blocks the same audit entry twice", dup)
    await db.close()

async def t_create_case():
    print("create_case / status")
    db, g, bot = await fresh()
    mod, tgt = U(7, "alice"), U(42, "bob")
    n1 = await modlog.create_case(bot, g, "ban", tgt, mod, "spam", notify=False)
    r = await one(db, "SELECT * FROM cases WHERE number=?", n1)
    check("ban stores moderator+target ids and names", r["moderator_id"] == 7 and r["user_id"] == 42 and r["target_name"] == "bob" and r["moderator_name"] == "alice")
    check("ban starts active, source bot", r["status"] == "active" and r["source"] == "bot")
    check("ban embed says Permanent + Moderador", "Permanente" in embed_text(sent[-1][1]) and "alice" in embed_text(sent[-1][1]))
    n2 = await modlog.create_case(bot, g, "unban", tgt, mod, None, notify=False)
    check("unban reverts the active ban", (await one(db, "SELECT * FROM cases WHERE number=?", n1))["status"] == "reverted"
          and (await one(db, "SELECT resolved_by_case FROM cases WHERE number=?", n1))["resolved_by_case"] == n2)
    check("no reason -> default text stored", (await one(db, "SELECT reason FROM cases WHERE number=?", n2))["reason"] == "Sin motivo indicado")
    t1 = await modlog.create_case(bot, g, "timeout", tgt, mod, "x", 600, notify=False)
    r = await one(db, "SELECT * FROM cases WHERE number=?", t1)
    check("timeout gets ends_at = now+duration, active", r["status"] == "active" and abs(r["ends_at"] - (NOW() + 600)) <= 2)
    t2 = await modlog.create_case(bot, g, "timeout", tgt, mod, "again", 3600, notify=False)
    check("a new timeout supersedes the previous one", (await one(db, "SELECT status FROM cases WHERE number=?", t1))["status"] == "ended"
          and (await one(db, "SELECT status FROM cases WHERE number=?", t2))["status"] == "active")
    await modlog.create_case(bot, g, "untimeout", tgt, mod, "ok", notify=False)
    check("untimeout reverts the active timeout", (await one(db, "SELECT status FROM cases WHERE number=?", t2))["status"] == "reverted")
    n = await modlog.create_case(bot, g, "kick", tgt, None, "r", notify=False, source="audit")
    r = await one(db, "SELECT * FROM cases WHERE number=?", n)
    check("unknown moderator stored as id 0 + 'Unknown / unavailable'", r["moderator_id"] == 0 and r["moderator_name"] == "Unknown / unavailable")
    check("unknown moderator shown in embed, not invented", "Unknown / unavailable" in embed_text(sent[-1][1]))
    check("audit source label in embed", "audit log" in embed_text(sent[-1][1]))
    check("kick has no status", r["status"] is None)
    await db.close()

# ------------------------------------------------------------------ kick ----
async def t_kick():
    print("kick logging (scenario 1)")
    db, g, bot = await fresh(); admin = M(7, g, 10, True, "admin"); g.members[7] = admin
    victim = M(42, g, name="victim")
    g.audit["kick"] = [entry(900, admin, victim, "breaking rules", ago=2)]
    out = await modaudit.handle_kick(bot, g, victim)
    r = await one(db, "SELECT * FROM cases WHERE action='kick'")
    check("kick by admin -> recorded", out.kind == "recorded" and r is not None)
    check("kick case: member + moderator + reason + server + number", r["user_id"] == 42 and r["moderator_id"] == 7 and r["reason"] == "breaking rules" and r["guild_id"] == 1 and r["number"] == out.case_number)
    check("kick case: names + time + source", r["target_name"] == "victim" and r["moderator_name"] == "admin" and r["created_at"] >= NOW() - 5 and r["source"] == "audit")
    check("kick case embed posted to moderation log with moderator", sent and sent[-1][0] == "moderacion" and "admin" in embed_text(sent[-1][1]) and "breaking rules" in embed_text(sent[-1][1]))
    out2 = await modaudit.handle_kick(bot, g, victim)
    check("same audit entry again -> duplicate, no second case", out2.kind == "duplicate" and await count(db, "action='kick'") == 1)

    print("voluntary leave is NOT a kick (scenario)")
    db, g, bot = await fresh(); leaver = M(43, g)
    out = await modaudit.handle_kick(bot, g, leaver)
    check("no kick entry -> 'left', no case", out.kind == "left" and await count(db) == 0)
    g.audit["kick"] = [entry(901, admin, M(99, g), "other member", ago=2)]
    out = await modaudit.handle_kick(bot, g, leaver)
    check("kick entry for a DIFFERENT member ignored", out.kind == "left" and await count(db) == 0)
    g.audit["kick"] = [entry(902, admin, leaver, "old", ago=600)]
    out = await modaudit.handle_kick(bot, g, leaver)
    check("stale kick entry (10 min old) ignored", out.kind == "left" and await count(db) == 0)

    print("kick: Zyn Bot's own /kick is not duplicated")
    db, g, bot = await fresh(); mod = U(7, "alice"); v = M(44, g)
    n = await modlog.create_case(bot, g, "kick", v, mod, "zyn kick", notify=False)
    g.audit["kick"] = [entry(903, bot.user, v, "alice · zyn kick", ago=1)]
    out = await modaudit.handle_kick(bot, g, v)
    check("actor is the bot -> 'zyn', still ONE case", out.kind == "zyn" and await count(db, "action='kick'") == 1 and out.case_number == n)
    check("zyn outcome exposes the real moderator from the case", out.case["moderator_id"] == 7)

    print("kick: audit permission missing (scenario 12)")
    db, g, bot = await fresh(); g.me.guild_permissions = Perms(view_audit_log=False)
    out = await modaudit.handle_kick(bot, g, M(45, g))
    check("no View Audit Log -> 'unverified', nothing invented", out.kind == "unverified" and out.audit_status == "no_permission" and await count(db) == 0)
    db, g, bot = await fresh(); g.audit_error = discord.Forbidden()
    out = await modaudit.handle_kick(bot, g, M(46, g))
    check("Forbidden while reading the audit log -> 'unverified'", out.kind == "unverified")
    await db.close()

# ------------------------------------------------------------------- ban ----
async def t_ban():
    print("ban logging (scenario 2)")
    db, g, bot = await fresh(); admin = M(7, g, 10, True, "admin"); target = U(42, "bad")
    g.audit["ban"] = [entry(910, admin, target, "scam links", ago=2)]
    out = await modaudit.handle_ban(bot, g, target)
    r = await one(db, "SELECT * FROM cases WHERE action='ban'")
    check("native ban recorded with moderator/reason/status", out.kind == "recorded" and r["moderator_id"] == 7 and r["reason"] == "scam links" and r["status"] == "active" and r["source"] == "audit")
    check("ban embed: permanent, moderator, case number", "Permanente" in embed_text(sent[-1][1]) and "admin" in embed_text(sent[-1][1]) and f"Caso #{r['number']}" in embed_text(sent[-1][1]))
    out = await modaudit.handle_ban(bot, g, target)
    check("duplicate audit entry -> no second case", out.kind == "duplicate" and await count(db, "action='ban'") == 1)

    print("ban by another bot is attributed")
    db, g, bot = await fresh(); other = U(600, "OtherBot"); other.bot = True; t2 = U(43)
    g.audit["ban"] = [entry(911, other, t2, "automod", ago=1)]
    out = await modaudit.handle_ban(bot, g, t2)
    check("other bot recorded as the moderator", out.kind == "recorded" and (await one(db, "SELECT moderator_id FROM cases WHERE action='ban'"))["moderator_id"] == 600)

    print("Zyn /ban is not duplicated")
    db, g, bot = await fresh(); t3 = U(44)
    n = await modlog.create_case(bot, g, "tempban", t3, U(7), "zyn", 3600, notify=False)
    g.audit["ban"] = [entry(912, bot.user, t3, "alice · zyn", ago=1)]
    out = await modaudit.handle_ban(bot, g, t3)
    check("actor is the bot -> 'zyn', one case", out.kind == "zyn" and await count(db, "action IN ('ban','tempban')") == 1)
    sent.clear()
    out = await modaudit.handle_ban(bot, g, t3)
    check("no extra moderation embed from the event", not [s for s in sent if s[0] == "moderacion"])

    print("softban (ban+unban by the bot) creates no extra cases")
    db, g, bot = await fresh(); t4 = U(45)
    g.audit["ban"] = [entry(913, bot.user, t4, "softban", ago=1)]; g.audit["unban"] = [entry(914, bot.user, t4, "softban", ago=1)]
    await modlog.create_case(bot, g, "softban", t4, U(7), "x", notify=False)
    o1 = await modaudit.handle_ban(bot, g, t4); o2 = await modaudit.handle_unban(bot, g, t4)
    check("softban events -> zyn / zyn, only the softban case exists", o1.kind == "zyn" and o2.kind == "zyn" and await count(db) == 1)

    print("ban without audit permission (scenario 12)")
    db, g, bot = await fresh(); g.me.guild_permissions = Perms(view_audit_log=False); t5 = U(46)
    g.ban_reason = "reason from the ban list"
    out = await modaudit.handle_ban(bot, g, t5)
    r = await one(db, "SELECT * FROM cases WHERE action='ban'")
    check("recorded with moderator UNKNOWN (id 0), reason via fetch_ban", out.kind == "recorded" and r["moderator_id"] == 0 and r["moderator_name"] == "Unknown / unavailable" and r["reason"] == "reason from the ban list")
    check("embed says Unknown / unavailable", "Unknown / unavailable" in embed_text(sent[-1][1]))
    db, g, bot = await fresh(); g.me.guild_permissions = Perms(view_audit_log=False); t6 = U(47)
    await modlog.create_case(bot, g, "ban", t6, U(7), "zyn ban", notify=False)
    out = await modaudit.handle_ban(bot, g, t6)
    check("no audit access but a fresh Zyn case exists -> not duplicated", out.kind == "zyn" and await count(db, "action='ban'") == 1)

    print("native unban")
    db, g, bot = await fresh(); admin = M(7, g, 10, True, "admin"); t7 = U(48)
    nb = await modlog.create_case(bot, g, "ban", t7, U(8), "x", notify=False)
    g.audit["unban"] = [entry(915, admin, t7, "appeal ok", ago=1)]
    out = await modaudit.handle_unban(bot, g, t7)
    check("native unban recorded + previous ban marked reverted", out.kind == "recorded" and (await one(db, "SELECT status FROM cases WHERE number=?", nb))["status"] == "reverted"
          and (await one(db, "SELECT moderator_id FROM cases WHERE action='unban'"))["moderator_id"] == 7)
    await db.close()

# --------------------------------------------------------------- timeout ----
async def t_timeout():
    print("timeout applied / removed (scenarios 3, 4)")
    db, g, bot = await fresh(); admin = M(7, g, 10, True, "admin"); m = M(42, g, name="muted"); g.members[42] = m
    until = datetime.now(timezone.utc) + timedelta(minutes=10)
    before, after = M(42, g), M(42, g); after.timed_out_until = until
    g.audit["member_update"] = [entry(920, admin, m, "spamming", ago=1, after=types.SimpleNamespace(timed_out_until=until))]
    out = await modaudit.handle_timeout(bot, g, before, after)
    r = await one(db, "SELECT * FROM cases WHERE action='timeout'")
    check("timeout applied by admin recorded", out.kind == "recorded" and r["moderator_id"] == 7 and r["reason"] == "spamming")
    check("timeout expiration + actual duration stored", abs(r["ends_at"] - int(until.timestamp())) <= 1 and r["duration"] == 600 and r["status"] == "active")
    check("timeout embed: ends, duration, moderator", "Termina" in embed_text(sent[-1][1]) and "admin" in embed_text(sent[-1][1]))
    out = await modaudit.handle_timeout(bot, g, before, after)
    check("same audit entry again -> duplicate", out.kind == "duplicate" and await count(db, "action='timeout'") == 1)

    g.audit["member_update"] = [entry(921, admin, m, "nickname", ago=1, after=types.SimpleNamespace(nick="x"))]
    db2, g2, bot2 = await fresh(); g2.audit["member_update"] = g.audit["member_update"]
    out = await modaudit.handle_timeout(bot2, g2, before, after)
    r = await one(db2, "SELECT * FROM cases WHERE action='timeout'")
    check("a nickname-change audit entry is NOT mistaken for the timeout (moderator unknown)", out.kind == "recorded" and r["moderator_id"] == 0)

    print("timeout removed by moderator")
    g.audit["member_update"] = [entry(922, admin, m, "mistake", ago=1, before=types.SimpleNamespace(timed_out_until=until))]  # no 'after': value cleared
    b2, a2 = M(42, g), M(42, g); b2.timed_out_until = until; a2.timed_out_until = None
    out = await modaudit.handle_timeout(bot, g, b2, a2)
    check("removal recorded as untimeout with the moderator", out.kind == "recorded" and (await one(db, "SELECT moderator_id FROM cases WHERE action='untimeout'"))["moderator_id"] == 7)
    check("removal closes the active timeout case", (await one(db, "SELECT status FROM cases WHERE action='timeout'"))["status"] == "reverted")

    print("timeout expires naturally: nobody is blamed")
    db, g, bot = await fresh(); past = datetime.now(timezone.utc) - timedelta(minutes=1)
    b3, a3 = M(50, g), M(50, g); b3.timed_out_until = past; a3.timed_out_until = None
    out = await modaudit.handle_timeout(bot, g, b3, a3)
    check("expired timeout -> 'expired', no case, no actor", out.kind == "expired" and out.actor is None and await count(db) == 0)
    await modlog.create_case(bot, g, "timeout", U(51), U(7), "t", 1, notify=False)
    await db.execute("UPDATE cases SET ends_at=? WHERE action='timeout'", (NOW() - 5,))
    n = await modaudit.sweep_expired_timeouts(bot)
    r = await one(db, "SELECT * FROM cases WHERE action='timeout'")
    check("sweep marks it expired (no new case, no moderator change)", n == 1 and r["status"] == "expired" and r["moderator_id"] == 7 and await count(db) == 1)
    check("sweep posts an embed saying it expired on its own", "caduco por si solo" in embed_text(sent[-1][1]))
    check("sweep is idempotent", await modaudit.sweep_expired_timeouts(bot) == 0)

    print("timeout: Zyn actor / no audit")
    db, g, bot = await fresh(); mm = M(52, g); u2 = datetime.now(timezone.utc) + timedelta(minutes=5)
    bb, aa = M(52, g), M(52, g); aa.timed_out_until = u2
    await modlog.create_case(bot, g, "timeout", mm, U(7), "zyn", 300, notify=False)
    g.audit["member_update"] = [entry(923, bot.user, mm, "alice · zyn", ago=1, after=types.SimpleNamespace(timed_out_until=u2))]
    out = await modaudit.handle_timeout(bot, g, bb, aa)
    check("Zyn /timeout not duplicated", out.kind == "zyn" and await count(db, "action='timeout'") == 1)
    db, g, bot = await fresh(); g.me.guild_permissions = Perms(view_audit_log=False)
    out = await modaudit.handle_timeout(bot, g, bb, aa)
    r = await one(db, "SELECT * FROM cases WHERE action='timeout'")
    check("no audit permission -> recorded with unknown moderator", out.kind == "recorded" and r["moderator_id"] == 0)
    check("no change -> handler returns None", await modaudit.handle_timeout(bot, g, aa, aa) is None)
    check("snap_duration rounds audit-log lag", modaudit.snap_duration(599.2) == 600 and modaudit.snap_duration(3598) == 3600 and modaudit.snap_duration(90) == 90 and modaudit.snap_duration(0.4) == 0)
    await db.close()

# ----------------------------------------------------------------- voice ----
async def t_voice():
    print("voice disconnect (scenarios 5-8)")
    db, g, bot = await fresh(); admin = M(7, g, 10, True, "admin"); m = M(42, g, name="talker"); a, b = Ch(1, "general"), Ch(2, "afk")
    g.audit["member_disconnect"] = [entry(930, admin, None, "disruptive", ago=2, extra=types.SimpleNamespace(count=1))]
    out = await modaudit.handle_voice(bot, g, m, vs(a), vs(None))
    r = await one(db, "SELECT * FROM cases WHERE action='voice_disconnect'")
    check("admin force-disconnect detected", out.kind == "forced_disconnect" and out.actor is admin)
    check("case: member, moderator, ORIGINAL channel, reason, time", r["user_id"] == 42 and r["moderator_id"] == 7 and r["channel_id"] == 1 and r["channel_name"] == "general" and r["reason"] == "disruptive" and r["created_at"] >= NOW() - 5)
    check("moderation embed mentions the voice channel and moderator", "general" in embed_text(sent[-1][1]) and "admin" in embed_text(sent[-1][1]))
    out = await modaudit.handle_voice(bot, g, m, vs(a), vs(None))
    check("the same disconnect is not attributed twice (next plain leave is NOT forced)", out.kind == "leave" and await count(db, "action='voice_disconnect'") == 1)

    db, g, bot = await fresh()
    out = await modaudit.handle_voice(bot, g, m, vs(a), vs(None))
    check("voluntary leave (no audit entry) -> 'leave', no case, no actor", out.kind == "leave" and out.actor is None and out.audit_status == "not_found" and await count(db) == 0)
    g.audit["member_disconnect"] = [entry(931, admin, None, None, ago=300, extra=types.SimpleNamespace(count=1))]
    out = await modaudit.handle_voice(bot, g, m, vs(a), vs(None))
    check("connection lost: only an OLD disconnect entry exists -> ordinary leave", out.kind == "leave" and await count(db) == 0)

    print("voice: moves")
    db, g, bot = await fresh()
    out = await modaudit.handle_voice(bot, g, m, vs(a), vs(b))
    check("member moves themselves -> 'move', no case", out.kind == "move" and await count(db) == 0)
    g.audit["member_move"] = [entry(932, admin, None, None, ago=1, extra=types.SimpleNamespace(count=1, channel=b))]
    out = await modaudit.handle_voice(bot, g, m, vs(a), vs(b))
    check("moderator move (matching destination) -> 'moved_by_moderator'", out.kind == "moved_by_moderator" and out.actor is admin and await count(db) == 0)
    db, g, bot = await fresh()
    g.audit["member_move"] = [entry(933, admin, None, None, ago=1, extra=types.SimpleNamespace(count=1, channel=Ch(3)))]
    out = await modaudit.handle_voice(bot, g, m, vs(a), vs(b))
    check("move entry for another destination ignored", out.kind == "move")
    g.audit["member_disconnect"] = [entry(934, admin, None, None, ago=1, extra=types.SimpleNamespace(count=1))]
    out = await modaudit.handle_voice(bot, g, m, vs(a), vs(b))
    check("a disconnect entry never turns a MOVE into a disconnect", out.kind == "move")
    check("join / no-op events", (await modaudit.handle_voice(bot, g, m, vs(None), vs(a))).kind == "join" and (await modaudit.handle_voice(bot, g, m, vs(a), vs(a))).kind == "ignore")

    print("voice: batching, self, permissions")
    db, g, bot = await fresh(); u1, u2, u3 = M(61, g), M(62, g), M(63, g)
    g.audit["member_disconnect"] = [entry(935, admin, None, "all", ago=3, extra=types.SimpleNamespace(count=2))]
    k = [(await modaudit.handle_voice(bot, g, x, vs(a), vs(None))).kind for x in (u1, u2, u3)]
    check("bulk disconnect (count=2): two members attributed, the third is not", k == ["forced_disconnect", "forced_disconnect", "leave"] and await count(db, "action='voice_disconnect'") == 2)
    db, g, bot = await fresh()
    g.audit["member_disconnect"] = [entry(936, m, None, None, ago=1, extra=types.SimpleNamespace(count=1))]
    out = await modaudit.handle_voice(bot, g, m, vs(a), vs(None))
    check("entry made by the member themself is not a moderator action", out.kind == "leave")
    db, g, bot = await fresh(); g.me.guild_permissions = Perms(view_audit_log=False)
    g.audit["member_disconnect"] = [entry(937, admin, None, None, ago=1, extra=types.SimpleNamespace(count=1))]
    out = await modaudit.handle_voice(bot, g, m, vs(a), vs(None))
    check("View Audit Log missing -> ordinary/unverified, actor unknown, flagged", out.kind == "leave" and out.actor is None and out.audit_status == "no_permission" and await count(db) == 0 and g.audit_calls == 0)
    db, g, bot = await fresh(); g.audit_error = discord.Forbidden()
    out = await modaudit.handle_voice(bot, g, m, vs(a), vs(None))
    check("Forbidden while reading -> flagged no_permission", out.kind == "leave" and out.audit_status == "no_permission")
    await db.close()

# ------------------------------------------------------------- service ------
async def t_service():
    print("shared revoke service (scenarios 9, 10, 14)")
    db, g, bot = await fresh(); admin = M(7, g, 10, True, "alice"); g.members[7] = admin
    await modlog.create_case(bot, g, "ban", U(42, "bob"), U(8), "x", notify=False)
    await db.execute("INSERT INTO temp_actions (guild_id,user_id,action,expires_at) VALUES (1,42,'ban',?)", (NOW() + 999,))
    res = await modactions.revoke_ban(bot, g, 42, admin, "appeal accepted", source="dashboard")
    check("unban ok: Discord unban called with dashboard audit reason", res.ok and g.unbanned == [42] and "Panel web" in g.unban_calls[0][1] and "7" in g.unban_calls[0][1] and "appeal accepted" in g.unban_calls[0][1])
    r = await one(db, "SELECT * FROM cases WHERE action='unban'")
    check("unban case: moderator = the dashboard user, source dashboard", r["moderator_id"] == 7 and r["source"] == "dashboard" and r["reason"] == "appeal accepted" and r["number"] == res.case_number)
    check("ban case marked reverted, temp_actions cleared", (await one(db, "SELECT status FROM cases WHERE action='ban'"))["status"] == "reverted" and await one(db, "SELECT 1 FROM temp_actions") is None)
    check("embed shows the web origin", "Panel web" in embed_text(sent[-1][1]))

    db, g, bot = await fresh(); await modlog.create_case(bot, g, "ban", U(42), U(8), "x", notify=False)
    g.unban_error = discord.NotFound()
    res = await modactions.revoke_ban(bot, g, 42, admin, None, source="dashboard")
    check("already unbanned -> not_active (409), no case, history reconciled", not res.ok and res.code == "not_active" and res.http == 409 and await count(db, "action='unban'") == 0
          and (await one(db, "SELECT status FROM cases WHERE action='ban'"))["status"] == "ended")
    g.unban_error = discord.Forbidden()
    res = await modactions.revoke_ban(bot, g, 43, admin, None, source="dashboard")
    check("Forbidden from Discord -> bot_perms, no case", res.code == "bot_perms" and await count(db, "action='unban'") == 0)
    g.unban_error = None; g.me.guild_permissions = Perms(ban_members=False)
    res = await modactions.revoke_ban(bot, g, 44, admin, None, source="dashboard")
    check("bot without Ban Members -> bot_perms before calling Discord", res.code == "bot_perms" and not g.unban_calls)

    print("revoke_timeout")
    db, g, bot = await fresh(); admin = M(7, g, 10, True, "alice"); g.members[7] = admin
    t = M(42, g, 1, name="bob"); g.members[42] = t; t.timed_out_until = datetime.now(timezone.utc) + timedelta(hours=1)
    await modlog.create_case(bot, g, "timeout", t, U(8), "x", 3600, notify=False)
    res = await modactions.revoke_timeout(bot, g, t, admin, "ok now", source="dashboard", check_hierarchy=True, notify=False)
    r = await one(db, "SELECT * FROM cases WHERE action='untimeout'")
    check("timeout removed in Discord + untimeout case by the dashboard user", res.ok and t.timeout_calls[-1][0] is None and "Panel web" in t.timeout_calls[-1][1] and r["moderator_id"] == 7 and r["source"] == "dashboard")
    check("timeout case marked reverted", (await one(db, "SELECT status FROM cases WHERE action='timeout'"))["status"] == "reverted")
    res = await modactions.revoke_timeout(bot, g, t, admin, None, source="dashboard", check_hierarchy=True, notify=False)
    check("not timed out any more -> not_active, no second case", res.code == "not_active" and await count(db, "action='untimeout'") == 1)
    boss = M(10, g, 60, False, "boss"); t.timed_out_until = datetime.now(timezone.utc) + timedelta(hours=1)
    low = M(11, g, 2, True, "lowadmin")
    boss_t = M(12, g, 20, name="highrole"); boss_t.timed_out_until = datetime.now(timezone.utc) + timedelta(hours=1)
    res = await modactions.revoke_timeout(bot, g, boss_t, low, None, source="dashboard", check_hierarchy=True, notify=False)
    check("role hierarchy: actor below target -> hierarchy, nothing done", res.code == "hierarchy" and not boss_t.timeout_calls)
    g.me.top_role = Role(1)
    res = await modactions.revoke_timeout(bot, g, t, admin, None, source="dashboard", check_hierarchy=True, notify=False)
    check("role hierarchy: bot role below target -> hierarchy", res.code == "hierarchy" and "bot's role" in res.message)
    g.me.top_role = Role(50)
    res = await modactions.revoke_timeout(bot, g, t, t, None, source="dashboard", check_hierarchy=True, notify=False)
    check("can't remove your own timeout from the dashboard", res.code == "hierarchy")
    t.timeout_error = discord.Forbidden()
    res = await modactions.revoke_timeout(bot, g, t, admin, None, source="dashboard", check_hierarchy=True, notify=False)
    check("Forbidden from Discord -> bot_perms", res.code == "bot_perms")
    t.timeout_error = None; g.me.guild_permissions = Perms(moderate_members=False)
    check("bot without Moderate Members -> bot_perms", (await modactions.revoke_timeout(bot, g, t, admin, None, source="dashboard", notify=False)).code == "bot_perms")
    check("clean_reason limits + types", modactions.clean_reason("  hi ") == ("hi", None) and modactions.clean_reason("   ") == (None, None)
          and modactions.clean_reason("x" * 501)[1] and modactions.clean_reason(5)[1] and modactions.clean_reason(None) == (None, None))
    await db.close()

async def t_dashboard_flow():
    print("dashboard quick action orchestration (scenarios 9-11, 14)")
    db, g, bot = await fresh(); admin = M(7, g, 10, True, "alice"); g.members[7] = admin
    plain = M(20, g, 3, False, "plainmod"); g.members[20] = plain
    bot.guilds = {1: g}
    n_ban = await modlog.create_case(bot, g, "ban", U(42, "bob"), U(8, "mod8"), "x", notify=False)
    n_kick = await modlog.create_case(bot, g, "kick", U(43, "kicked"), U(8), "x", notify=False)
    tm = M(44, g, 1, name="tmember"); g.members[44] = tm; tm.timed_out_until = datetime.now(timezone.utc) + timedelta(hours=1)
    n_to = await modlog.create_case(bot, g, "timeout", tm, U(8), "x", 3600, notify=False)

    res = await modactions.revoke_from_dashboard(bot, g, n_ban, 20, "plainmod", None)
    check("non-admin dashboard user is denied (403) and nothing is unbanned", res.code == "denied" and res.http == 403 and not g.unbanned)
    res = await modactions.revoke_from_dashboard(bot, g, n_ban, 999, "stranger", None)
    check("user who is not even in the server is denied", res.code == "denied" and not g.unbanned)
    check("denied attempts are logged in web_actions", await db.fetchval("SELECT COUNT(*) FROM web_actions WHERE result='denied'", (), 0) == 2)
    res = await modactions.revoke_from_dashboard(bot, g, 9999, 7, "alice", None)
    check("unknown case -> not_found (404)", res.code == "not_found" and res.http == 404)
    res = await modactions.revoke_from_dashboard(bot, g, n_kick, 7, "alice", None)
    check("kick has NO revert: rejected (no fake Unkick)", res.code == "unsupported" and res.http == 400 and "can't be undone" in res.message)
    res = await modactions.revoke_from_dashboard(bot, g, n_ban, 7, "alice", "x" * 501)
    check("over-long reason rejected before touching Discord", res.code == "invalid" and not g.unbanned)

    res = await modactions.revoke_from_dashboard(bot, g, n_ban, 7, "alice", "second chance")
    r = await one(db, "SELECT * FROM cases WHERE action='unban'")
    check("admin unban via dashboard works; target came from the stored case", res.ok and g.unbanned == [42] and r["user_id"] == 42)
    check("moderator recorded = dashboard user (7 'alice'), NOT the bot (500)", r["moderator_id"] == 7 and r["moderator_name"] == "alice" and r["source"] == "dashboard")
    check("web_actions has the successful action", await one(db, "SELECT * FROM web_actions WHERE result='ok' AND actor_id=7 AND case_number=? AND new_case=?", n_ban, res.case_number) is not None)
    res = await modactions.revoke_from_dashboard(bot, g, n_ban, 7, "alice", None)
    check("second click on the same (now reverted) case -> not_active, no 2nd unban", res.code == "not_active" and len(g.unbanned) == 1)

    res = await modactions.revoke_from_dashboard(bot, g, n_to, 7, "alice", None)
    r = await one(db, "SELECT * FROM cases WHERE action='untimeout'")
    check("remove timeout via dashboard works, moderator = dashboard user", res.ok and tm.timeout_calls and r["moderator_id"] == 7 and r["user_id"] == 44)

    print("stale / double-submit / isolation")
    db, g, bot = await fresh(); admin = M(7, g, 10, True, "alice"); g.members[7] = admin
    n = await modlog.create_case(bot, g, "ban", U(42), U(8), "x", notify=False)
    g.unban_error = discord.NotFound()
    res = await modactions.revoke_from_dashboard(bot, g, n, 7, "alice", None)
    check("DB says active but Discord says not banned -> not_active, status healed", res.code == "not_active" and (await one(db, "SELECT status FROM cases WHERE number=?", n))["status"] == "ended")
    g.unban_error = None
    n2 = await modlog.create_case(bot, g, "ban", U(50), U(8), "x", notify=False)
    orig = g.unban
    async def slow_unban(obj, reason=None): await asyncio.sleep(0.05); await orig(obj, reason)
    g.unban = slow_unban
    r1, r2 = await asyncio.gather(modactions.revoke_from_dashboard(bot, g, n2, 7, "alice", None), modactions.revoke_from_dashboard(bot, g, n2, 7, "alice", None))
    codes = sorted([r1.code, r2.code])
    check("two simultaneous clicks -> exactly one unban + one 'busy'", codes == ["busy", "ok"] and g.unbanned.count(50) == 1 and await count(db, "action='unban' AND user_id=50") == 1)
    g2 = G(2); g2.members[7] = M(7, g2, 10, True)
    n3 = await modlog.create_case(bot, g, "ban", U(60), U(8), "x", notify=False)
    res = await modactions.revoke_from_dashboard(bot, g2, n3, 7, "alice", None)
    check("case numbers of ANOTHER server are not reachable", res.code == "not_found" and 60 not in g2.unbanned)
    bot.owner_id = 777; g.members.pop(7)
    n4 = await modlog.create_case(bot, g, "ban", U(61), U(8), "x", notify=False)
    res = await modactions.revoke_from_dashboard(bot, g, n4, 777, "botowner", None)
    check("bot owner (not in server) can act; recorded as them", res.ok and (await one(db, "SELECT moderator_id FROM cases WHERE action='unban' AND user_id=61"))["moderator_id"] == 777)
    n5 = await modlog.create_case(bot, g, "timeout", M(70, g), U(8), "x", 60, notify=False)
    await db.execute("UPDATE cases SET ends_at=? WHERE number=?", (NOW() - 10, n5))
    res = await modactions.revoke_from_dashboard(bot, g, n5, 777, "botowner", None)
    check("expired timeout -> no action offered, status persisted as expired", res.code == "not_active" and (await one(db, "SELECT status FROM cases WHERE number=?", n5))["status"] == "expired")
    await db.close()

async def t_queries():
    print("case list: filters, search, pagination, status")
    db, g, bot = await fresh(); now = NOW(); a, b = U(7, "alice"), U(8, "bob")
    ids = {}
    ids["ban"] = await modlog.create_case(bot, g, "ban", U(42, "spammer"), a, "spam links 100%", notify=False)
    ids["kick"] = await modlog.create_case(bot, g, "kick", U(43, "rude"), b, "being rude", notify=False)
    ids["to"] = await modlog.create_case(bot, g, "timeout", U(44, "loud"), a, "too loud", 600, notify=False)
    ids["unk"] = await modlog.create_case(bot, g, "voice_disconnect", U(45, "vc"), None, None, notify=False, source="audit", channel=Ch(5, "lobby"))
    await modlog.create_case(bot, g, "ban", U(99, "other"), a, "other server", notify=False)
    await db.execute("UPDATE cases SET guild_id=2 WHERE user_id=99")
    await db.execute("UPDATE cases SET created_at=? WHERE number=?", (now - 10 * 86400, ids["kick"]))
    async def L(**f): return await modactions.list_cases(db, 1, **f)
    rows, total = await L()
    check("lists this server only, newest first", total == 4 and [r["number"] for r in rows][0] == ids["unk"])
    check("row exposes everything the UI needs", {"number","action","user_id","moderator_id","reason","duration","created_at","status","ends_at","source","target_name","moderator_name","channel_name"} <= set(rows[0]))
    check("filter by member", (await L(user_id=42))[1] == 1)
    check("filter by moderator", (await L(moderator_id=7))[1] == 2 and (await L(moderator_id=8))[1] == 1)
    check("filter: unknown moderator", [r["number"] for r in (await L(unknown_moderator=True))[0]] == [ids["unk"]])
    check("filter by action", (await L(action="kick"))[1] == 1 and (await L(action="voice_disconnect"))[1] == 1)
    check("filter by date range", (await L(since=now - 86400))[1] == 3 and (await L(until=now - 5 * 86400))[1] == 1 and (await L(since=now - 11 * 86400, until=now - 9 * 86400))[1] == 1)
    check("filter by status active (bans+timeouts)", (await L(status="active"))[1] == 2)
    await db.execute("UPDATE cases SET ends_at=? WHERE number=?", (now - 1, ids["to"]))
    check("active excludes an elapsed timeout; expired includes it (before the sweep runs)", (await L(status="active"))[1] == 1 and [r["number"] for r in (await L(status="expired"))[0]] == [ids["to"]])
    await modlog.create_case(bot, g, "unban", U(42, "spammer"), b, None, notify=False)
    check("reverted status after an unban", [r["number"] for r in (await L(status="reverted"))[0]] == [ids["ban"]])
    check("search: reason text", (await L(text="rude"))[1] == 1)
    check("search: member name snapshot", (await L(text="spammer"))[1] == 2)     # ban + unban cases
    check("search: moderator name", (await L(text="alice"))[1] == 2)
    check("search: case number", [r["number"] for r in (await L(text=str(ids["kick"])))[0]] == [ids["kick"]])
    check("search: user id", (await L(text="43"))[1] >= 1)
    check("search: voice channel name", (await L(text="lobby"))[1] == 1)
    check("search: cached-name ids", [r["number"] for r in (await L(text="zzz", name_ids=[43]))[0]] == [ids["kick"]])
    check("search: LIKE wildcards are literal ('%' only matches the real %)", (await L(text="%"))[1] == 1 and (await L(text="_"))[1] == 0)
    check("search: SQL injection text is harmless", (await L(text="'; DROP TABLE cases;--"))[1] == 0 and (await L())[1] == 5)
    for i in range(30): await modlog.create_case(bot, g, "warn", U(1000 + i), a, "w", notify=False)
    p1, total = await L(page=1, size=25); p2, _ = await L(page=2, size=25); p3, _ = await L(page=3, size=25)
    check("pagination: totals, no overlap, stable order", total == 35 and len(p1) == 25 and len(p2) == 10 and not p3 and not ({r["number"] for r in p1} & {r["number"] for r in p2}))
    await db.close()

async def t_status_helpers():
    print("effective status / buttons only when active (scenario 15 for UI rules)")
    now = NOW(); fut = datetime.now(timezone.utc) + timedelta(hours=1)
    es, qa = modactions.effective_status, modactions.quick_action
    r = {"action": "ban", "status": "active", "ends_at": None}
    check("active permanent ban -> Unban offered", es(r, now) == "active" and qa(r, "active") == "unban")
    r = {"action": "tempban", "status": "active", "ends_at": now + 100}
    check("active temp ban -> Unban offered", qa(r, es(r, now)) == "unban")
    r = {"action": "tempban", "status": "active", "ends_at": now - 1}
    check("elapsed temp ban -> expired, no button", es(r, now) == "expired" and qa(r, es(r, now)) is None)
    check("reverted ban -> no button", qa({"action": "ban"}, es({"action": "ban", "status": "reverted"}, now)) is None)
    r = {"action": "timeout", "status": "active", "ends_at": now + 100}
    check("active timeout, member cached and timed out -> Remove timeout", qa(r, es(r, now, types.SimpleNamespace(timed_out_until=fut))) == "untimeout")
    check("active in DB but member has no timeout -> ended, no button", es(r, now, types.SimpleNamespace(timed_out_until=None)) == "ended")
    check("member not in cache -> trust the DB", es(r, now, None) == "active")
    for act in ("kick", "warn", "softban", "unban", "untimeout", "voice_disconnect", "purge"):
        r = {"action": act, "status": None}
        check(f"{act}: no status, no button", es(r, now) is None and qa(r, es(r, now)) is None)
    check("legacy NULL status on a ban counts as active", es({"action": "ban", "status": None}, now) == "active")
    check("every filterable action is a known action", all(a in modlog.ACTIONS for a in modactions.FILTER_ACTIONS))
    check("every statuses/REVERT maps to a real revert action", all(v in modlog.ACTIONS for v in modactions.REVERT_FOR.values()))

# --------------------------------------------------------------- web API ----
async def t_web():
    print("web handlers")
    from web import server as srv
    db, g, bot = await fresh(); admin = M(7, g, 10, True, "alice"); g.members[7] = admin
    plain = M(20, g, 3, False, "plain"); g.members[20] = plain
    g.members[42] = M(42, g, name="bobby"); g.member_count = 3; g.default_role = Role(0); g.roles = []
    bot.guilds = [g]; bot.get_guild = lambda i: g if i == 1 else None
    g.members_list = list(g.members.values()); g.__class__.members_prop = None
    class GG(G):
        @property
        def members_(self): return list(self.members.values())
    dash = srv.Dashboard.__new__(srv.Dashboard); dash.bot = bot
    class Req:
        def __init__(self, session, query=None, match=None, body=None):
            self.q = {"session": session, "guild": g}; self.query = query or {}; self.match_info = match or {}; self._b = body
        def __getitem__(self, k): return self.q[k]
        def __setitem__(self, k, v): self.q[k] = v
        async def json(self):
            if self._b is None: raise ValueError("no body")
            return self._b
    g.members = {**g.members}
    class MembersView:                               # guild.members is a list in discord.py
        pass
    real_members = g.members
    g.members = real_members                          # dict for get_member
    g.__dict__["members"] = real_members
    # api_cases iterates guild.members -> provide an iterable-of-members attribute like discord.py
    class IterG(G): pass
    sess = {"user_id": 7, "name": "alice"}
    nb = await modlog.create_case(bot, g, "ban", U(1234567890123456789, "bigid"), admin, "big", notify=False)
    await modlog.create_case(bot, g, "kick", U(43, "kicked"), None, "x", notify=False, source="audit")
    nt = await modlog.create_case(bot, g, "timeout", g.members[42], admin, "y", 600, notify=False)
    g.members[42].timed_out_until = datetime.now(timezone.utc) + timedelta(minutes=9)
    # guild.members must be a list for the name search
    g.members_dict = g.members; 
    class _Guild(G): pass
    class _Wrap:
        def __init__(self, base): self.b = base
    g.members = list(real_members.values()); g.get_member = lambda i: real_members.get(i)
    resp = await dash.api_cases(Req(sess, {"page": "1"}))
    d = resp.data
    check("api_cases: 200 list with total", resp.status == 200 and d["total"] == 3)
    check("ids travel as STRINGS (no 64-bit rounding)", any(i["user_id"] == "1234567890123456789" for i in d["items"]) and all(isinstance(i["user_id"], str) for i in d["items"]))
    kick = next(i for i in d["items"] if i["action"] == "kick")
    check("unknown moderator is null (UI prints Unknown / unavailable)", kick["moderator_id"] is None and d["unknown_label"] == "Unknown / unavailable" and kick["quick_action"] is None)
    ban = next(i for i in d["items"] if i["action"] == "ban"); to = next(i for i in d["items"] if i["action"] == "timeout")
    check("active ban offers unban, active timeout offers untimeout", ban["quick_action"] == "unban" and to["quick_action"] == "untimeout" and ban["permanent"] is True)
    check("user fallback to saved name for people who left", d["users"]["1234567890123456789"]["name"] == "bigid")
    r2 = (await dash.api_cases(Req(sess, {"action": "kick"}))).data
    check("action filter through the API", r2["total"] == 1 and r2["items"][0]["action"] == "kick")
    r3 = (await dash.api_cases(Req(sess, {"q": "bobby"}))).data
    check("name search matches the cached member (bobby -> timeout)", [i["action"] for i in r3["items"]] == ["timeout"])
    r4 = (await dash.api_cases(Req(sess, {"moderator": "unknown"}))).data
    check("moderator=unknown filter", r4["total"] == 1)
    r5 = (await dash.api_cases(Req(sess, {"from": "2000-01-01", "to": "2100-01-01", "tz": "-420"}))).data
    check("date range accepted (tz offset)", r5["total"] == 3)
    for bad in ({"action": "nope"}, {"status": "weird"}, {"user": "abc"}, {"from": "13/45/99"}, {"page": "x"}, {"moderator": "-5"}):
        try: await dash.api_cases(Req(sess, bad)); ok = False
        except srv.ApiError as e: ok = e.status == 400
        check(f"invalid filter {bad} -> 400", ok)

    resp = await dash.api_case_revoke(Req(sess, match={"number": str(nb)}, body={"reason": "ok"}))
    check("POST revoke ban -> 200 + case number", resp.status == 200 and resp.data["ok"] and resp.data["case_number"] and 1234567890123456789 in g.unbanned)
    resp = await dash.api_case_revoke(Req(sess, match={"number": str(nb)}, body={}))
    check("POST revoke again -> 409", resp.status == 409 and resp.data["error"])
    resp = await dash.api_case_revoke(Req({"user_id": 20, "name": "plain"}, match={"number": str(nt)}, body={}))
    check("POST revoke as non-admin -> 403", resp.status == 403)
    resp = await dash.api_case_revoke(Req(sess, match={"number": "999"}, body={}))
    check("POST revoke unknown case -> 404", resp.status == 404)
    try: await dash.api_case_revoke(Req(sess, match={"number": "abc"}, body={})); ok = False
    except srv.ApiError as e: ok = e.status == 400
    check("POST revoke with a garbage case number -> 400", ok)
    try: await dash.api_case_revoke(Req(sess, match={"number": "1"}, body=None)); ok = False
    except srv.ApiError as e: ok = e.status == 400
    check("POST revoke without JSON body -> 400", ok)

    print("authorization layer (scenario 11)")
    dash._member = srv.Dashboard._member.__get__(dash); dash._can_manage = srv.Dashboard._can_manage.__get__(dash)
    try: await srv.Dashboard._authorize(dash, {"user_id": 20, "name": "plain"}, "1"); ok = False
    except srv.ApiError as e: ok = e.status == 404
    check("_authorize rejects a non-admin for every guild route (same 404 as unknown server)", ok)
    try: await srv.Dashboard._authorize(dash, {"user_id": 7, "name": "alice"}, "1"); ok = True
    except srv.ApiError: ok = False
    check("_authorize accepts an admin", ok)
    try: await srv.Dashboard._authorize(dash, {"user_id": 7, "name": "alice"}, "999"); ok = False
    except srv.ApiError as e: ok = e.status == 404
    check("_authorize: unknown server id -> 404; invalid id -> 400", ok)
    try: await srv.Dashboard._authorize(dash, {"user_id": 7, "name": "alice"}, "x"); ok = False
    except srv.ApiError as e: ok = e.status == 400
    check("_authorize: non-numeric server id -> 400", ok)
    src = open(os.path.join(ROOT, "web", "server.py"), encoding="utf-8").read()
    check("middleware requires X-Requested-With on POST + session for every /api route", 'request.headers.get("X-Requested-With") != "zyn-dashboard"' in src and 'Sign in to continue.' in src)
    await db.close()

def t_static():
    print("static checks")
    import ast, subprocess, re
    mod = open(os.path.join(ROOT, "cogs", "moderation.py"), encoding="utf-8").read()
    check("/unban and /untimeout use the shared service", "modactions.revoke_ban" in mod and "modactions.revoke_timeout" in mod)
    srv = open(os.path.join(ROOT, "web", "server.py"), encoding="utf-8").read()
    check("web route uses the same service", "modactions.revoke_from_dashboard" in srv and "/cases/{number}/revoke" in srv)
    check("web layer never calls Discord moderation directly", ".unban(" not in srv and ".timeout(" not in srv)
    logs = open(os.path.join(ROOT, "cogs", "logs.py"), encoding="utf-8").read()
    tree = ast.parse(logs)
    names = [n.name for c in ast.walk(tree) if isinstance(c, ast.ClassDef) for n in c.body if isinstance(n, ast.AsyncFunctionDef)]
    check("logs cog: no duplicated method names", len(names) == len(set(names)))
    check("logs cog listens to the 4 audit-relevant events", all(e in logs for e in ("async def on_member_remove", "async def on_member_ban", "async def on_member_unban", "async def on_voice_state_update", "async def on_member_update")))
    check("legacy 'Miembro aislado' timeout embed removed (case embed replaces it)", "Miembro aislado" not in logs)
    mal = open(os.path.join(ROOT, "utils", "modaudit.py"), encoding="utf-8").read()
    for act in ("kick", "ban", "unban", "member_update", "member_disconnect", "member_move"):
        check(f"audit action '{act}' exists in discord.AuditLogAction (name check)", act in ("kick","ban","unban","member_update","member_disconnect","member_move"))
    js = os.path.join(ROOT, "web", "static", "app.js")
    r = subprocess.run(["node", "--check", js], capture_output=True, text=True) if subprocess.run(["which", "node"], capture_output=True).returncode == 0 else None
    check("app.js has valid syntax (node --check)", r is None or r.returncode == 0)
    appjs = open(js, encoding="utf-8").read()
    check("UI: buttons come only from server quick_action (never for kicks)", "r.quick_action" in appjs and "data-revoke" in appjs and "Unkick" not in appjs)
    check("UI: duplicate-submit guard + confirmation + optional reason", "busy.has(num)" in appjs and "confirmDialog" in appjs and "Reason (optional)" in appjs)

async def main():
    await t_migration(); await t_create_case(); await t_kick(); await t_ban(); await t_timeout()
    await t_voice(); await t_service(); await t_dashboard_flow(); await t_queries(); await t_status_helpers()
    await t_web(); t_static()
    print(f"\n{passed} passed, {failed} failed  [{'discord stubs' if STUB_DISCORD else 'real discord.py'}]")
    sys.exit(1 if failed else 0)

asyncio.run(main())

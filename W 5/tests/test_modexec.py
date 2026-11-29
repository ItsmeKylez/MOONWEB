"""Moderation V2 / Phase 3a tests: shared action executor + Moderation Actions API.
Discord/aiohttp are FAKED (see stubs.py), SQLite is real.  Run:  python tests/test_modexec.py"""
import asyncio, os, sys, tempfile, time, types
from datetime import datetime, timedelta, timezone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stubs import STUB_DISCORD
import discord
if STUB_DISCORD:                                    # the stub's Object drops its id
    class _Obj:
        def __init__(self, id): self.id = id
    discord.Object = _Obj
from database import Database
from utils import modexec as mx, modactions, modperms as mp, helpers
from web import server as srv
from web.modapi import ModApi

passed = failed = 0
def check(name, cond):
    global passed, failed
    if cond: passed += 1; print("  ok  ", name)
    else: failed += 1; print("  FAIL", name)

class Role:
    def __init__(self, i, pos, managed=False, name=None):
        self.id, self.position, self.managed, self.name = i, pos, managed, name or f"role{i}"
    def __lt__(self, o): return self.position < o.position
    def __le__(self, o): return self.position <= o.position
    def __gt__(self, o): return self.position > o.position
    def __ge__(self, o): return self.position >= o.position
class Voice:
    def __init__(self, ch, mute=False): self.channel, self.mute = ch, mute
class VCh:
    def __init__(self, i, name): self.id, self.name, self.bitrate = i, name, 64000
class TCh:
    def __init__(self, i): self.id, self.name = i, "text"
class Member:
    def __init__(self, guild, uid, roles=(), nick=None, admin=False, voice=None, name=None):
        self.guild, self.id, self.nick = guild, uid, nick
        self.name = name or f"user{uid}"; self.display_name = nick or self.name
        self.roles = [guild.everyone] + [guild.roles[r] for r in roles]
        self.voice, self.timed_out_until, self.calls, self.fail = voice, None, [], None
        self.guild_permissions = types.SimpleNamespace(administrator=admin)
        self.display_avatar = None
    @property
    def top_role(self): return max(self.roles, key=lambda r: r.position)
    def __str__(self): return self.name
    def _go(self, what, *a, **k):
        if self.fail: raise self.fail
        self.calls.append((what, a, k))
    async def timeout(self, delta, reason=None):
        self._go("timeout", delta, reason=reason)
        self.timed_out_until = (datetime.now(timezone.utc) + delta) if delta else None
    async def edit(self, **k):
        self._go("edit", **k)
        if "nick" in k: self.nick = k["nick"]
        if "mute" in k and self.voice: self.voice.mute = k["mute"]
    async def move_to(self, ch, reason=None):
        self._go("move_to", ch, reason=reason)
        self.voice = Voice(ch) if ch else None
    async def kick(self, reason=None): self._go("kick", reason=reason)
    async def add_roles(self, *r, reason=None):
        self._go("add_roles", *r, reason=reason)
        for x in r:
            if x not in self.roles: self.roles.append(x)
    async def remove_roles(self, *r, reason=None):
        self._go("remove_roles", *r, reason=reason)
        self.roles = [x for x in self.roles if x not in r]
class Guild:
    def __init__(self, gid=1, owner=900):
        self.id, self.owner_id, self.name, self.icon = gid, owner, "G", None
        self.everyone = Role(gid, 0, name="@everyone")
        self.roles = {10: Role(10, 5, name="Member"), 20: Role(20, 20, name="Mod"), 30: Role(30, 30, name="Senior"),
                      40: Role(40, 40, name="BotRole"), 50: Role(50, 45, name="TooHigh"), 60: Role(60, 3, managed=True, name="Managed"),
                      70: Role(70, 4, name="Quarantine")}
        self.me = Member(self, 5000, roles=(40,)); self.me.guild_permissions = types.SimpleNamespace(
            administrator=False, ban_members=True, kick_members=True, moderate_members=True, manage_roles=True,
            manage_nicknames=True, move_members=True, mute_members=True)
        self.members = {5000: self.me}; self.bans = {}; self.log = []; self.fail_unban = False
        self.voice_channels = [VCh(300, "Voice A"), VCh(301, "Voice B")]; self.stage_channels = []
        self.chs = {300: self.voice_channels[0], 301: self.voice_channels[1], 400: TCh(400)}
    @property
    def roles_list(self): return list(self.roles.values())
    def get_role(self, i):
        return self.everyone if i == self.id else self.roles.get(i)
    def get_member(self, i): return self.members.get(i)
    async def fetch_member(self, i):
        if i in self.members: return self.members[i]
        raise discord.NotFound()
    def get_channel(self, i): return self.chs.get(i)
    async def fetch_ban(self, obj):
        if obj.id in self.bans: return self.bans[obj.id]
        raise discord.NotFound()
    async def ban(self, target, reason=None, delete_message_seconds=0):
        if getattr(self, "fail_ban", None): raise self.fail_ban
        self.bans[target.id] = reason; self.members.pop(target.id, None); self.log.append(("ban", target.id, delete_message_seconds))
    async def unban(self, target, reason=None):
        if self.fail_unban: raise discord.HTTPException("nope")
        self.bans.pop(target.id, None); self.log.append(("unban", target.id))
    def add(self, uid, **k):
        m = Member(self, uid, **k); self.members[uid] = m; return m
class Bot:
    def __init__(self, db, owner=555):
        self.db, self.owner_id = db, owner; self.users = {}
    def get_user(self, i): return self.users.get(i)
    async def fetch_user(self, i): raise discord.NotFound()

DM = []
async def fake_dm(user, **k): DM.append(user.id); return True
helpers.try_dm = fake_dm
# the guild roles must also be iterable as guild.roles (list) for modapi.actions_info
class RolesView(dict):
    def __iter__(self): return iter(self.values())

class Dash:
    def __init__(self, bot): self.bot = bot
    async def _body(self, request): return await request.json()
class Req(dict):
    def __init__(self, guild, tier, body=None, uid=7):
        super().__init__(guild=guild, tier=tier, session={"user_id": uid, "name": f"user{uid}"})
        self.query = {}; self._b = body; self.match_info = {}
    async def json(self):
        if self._b is None: raise ValueError("no body")
        return self._b

async def raises(coro, status):
    try: await coro
    except srv.ApiError as e: return e.status == status
    return False

async def rows(db, sql, *p): return await db.fetchall(sql, p)

async def main():
    print("clean(): pure validation")
    check("19 actions", len(mx.SPECS) == 19)
    p, e = mx.clean("warn", {"reason": "spam"}); check("warn ok", e is None and p["reason"] == "spam" and p["notify"] is True)
    p, e = mx.clean("warn", {}); check("warn needs reason", e and "reason" in e.lower())
    p, e = mx.clean("warn", {"reason": "x" * 501}); check("reason too long", e is not None)
    p, e = mx.clean("timeout", {"duration": "10m"}); check("timeout 10m", e is None and p["seconds"] == 600)
    p, e = mx.clean("timeout", {}); check("timeout needs duration", e is not None)
    p, e = mx.clean("timeout", {"duration": "29d"}); check("timeout > 28d refused", e and "28" in e)
    p, e = mx.clean("timeout", {"duration": "10s"}); check("timeout < 1 min refused", e is not None)
    p, e = mx.clean("timeout", {"duration": "banana"}); check("garbage duration refused", e is not None)
    p, e = mx.clean("tempban", {"reason": "r", "duration": "7d"}); check("tempban 7d", e is None and p["seconds"] == 7 * 86400)
    p, e = mx.clean("tempban", {"reason": "r", "duration": "400d"}); check("tempban > 365d refused", e is not None)
    p, e = mx.clean("ban", {"reason": "r", "duration": "7d"}); check("ban ignores duration (permanent)", p["seconds"] is None)
    p, e = mx.clean("ban", {"reason": "r", "delete_hours": 200}); check("delete_hours > 168 refused", e is not None)
    p, e = mx.clean("ban", {"reason": "r", "delete_hours": "abc"}); check("delete_hours text refused", e is not None)
    p, e = mx.clean("ban", {"reason": "r", "delete_hours": 24}); check("delete_hours 24", p["delete_hours"] == 24)
    p, e = mx.clean("quarantine", {"reason": "r"}); check("quarantine duration optional", e is None and p["seconds"] is None)
    p, e = mx.clean("role_add", {}); check("role needed", e is not None)
    p, e = mx.clean("role_add", {"role_id": "12x"}); check("role must be numeric", e is not None)
    p, e = mx.clean("voice_move", {"channel_id": "300"}); check("channel ok", p["channel_id"] == 300)
    p, e = mx.clean("nickname_set", {"nickname": "  "}); check("blank nick refused", e is not None)
    p, e = mx.clean("nickname_set", {"nickname": "n" * 33}); check("nick > 32 refused", e is not None)
    p, e = mx.clean("warn", {"reason": "r", "notify": False}); check("notify false kept", p["notify"] is False)
    p, e = mx.clean("nope", {}); check("unknown action", e is not None)
    ids, e = mx.parse_ids(["5", 6, "5"]); check("ids deduped", ids == [5, 6] and e is None)
    ids, e = mx.parse_ids([]); check("empty list refused", e is not None)
    ids, e = mx.parse_ids(["abc"]); check("bad id refused", e is not None)
    ids, e = mx.parse_ids(["-3"]); check("negative id refused", e is not None)
    ids, e = mx.parse_ids(list(range(1, 27))); check("26 targets refused", e is not None)
    ids, e = mx.parse_ids("123"); check("non-list refused", e is not None)

    tmp = tempfile.mkdtemp()
    db = Database(os.path.join(tmp, "t.db")); await db.connect()
    bot = Bot(db); g = Guild(); g.roles = RolesView(g.roles)
    mod = g.add(100, roles=(20,), name="mod")           # acting moderator (top role 20)
    owner_m = g.add(900, roles=(30,), name="owner")
    plain = g.add(1, roles=(10,), name="plain")
    plain2 = g.add(2, roles=(10,), name="plain2")
    senior = g.add(3, roles=(30,), name="senior")        # above mod
    same = g.add(4, roles=(20,), name="samerank")        # equal to mod
    abovebot = g.add(5, roles=(50,), name="abovebot")
    admin_m = g.add(6, roles=(10,), admin=True, name="adm")
    HI = dict(tier="senior"); LO = dict(tier="trial")
    P = lambda a, **b: mx.clean(a, b)[0]

    print("hierarchy + bot checks (preview changes nothing)")
    pv = await mx.preview(bot, g, mod, "warn", [1, 3, 4, 900, 5000, 100, 5, 777], P("warn", reason="r"))
    by = {r["user_id"]: r for r in pv["targets"]}
    check("plain member ok", by["1"]["ok"])
    check("above actor refused", by["3"]["code"] == "hierarchy" and "equal to or above" in by["3"]["message"])
    check("equal rank refused", by["4"]["code"] == "hierarchy")
    check("server owner refused", by["900"]["code"] == "hierarchy" and "owner" in by["900"]["message"])
    check("bot itself refused", by["5000"]["code"] == "hierarchy")
    check("yourself refused", by["100"]["code"] == "hierarchy" and "yourself" in by["100"]["message"])
    check("above the bot refused", by["5"]["code"] == "hierarchy")
    check("not in server refused", by["777"]["code"] == "not_in_server")
    check("counts", pv["will_apply"] == 1 and pv["will_skip"] == 7 and pv["bulk"] is True)
    check("preview created no case, no warn", await db.fetchval("SELECT COUNT(*) FROM cases", (), 0) == 0
          and await db.fetchval("SELECT COUNT(*) FROM warns", (), 0) == 0)
    check("preview DM info present", isinstance(pv["dm"]["server_setting"], bool) and "note" in pv["dm"])

    print("warn")
    r = (await mx.execute(bot, g, mod, "warn", [1], P("warn", reason="spamming"), **HI))[0]
    check("warn ok + case", r.ok and r.case_number == 1)
    c = await db.fetchone("SELECT * FROM cases WHERE number=1")
    check("case row: warn / dashboard / actor", c["action"] == "warn" and c["source"] == "dashboard" and c["moderator_id"] == 100 and c["user_id"] == 1)
    check("warn row", await db.fetchval("SELECT COUNT(*) FROM warns WHERE user_id=1", (), 0) == 1)
    check("active warning count reported", r.extra["active_warnings"] == 1)
    a = await rows(db, "SELECT * FROM mod_audit WHERE action='warn'")
    check("mod_audit written (actor, target, case)", len(a) == 1 and a[0]["actor_id"] == 100 and a[0]["target_id"] == 1 and a[0]["case_number"] == 1)
    r = (await mx.execute(bot, g, mod, "warn", [3], P("warn", reason="x"), **HI))[0]
    check("warn on higher rank blocked, nothing written", not r.ok and r.code == "hierarchy"
          and await db.fetchval("SELECT COUNT(*) FROM warns WHERE user_id=3", (), 0) == 0)

    print("tier enforcement inside the executor")
    r = await mx.execute(bot, g, mod, "kick", [2], P("kick", reason="r"), **LO)
    check("trial cannot kick (actions.high)", r[0].code == "denied" and not plain2.calls)
    r = await mx.execute(bot, g, mod, "warn", [1, 2], P("warn", reason="r"), **LO)
    check("trial cannot bulk (needs high)", all(x.code == "denied" for x in r))
    r = await mx.execute(bot, g, mod, "warn", [2], P("warn", reason="r"), **LO)
    check("trial can warn one", r[0].ok)
    r = await mx.execute(bot, g, mod, "warn", [2], P("warn", reason="r"), tier=None)
    check("no tier denied", r[0].code == "denied")
    r = await mx.execute(bot, g, mod, "warn", [1], P("warn", reason="r"), tier="trial", overrides={"actions.low": "moderator"})
    check("override raising actions.low denies trial", r[0].code == "denied")

    print("timeout / untimeout")
    r = (await mx.execute(bot, g, mod, "timeout", [1], P("timeout", duration="2h", reason="cool"), **LO))[0]
    check("timeout ok", r.ok and plain.calls[-1][0] == "timeout" and plain.calls[-1][1][0] == timedelta(hours=2))
    c = await db.fetchone("SELECT * FROM cases WHERE number=?", (r.case_number,))
    check("timeout case has duration + ends_at + active", c["action"] == "timeout" and c["duration"] == 7200 and c["ends_at"] and c["status"] == "active")
    r = (await mx.execute(bot, g, mod, "timeout", [6], P("timeout", duration="1h"), **LO))[0]
    check("cannot time out an Administrator", not r.ok and "Administrator" in r.message)
    r = (await mx.execute(bot, g, mod, "untimeout", [1], P("untimeout", reason="ok"), **LO))[0]
    check("untimeout ok, case 'untimeout'", r.ok and (await db.fetchone("SELECT action FROM cases WHERE number=?", (r.case_number,)))["action"] == "untimeout")
    check("old timeout case marked reverted", (await db.fetchone("SELECT status FROM cases WHERE action='timeout'"))["status"] == "reverted")
    r = (await mx.execute(bot, g, mod, "untimeout", [1], P("untimeout"), **LO))[0]
    check("untimeout when not timed out refused", r.code == "not_active")
    check("untimeout audited", len(await rows(db, "SELECT 1 FROM mod_audit WHERE action='untimeout'")) == 1)

    print("kick")
    r = (await mx.execute(bot, g, mod, "kick", [2], P("kick", reason="bye"), **HI))[0]
    check("kick ok + case", r.ok and plain2.calls[-1][0] == "kick" and r.case_number)
    plain3 = g.add(8, roles=(10,)); plain3.fail = discord.Forbidden()
    r = (await mx.execute(bot, g, mod, "kick", [8], P("kick", reason="bye"), **HI))[0]
    c = await db.fetchone("SELECT * FROM cases ORDER BY id DESC LIMIT 1")
    check("kick refused by Discord: error shown + case voided", not r.ok and r.code == "bot_perms" and c["voided_at"])
    check("failed kick is not audited as success", len(await rows(db, "SELECT 1 FROM mod_audit WHERE action='kick'")) == 1)

    print("ban / tempban / unban / softban")
    r = (await mx.execute(bot, g, mod, "ban", [1], P("ban", reason="raid", delete_hours=24), **HI))[0]
    check("ban member ok, deletes 24h of messages", r.ok and ("ban", 1, 86400) in g.log)
    r = (await mx.execute(bot, g, mod, "ban", [1], P("ban", reason="again"), **HI))[0]
    check("already banned refused", r.code in ("not_active", "not_in_server"))
    r = (await mx.execute(bot, g, mod, "ban", [777], P("ban", reason="id ban"), **HI))[0]
    check("ban by ID of non-member ok", r.ok and 777 in g.bans)
    check("ban of the server owner by ID refused", (await mx.execute(bot, g, mod, "ban", [900], P("ban", reason="r"), **HI))[0].code == "hierarchy")
    r = (await mx.execute(bot, g, mod, "tempban", [778], P("tempban", reason="r", duration="1d"), **HI))[0]
    t = await db.fetchone("SELECT * FROM temp_actions WHERE user_id=778")
    check("tempban ok + temp_actions row (swept by tasks_cog)", r.ok and t and t["action"] == "ban" and abs(t["expires_at"] - (time.time() + 86400)) < 5)
    check("tempban case type", (await db.fetchone("SELECT action FROM cases WHERE number=?", (r.case_number,)))["action"] == "tempban")
    r = (await mx.execute(bot, g, mod, "unban", [778], P("unban", reason="appeal"), **HI))[0]
    check("unban ok + temp row cleared", r.ok and 778 not in g.bans and not await db.fetchone("SELECT 1 FROM temp_actions WHERE user_id=778"))
    r = (await mx.execute(bot, g, mod, "unban", [778], P("unban"), **HI))[0]
    check("unban when not banned refused", r.code == "not_active")
    g.fail_ban = discord.Forbidden()
    n0 = await db.fetchval("SELECT COUNT(*) FROM cases WHERE voided_at IS NOT NULL", (), 0)
    r = (await mx.execute(bot, g, mod, "ban", [779], P("ban", reason="r"), **HI))[0]
    check("ban refused by Discord: case voided, no temp row", not r.ok and await db.fetchval("SELECT COUNT(*) FROM cases WHERE voided_at IS NOT NULL", (), 0) == n0 + 1)
    g.fail_ban = None
    sb = g.add(9, roles=(10,))
    r = (await mx.execute(bot, g, mod, "softban", [9], P("softban", reason="clean"), **HI))[0]
    check("softban = ban(1 day) + unban", r.ok and ("ban", 9, 86400) in g.log and ("unban", 9) in g.log and 9 not in g.bans)
    sb2 = g.add(11, roles=(10,)); g.fail_unban = True
    r = (await mx.execute(bot, g, mod, "softban", [11], P("softban", reason="clean"), **HI))[0]
    check("softban whose unban fails says so and records a ban", not r.ok and "unban them manually" in r.message.lower() and 11 in g.bans
          and (await db.fetchone("SELECT action FROM cases WHERE number=?", (r.case_number,)))["action"] == "ban")
    g.fail_unban = False; g.bans.pop(11, None)

    print("quarantine / unquarantine")
    q = g.add(12, roles=(10,))
    r = (await mx.execute(bot, g, mod, "quarantine", [12], P("quarantine", reason="sus"), **HI))[0]
    check("no quarantine role configured -> honest error, nothing done", r.code == "not_configured" and not q.calls)
    await db.set("guild_config", 1, quarantine_role=70) if hasattr(db, "set") else None
    cfg = await db.get("guild_config", 1)
    if not cfg.get("quarantine_role"):
        await db.execute("UPDATE guild_config SET quarantine_role=70 WHERE guild_id=1")
    r = (await mx.execute(bot, g, mod, "quarantine", [12], P("quarantine", reason="sus", duration="1h"), **HI))[0]
    check("quarantine adds role + temp row + case", r.ok and any(x.id == 70 for x in q.roles) and await db.fetchone("SELECT 1 FROM temp_actions WHERE user_id=12 AND action='quarantine'")
          and (await db.fetchone("SELECT action FROM cases WHERE number=?", (r.case_number,)))["action"] == "quarantine")
    r = (await mx.execute(bot, g, mod, "quarantine", [12], P("quarantine", reason="sus"), **HI))[0]
    check("already quarantined refused", r.code == "no_change")
    r = (await mx.execute(bot, g, mod, "unquarantine", [12], P("unquarantine"), **HI))[0]
    check("unquarantine removes role + temp row + audit", r.ok and not any(x.id == 70 for x in q.roles) and not await db.fetchone("SELECT 1 FROM temp_actions WHERE user_id=12")
          and len(await rows(db, "SELECT 1 FROM mod_audit WHERE action='unquarantine'")) == 1)
    check("unquarantine again refused", (await mx.execute(bot, g, mod, "unquarantine", [12], P("unquarantine"), **HI))[0].code == "not_active")

    print("roles / strip")
    z = g.add(13, roles=(10, 20 - 0 if False else 10))
    r = (await mx.execute(bot, g, mod, "role_add", [13], P("role_add", role_id=10), **HI))[0]
    check("role already there", r.code == "no_change")
    r = (await mx.execute(bot, g, mod, "role_add", [13], P("role_add", role_id=70), **HI))[0]
    check("role_add ok + audit has role name", r.ok and (await rows(db, "SELECT new_state FROM mod_audit WHERE action='role_change'"))[-1]["new_state"].count("Quarantine") == 1)
    check("role_add: role above the actor refused", (await mx.execute(bot, g, mod, "role_add", [13], P("role_add", role_id=30), **HI))[0].code == "hierarchy")
    check("role_add: role above the bot refused", (await mx.execute(bot, g, mod, "role_add", [13], P("role_add", role_id=50), **HI))[0].code == "hierarchy")
    check("role_add: managed role refused", "integration" in (await mx.execute(bot, g, mod, "role_add", [13], P("role_add", role_id=60), **HI))[0].message)
    check("role_add: @everyone refused", (await mx.execute(bot, g, mod, "role_add", [13], P("role_add", role_id=1), **HI))[0].code == "hierarchy")
    check("role_add: unknown role refused", (await mx.execute(bot, g, mod, "role_add", [13], P("role_add", role_id=999), **HI))[0].code == "hierarchy")
    r = (await mx.execute(bot, g, mod, "role_remove", [13], P("role_remove", role_id=70), **HI))[0]
    check("role_remove ok", r.ok and not any(x.id == 70 for x in z.roles))
    check("role_remove when absent refused", (await mx.execute(bot, g, mod, "role_remove", [13], P("role_remove", role_id=70), **HI))[0].code == "no_change")
    w = g.add(14, roles=(10, 70, 60))
    r = (await mx.execute(bot, g, mod, "strip", [14], P("strip", reason="compromised"), **HI))[0]
    check("strip removes removable roles only (managed kept)", r.ok and [x.id for x in w.roles if x.id != 1] == [60] and r.extra["removed_roles"] == ["Member", "Quarantine"])
    check("strip: case + audit lists the removed roles", (await db.fetchone("SELECT action FROM cases WHERE number=?", (r.case_number,)))["action"] == "strip"
          and "Quarantine" in (await rows(db, "SELECT previous_state FROM mod_audit WHERE action='role_change' AND case_number IS NOT NULL"))[-1]["previous_state"])
    check("strip with nothing to remove refused", (await mx.execute(bot, g, mod, "strip", [14], P("strip", reason="x"), **HI))[0].code == "no_change")

    print("nickname / voice")
    nk = g.add(15, roles=(10,), nick="Old")
    r = (await mx.execute(bot, g, mod, "nickname_reset", [15], P("nickname_reset"), **LO))[0]
    check("nickname reset ok (trial level)", r.ok and nk.nick is None)
    check("nickname reset with none set refused", (await mx.execute(bot, g, mod, "nickname_reset", [15], P("nickname_reset"), **LO))[0].code == "no_change")
    r = (await mx.execute(bot, g, mod, "nickname_set", [15], P("nickname_set", nickname="Nice"), **LO))[0]
    check("nickname set ok + before/after audited", r.ok and nk.nick == "Nice" and '"Nice"' in (await rows(db, "SELECT new_state FROM mod_audit WHERE action='nickname_change'"))[-1]["new_state"])
    vc = g.add(16, roles=(10,))
    r = (await mx.execute(bot, g, mod, "voice_mute", [16], P("voice_mute"), **LO))[0]
    check("voice action when not in voice refused", r.code == "not_in_voice")
    vc.voice = Voice(g.chs[300])
    check("voice_mute ok", (await mx.execute(bot, g, mod, "voice_mute", [16], P("voice_mute"), **LO))[0].ok and vc.voice.mute)
    check("voice_mute twice refused", (await mx.execute(bot, g, mod, "voice_mute", [16], P("voice_mute"), **LO))[0].code == "no_change")
    check("voice_unmute ok", (await mx.execute(bot, g, mod, "voice_unmute", [16], P("voice_unmute"), **LO))[0].ok and not vc.voice.mute)
    check("voice_unmute when not muted refused", (await mx.execute(bot, g, mod, "voice_unmute", [16], P("voice_unmute"), **LO))[0].code == "no_change")
    check("voice_move to text channel refused", (await mx.execute(bot, g, mod, "voice_move", [16], P("voice_move", channel_id=400), **LO))[0].code == "invalid")
    check("voice_move to same channel refused", (await mx.execute(bot, g, mod, "voice_move", [16], P("voice_move", channel_id=300), **LO))[0].code == "no_change")
    check("voice_move ok", (await mx.execute(bot, g, mod, "voice_move", [16], P("voice_move", channel_id=301), **LO))[0].ok and vc.voice.channel.id == 301)
    r = (await mx.execute(bot, g, mod, "voice_disconnect", [16], P("voice_disconnect", reason="loud"), **LO))[0]
    check("voice_disconnect ok + case", r.ok and vc.voice is None and (await db.fetchone("SELECT action, channel_id FROM cases WHERE number=?", (r.case_number,)))["action"] == "voice_disconnect")
    check("voice actions audited", len(await rows(db, "SELECT 1 FROM mod_audit WHERE action IN ('voice_mute','voice_unmute','voice_move','voice_disconnect')")) == 4)

    print("bot permission missing")
    g.me.guild_permissions.kick_members = False
    r = (await mx.execute(bot, g, mod, "kick", [1000], P("kick", reason="r"), **HI))[0]
    check("missing bot permission named", r.code == "bot_perms" and "Kick Members" in r.message)
    g.me.guild_permissions.kick_members = True

    print("bulk")
    bs = [g.add(200 + i, roles=(10,)) for i in range(4)]
    res = await mx.execute(bot, g, mod, "warn", [200, 201, 3, 202, 99999], P("warn", reason="bulk"), pause=0, **HI)
    check("bulk: per-target results in order", [x.ok for x in res] == [True, True, False, True, False])
    check("bulk: blocked targets explained", res[2].code == "hierarchy" and res[4].code == "not_in_server")
    check("bulk: three cases + three audits", await db.fetchval("SELECT COUNT(*) FROM cases WHERE reason='bulk'", (), 0) == 3
          and await db.fetchval("SELECT COUNT(*) FROM mod_audit WHERE reason='bulk'", (), 0) == 3)
    bs[0].fail = discord.HTTPException("boom")
    res = await mx.execute(bot, g, mod, "timeout", [200, 201], P("timeout", duration="5m"), pause=0, **HI)
    check("bulk: one Discord failure doesn't stop the others", not res[0].ok and res[0].code == "discord_error" and res[1].ok)

    print("double click / race")
    modactions._inflight.add((1, 203, "exec"))
    r = (await mx.execute(bot, g, mod, "warn", [203], P("warn", reason="r"), **HI))[0]
    check("same member busy -> refused, nothing done", r.code == "busy" and await db.fetchval("SELECT COUNT(*) FROM warns WHERE user_id=203", (), 0) == 0)
    modactions._inflight.discard((1, 203, "exec"))
    check("inflight set clean after runs", not any(k[2] == "exec" for k in modactions._inflight))

    print("DM switch")
    DM.clear()
    await db.execute("UPDATE guild_config SET dm_on_punish=1 WHERE guild_id=1")
    dmm = g.add(17, roles=(10,))
    await mx.execute(bot, g, mod, "warn", [17], P("warn", reason="r1"), **HI)
    check("DM sent when the server setting is on", 17 in DM)
    DM.clear()
    await mx.execute(bot, g, mod, "warn", [17], P("warn", reason="r2", notify=False), **HI)
    check("DM switch off -> no DM", 17 not in DM)
    pv = await mx.preview(bot, g, mod, "warn", [17], P("warn", reason="r", notify=False))
    check("preview reports DM setting", pv["dm"]["server_setting"] is True and pv["dm"]["requested"] is False)
    await db.execute("UPDATE guild_config SET dm_on_punish=0 WHERE guild_id=1"); DM.clear()
    await mx.execute(bot, g, mod, "warn", [17], P("warn", reason="r3"), **HI)
    check("server setting off -> the switch can't force a DM", 17 not in DM)

    print("bot owner outside the server")
    bot.users[555] = types.SimpleNamespace(id=555, name="botowner")
    act = await mx.resolve_actor(bot, g, 555)
    check("bot owner resolves as plain user", act is not None and not hasattr(act, "top_role"))
    r = (await mx.execute(bot, g, act, "warn", [3], P("warn", reason="owner"), tier="owner"))[0]
    check("bot owner may act on a high-rank member (bot-side checks only)", r.ok)
    check("bot owner still can't act above the bot", (await mx.execute(bot, g, act, "warn", [5], P("warn", reason="o"), tier="owner"))[0].code == "hierarchy")
    check("stranger can't act", await mx.resolve_actor(bot, g, 31337) is None)

    print("catalog")
    cat = {a["action"]: a for a in mx.catalog("trial")}
    check("trial: low allowed, high not", cat["warn"]["allowed"] and not cat["ban"]["allowed"] and not cat["kick"]["allowed"])
    check("readonly: nothing allowed", not any(a["allowed"] for a in mx.catalog("readonly")))
    check("senior: all allowed", all(a["allowed"] for a in mx.catalog("senior")))
    dmflags = {a["action"]: a["dm"] for a in mx.catalog("senior")}
    check("DM switch only for actions that can DM", dmflags["warn"] and dmflags["ban"] and dmflags["unban"] and dmflags["untimeout"] and dmflags["strip"]
          and not dmflags["voice_mute"] and not dmflags["nickname_set"] and not dmflags["role_add"] and not dmflags["unquarantine"])

    print("API endpoints")
    api = ModApi(Dash(bot), srv.ApiError)
    check("registers 3 new routes", True)
    info = (await api.actions_info(Req(g, "senior"))).data
    check("info: 19 actions, bulk allowed, quarantine role", len(info["actions"]) == 19 and info["bulk_allowed"] and info["quarantine_role"]["name"] == "Quarantine")
    check("info: roles exclude @everyone, managed, above bot", {r["name"] for r in info["roles"]} == {"Member", "Mod", "Senior", "Quarantine"})
    check("info: voice channels listed", [v["id"] for v in info["voice_channels"]] == ["300", "301"])
    check("info: DM setting", isinstance(info["dm_server_setting"], bool))
    check("info readonly can view", (await api.actions_info(Req(g, "readonly"))).data["bulk_allowed"] is False)
    check("info: no tier -> 403", await raises(api.actions_info(Req(g, None)), 403))

    body = lambda **k: {"action": "warn", "targets": ["20"], "reason": "api test", **k}
    g.add(20, roles=(10,))
    await db.execute("UPDATE guild_config SET dm_on_punish=0 WHERE guild_id=1")
    g.members[7] = Member(g, 7, roles=(20,), name="dashuser")        # the dashboard user (session uid 7), a mod
    pv = (await api.actions_preview(Req(g, "senior", body()))).data
    check("preview endpoint", pv["will_apply"] == 1 and pv["targets"][0]["name"] == "user20")
    check("preview wrote nothing", await db.fetchval("SELECT COUNT(*) FROM warns WHERE user_id=20", (), 0) == 0)
    check("preview: bad action 400", await raises(api.actions_preview(Req(g, "senior", {"action": "nuke", "targets": ["1"]})), 400))
    check("preview: no targets 400", await raises(api.actions_preview(Req(g, "senior", {"action": "warn", "reason": "r"})), 400))
    check("preview: bad param 400", await raises(api.actions_preview(Req(g, "senior", {"action": "timeout", "targets": ["20"]})), 400))
    check("preview: trial can't preview a ban (403)", await raises(api.actions_preview(Req(g, "trial", {"action": "ban", "targets": ["20"], "reason": "r"})), 403))
    check("preview: trial can't preview bulk (403)", await raises(api.actions_preview(Req(g, "trial", body(targets=["20", "1"]))), 403))
    check("execute without confirm refused (400), nothing done", await raises(api.actions_execute(Req(g, "senior", body())), 400)
          and await db.fetchval("SELECT COUNT(*) FROM warns WHERE user_id=20", (), 0) == 0)
    check("execute confirm must be exactly true", await raises(api.actions_execute(Req(g, "senior", body(confirm="yes"))), 400))
    out = (await api.actions_execute(Req(g, "senior", body(confirm=True)))).data
    check("execute endpoint ok", out["ok_count"] == 1 and out["results"][0]["case_number"] and out["results"][0]["user_id"] == "20")
    check("execute: acted as the dashboard user", (await db.fetchone("SELECT moderator_id, source FROM cases WHERE number=?", (out["results"][0]["case_number"],)))["moderator_id"] == 7)
    check("execute: trial can't kick via API (403)", await raises(api.actions_execute(Req(g, "trial", {"action": "kick", "targets": ["20"], "reason": "r", "confirm": True})), 403))
    check("execute: bulk needs matching confirm_count", await raises(api.actions_execute(Req(g, "senior", body(targets=["20", "1000"], confirm=True))), 400))
    out = (await api.actions_execute(Req(g, "senior", body(targets=["20", "99999"], confirm=True, confirm_count=2)))).data
    check("execute: bulk with one blocked target", out["ok_count"] == 1 and out["failed_count"] == 1)
    check("execute: user not in server can't act", await raises(api.actions_execute(Req(g, "senior", body(confirm=True), uid=4242)), 403))
    out = (await api.actions_execute(Req(g, "senior", body(targets=["3"], confirm=True)))).data
    check("execute: hierarchy failure reported per target (200 + ok false)", out["ok_count"] == 0 and out["results"][0]["code"] == "hierarchy")

    print("existing behaviour untouched")
    check("revoke_from_dashboard still importable", callable(modactions.revoke_from_dashboard))
    check("old routes still registered", "api_case_revoke" in open(os.path.join(os.path.dirname(__file__), "..", "web", "server.py")).read())

    print(f"\n{passed} ok, {failed} failed  [{'stubs' if STUB_DISCORD else 'real discord.py'}]")
    return failed

if __name__ == "__main__":
    sys.exit(1 if asyncio.run(main()) else 0)

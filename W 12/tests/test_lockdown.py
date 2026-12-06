"""Moderation V2 / Phase 7b: lockdown snapshots + safe restore, slowmode, new-member restriction
(utils/lockdown.py, cogs/moderation.apply_lockdown, cogs/antiraid.restrict_new_member, /mod/lockdown API).
Discord/aiohttp are FAKED (stubs.py), SQLite is real.  Run:  python tests/test_lockdown.py"""
import asyncio, json, os, sys, tempfile, time, types
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from modfakes import *  # noqa
from stubs import STUB_DISCORD
import discord
from database import Database
from utils import lockdown as lk, modperms, modauditlog
from web import server as srv
from web.modapi import ModApi

if STUB_DISCORD:                      # shapes the permissive stub can't give: a real Cog base + a Group whose .command() is a no-op decorator
    sys.modules["discord.ext.commands"].Cog = type("Cog", (), {"listener": staticmethod(lambda *a, **k: (lambda f: f)),
                                                               "__init_subclass__": classmethod(lambda cls, **k: None)})
    sys.modules["discord.ext.commands"].Bot = object
    sys.modules["discord.ext"].commands = sys.modules["discord.ext.commands"]
    class _Group:
        def __init__(self, *a, **k): pass
        def command(self, *a, **k): return lambda f: f
    sys.modules["discord.app_commands"].Group = _Group

passed = failed = 0
def check(name, cond, extra=""):
    global passed, failed
    if cond: passed += 1; print("  ok  ", name)
    else: failed += 1; print("  FAIL", name, extra)

class OW:                                   # discord.PermissionOverwrite
    def __init__(self, send=None, other=None): self.send_messages, self.other = send, other
    def is_empty(self): return self.send_messages is None and self.other is None
class LChan(Chan):
    """Text channel with an @everyone overwrite, like discord.TextChannel."""
    def __init__(self, i, name, send=None, other=None, manage=True, slow=0, has_ow=None):
        super().__init__(i, name); self.manage, self.slowmode_delay, self.calls = manage, slow, []
        self.ow = {} if (send is None and other is None and not has_ow) else {"everyone": OW(send, other)}
        self.fail = False; self.manage_channels = manage
    def permissions_for(self, m): return types.SimpleNamespace(manage_roles=self.manage, manage_channels=self.manage_channels)
    def overwrites_for(self, role):
        o = self.ow.get("everyone"); return OW(o.send_messages, o.other) if o else OW()
    async def set_permissions(self, role, overwrite=None, reason=None):
        if self.fail: raise discord.HTTPException("boom")
        self.calls.append(("perm", None if overwrite is None else overwrite.send_messages))
        if overwrite is None: self.ow.pop("everyone", None)
        else: self.ow["everyone"] = OW(overwrite.send_messages, overwrite.other)
    async def edit(self, slowmode_delay=None, reason=None):
        if self.fail: raise discord.HTTPException("boom")
        self.slowmode_delay = slowmode_delay
    def sendv(self): return self.ow["everyone"].send_messages if "everyone" in self.ow else None
class G2(Guild):
    def __init__(self):
        super().__init__(); self.default_role = EVERY; self.chs = {}
    @property
    def text_channels(self): return list(self.chs.values())
    def get_channel(self, i): return self.chs.get(i)

class FakeResp:
    def __init__(self, body=None, text=None, content_type=None, status=200, **k):
        self.body, self.text, self.content_type, self.status, self.headers = body, text, content_type, status, {}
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

def pure_tests():
    print("pure helpers")
    check("prior_of / value_of round trip", [lk.value_of(lk.prior_of(v)) for v in (True, False, None)] == [True, False, None])
    ok = lambda b: lk.validate_newmember(b)
    def bad(b):
        try: lk.validate_newmember(b); return False
        except ValueError: return True
    check("newmember: good body", ok({"enabled": True, "minutes": 30}) == (True, 30) and ok({"enabled": False}) == (False, 10))
    check("newmember: enabled must be a real boolean, unknown field rejected", bad({"enabled": 1, "minutes": 5}) and bad({"minutes": 5}) and bad({"enabled": True, "mins": 5}))
    check("newmember: minutes 1..1440 whole numbers", bad({"enabled": True, "minutes": 0}) and bad({"enabled": True, "minutes": 1441}) and bad({"enabled": True, "minutes": "5"}) and bad({"enabled": True, "minutes": True}) and bad({"enabled": True, "minutes": 2.5}))
    def sbad(v):
        try: lk.slowmode_ok(v); return False
        except ValueError: return True
    check("slowmode: 0..21600 ints only", not sbad(0) and not sbad(21600) and sbad(-1) and sbad(21601) and sbad("5") and sbad(True) and sbad(None))
    check("changed_count adds locked + restored + legacy", lk.changed_count({"locked": 2, "restored": 3, "legacy": 1, "failed": 9}) == 6)

async def main():
    pure_tests()
    db = Database(os.path.join(tempfile.mkdtemp(), "t.db")); await db.connect()
    g = G2(); bot = Bot(db, g); bot.user = Obj(5000); bot.get_cog = lambda n: None
    def mk():
        g.chs.clear()
        for c in (LChan(10, "general"),                       # neutral
                  LChan(11, "chat-open", send=True),          # explicit allow
                  LChan(12, "announcements", send=False),     # read-only before the lockdown
                  LChan(13, "rules", other=True),             # has an overwrite with another permission, send neutral
                  LChan(14, "no-perm", manage=False)):
            g.chs[c.id] = c
    mk()
    g.add(100, "boss", [g.r_admin])

    print("schema")
    cols = {r["name"] for r in await db.fetchall("PRAGMA table_info(lockdown_snapshots)")}
    check("lockdown_snapshots exists", {"guild_id", "channel_id", "prior", "locked_at", "locked_by", "source", "reason"} <= cols)
    check("newmember_restriction exists", {"guild_id", "enabled", "minutes"} <= {r["name"] for r in await db.fetchall("PRAGMA table_info(newmember_restriction)")})
    await db.connect()
    check("schema is idempotent", await db.fetchval("SELECT COUNT(*) FROM lockdown_snapshots", (), 0) == 0)

    print("lock: saves what each channel had")
    res = await lk.lock(db, g, g.text_channels, actor_id=100, source="dashboard", reason="raid")
    check("counts: 3 locked, 1 already read-only, 1 no permission", (res["locked"], res["already_denied"], res["no_permission"], res["failed"]) == (3, 1, 1, 0), str(res))
    snap = {r["channel_id"]: r["prior"] for r in await lk.snapshots(db, 1)}
    check("snapshots: neutral / allow / neutral; read-only and no-perm channels NOT recorded", snap == {10: "neutral", 11: "allow", 13: "neutral"}, str(snap))
    check("locked channels now deny @everyone; read-only one untouched; no-perm one untouched",
          [g.chs[i].sendv() for i in (10, 11, 12, 13, 14)] == [False, False, False, False, None] and not g.chs[12].calls and not g.chs[14].calls)
    check("the other permission on #rules survives the lock", g.chs[13].ow["everyone"].other is True)
    st = await lk.status(db, 1)
    check("status: active, 3 channels, who and why", st["active"] and st["locked_count"] == 3 and st["by"] == 100 and st["source"] == "dashboard" and st["reason"] == "raid")
    res2 = await lk.lock(db, g, g.text_channels, actor_id=101, source="command", reason="again")
    check("locking again changes nothing and keeps the ORIGINAL snapshot", res2["locked"] == 0 and res2["already_locked"] == 3 and {r["channel_id"]: r["prior"] for r in await lk.snapshots(db, 1)} == snap)

    print("unlock: puts exactly the old value back")
    res = await lk.unlock(db, g, reason="over")
    check("3 restored, nothing else", (res["restored"], res["left_alone"], res["gone"], res["failed"]) == (3, 0, 0, 0), str(res))
    check("#general (was neutral, no overwrite at all) -> overwrite removed again", "everyone" not in g.chs[10].ow)
    check("#chat-open (explicit allow) -> allow again (the old code made it neutral)", g.chs[11].sendv() is True)
    check("#announcements (read-only) is STILL read-only (the old code made it writable)", g.chs[12].sendv() is False)
    check("#rules keeps its other permission and send is neutral again", g.chs[13].ow["everyone"].other is True and g.chs[13].sendv() is None)
    check("snapshots deleted after restore", await lk.snapshots(db, 1) == [] and not (await lk.status(db, 1))["active"])

    print("unlock edge cases")
    mk()
    await lk.lock(db, g, g.text_channels, actor_id=100, source="command", reason="x")
    g.chs[10].ow["everyone"] = OW(True)                    # a moderator opened #general by hand during the lockdown
    del g.chs[13]                                          # #rules deleted during the lockdown
    g.chs[11].fail = True                                  # Discord refuses on #chat-open
    res = await lk.unlock(db, g, reason="x")
    check("hand-changed channel left alone, deleted channel dropped, failing channel reported", (res["restored"], res["left_alone"], res["gone"], res["failed"]) == (0, 1, 1, 1), str(res))
    check("manual change was NOT overwritten", g.chs[10].sendv() is True)
    rest = {r["channel_id"] for r in await lk.snapshots(db, 1)}
    check("only the failed channel keeps its snapshot (retry possible)", rest == {11}, str(rest))
    g.chs[11].fail = False
    res = await lk.unlock(db, g, reason="retry")
    check("retry restores it", res["restored"] == 1 and g.chs[11].sendv() is True and await lk.snapshots(db, 1) == [])

    print("lock failure rolls its snapshot back")
    mk(); g.chs[10].fail = True
    res = await lk.lock(db, g, [g.chs[10]], actor_id=1, source="command", reason="x")
    check("Discord refuses: counted as failed, no dangling snapshot", res["failed"] == 1 and res["locked"] == 0 and await lk.snapshots(db, 1) == [])

    print("unlock with permissions missing keeps the snapshot")
    mk(); await lk.lock(db, g, [g.chs[10]], actor_id=1, source="command", reason="x")
    g.chs[10].manage = False
    res = await lk.unlock(db, g, reason="x")
    check("no_permission counted, snapshot kept", res["no_permission"] == 1 and len(await lk.snapshots(db, 1)) == 1)
    g.chs[10].manage = True; await lk.unlock(db, g, reason="x")

    print("unlock limited to one channel")
    mk(); await lk.lock(db, g, g.text_channels, actor_id=1, source="command", reason="x")
    res = await lk.unlock(db, g, channel_ids=[11], reason="x")
    check("only that channel restored, the rest stay locked", res["restored"] == 1 and g.chs[11].sendv() is True and g.chs[10].sendv() is False and {r["channel_id"] for r in await lk.snapshots(db, 1)} == {10, 13})
    await lk.unlock(db, g, reason="x")

    print("no snapshots at all (a lockdown made by the OLD code)")
    mk()
    for i in (10, 12): g.chs[i].ow["everyone"] = OW(False)
    res = await lk.unlock(db, g, reason="timer")
    check("automatic unlock with no snapshot touches NOTHING (an unlock timer can't wipe read-only channels)", res["legacy"] == 0 and g.chs[10].sendv() is False and g.chs[12].sendv() is False)
    res = await lk.unlock(db, g, reason="/lockdown off", legacy_reset=True)
    check("a person typing /lockdown off gets the old behaviour (reset denied channels)", res["legacy"] == 2 and g.chs[10].sendv() is None and g.chs[12].sendv() is None)

    print("concurrency: two lockdowns at once")
    mk()
    r1, r2 = await asyncio.gather(lk.lock(db, g, g.text_channels, actor_id=1, source="command", reason="a"), lk.lock(db, g, g.text_channels, actor_id=2, source="dashboard", reason="b"))
    check("exactly one of them locked the channels; snapshots hold the TRUE original values", r1["locked"] + r2["locked"] == 3 and {r["channel_id"]: r["prior"] for r in await lk.snapshots(db, 1)} == {10: "neutral", 11: "allow", 13: "neutral"})
    await lk.unlock(db, g, reason="x")
    check("and unlock restores them", g.chs[11].sendv() is True and g.chs[12].sendv() is False)

    print("Moderacion.apply_lockdown (the function /lockdown and anti-raid call)")
    try:
        from cogs import moderation as cm
        fake = types.SimpleNamespace(bot=bot)
        mk()
        n = await cm.Moderation.apply_lockdown(fake, g, True, "Anti-raid", source="antiraid")
        check("returns the number of channels changed (3) and records source", n == 3 and {r["source"] for r in await lk.snapshots(db, 1)} == {"antiraid"}, str(n))
        n = await cm.Moderation.apply_lockdown(fake, g, False, "Anti-raid: fin del bloqueo", source="antiraid")
        check("unlock returns 3 and restores the old values", n == 3 and g.chs[11].sendv() is True and g.chs[12].sendv() is False)
        n = await cm.Moderation.apply_lockdown(fake, g, False, "timer again", source="antiraid")
        check("second unlock (e.g. timer after a manual unlock) = 0, harmless", n == 0 and g.chs[12].sendv() is False)
    except Exception as e:
        check("cogs.moderation importable with stubs", False, repr(e))

    print("API: view")
    api = ModApi(Dash(bot), srv.ApiError)
    R = lambda tier, **k: Req(g, tier, **k)
    for r in (g.r_quar,): pass
    await db.get("guild_config", 1); await db.set("guild_config", 1, quarantine_role=g.r_quar.id)
    await db.get("antiraid_config", 1)
    mk()
    st_, d = await call(api.lockdown_get(R("readonly")))
    check("readonly staff can read, cannot use or manage", st_ == 200 and d["can_use"] is False and d["can_manage"] is False and d["lockdown"]["active"] is False)
    check("channels listed with string ids, slowmode, read_only flag", [c["id"] for c in d["channels"]] == ["10", "11", "12", "13", "14"] and next(c for c in d["channels"] if c["id"] == "12")["read_only"] is True)
    check("raid summary present; new-member default off 10 min", d["raid"]["enabled"] is False and d["newmember"]["enabled"] is False and d["newmember"]["minutes"] == 10)
    check("channel without Manage Roles flagged", next(c for c in d["channels"] if c["id"] == "14")["can_lock"] is False)
    st_, d = await call(api.lockdown_get(R("senior")))
    check("senior: can_use yes, can_manage no (admin only)", d["can_use"] is True and d["can_manage"] is False)

    print("API: lock / unlock")
    st_, d = await call(api.lockdown_lock(R("moderator", body={"scope": "server", "confirm": True})))
    check("moderator cannot lock (needs senior)", st_ == 403)
    check("bad / missing scope 400", (await call(api.lockdown_lock(R("senior", body={}))))[0] == 400 and (await call(api.lockdown_lock(R("senior", body={"scope": "all"}))))[0] == 400)
    check("server lock without confirm refused", (await call(api.lockdown_lock(R("senior", body={"scope": "server"}))))[0] == 400 and await lk.snapshots(db, 1) == [])
    check("reason too long refused", (await call(api.lockdown_lock(R("senior", body={"scope": "server", "confirm": True, "reason": "x" * 201}))))[0] == 400)
    st_, d = await call(api.lockdown_lock(R("senior", body={"scope": "server", "confirm": True, "reason": "raid wave"})))
    check("server lock ok: 3 locked, view shows active lockdown", st_ == 200 and d["result"]["locked"] == 3 and d["view"]["lockdown"]["active"] and d["view"]["lockdown"]["locked_count"] == 3 and d["view"]["lockdown"]["by"] == "100", str(d)[:300])
    check("view lists locked channels with their prior value", {x["id"]: x["prior"] for x in d["view"]["locked"]} == {"10": "neutral", "11": "allow", "13": "neutral"})
    row = await db.fetchone("SELECT * FROM mod_audit WHERE action='server_lockdown'")
    check("audited as server_lockdown with reason and result", row and row["reason"] == "raid wave" and json.loads(row["new_state"])["locked"] == 3 and row["source"] == "dashboard")
    st_, d = await call(api.lockdown_lock(R("senior", body={"scope": "channel", "channel_id": "10"})))
    check("locking an already locked channel -> 409", st_ == 409)
    st_, d = await call(api.lockdown_lock(R("senior", body={"scope": "channel", "channel_id": "12"})))
    check("locking a read-only channel -> 409 with a clear message", st_ == 409 and "already" in d["error"].lower())
    check("unknown channel 404, junk id 400", (await call(api.lockdown_lock(R("senior", body={"scope": "channel", "channel_id": "999"}))))[0] == 404 and (await call(api.lockdown_lock(R("senior", body={"scope": "channel", "channel_id": "abc"}))))[0] == 400)
    check("single-channel unlock of a channel with no snapshot -> 409", (await call(api.lockdown_unlock(R("senior", body={"scope": "channel", "channel_id": "12"}))))[0] == 409)
    st_, d = await call(api.lockdown_unlock(R("senior", body={"scope": "channel", "channel_id": "11"})))
    check("single-channel unlock restores that one only", st_ == 200 and d["result"]["restored"] == 1 and g.chs[11].sendv() is True and g.chs[10].sendv() is False and d["view"]["lockdown"]["locked_count"] == 2)
    check("channel_unlock audited with the channel as target", (await db.fetchone("SELECT * FROM mod_audit WHERE action='channel_unlock'"))["target_id"] == 11)
    check("server unlock needs confirm", (await call(api.lockdown_unlock(R("senior", body={"scope": "server"}))))[0] == 400)
    st_, d = await call(api.lockdown_unlock(R("moderator", body={"scope": "server", "confirm": True})))
    check("moderator cannot unlock", st_ == 403)
    st_, d = await call(api.lockdown_unlock(R("senior", body={"scope": "server", "confirm": True})))
    check("server unlock restores the rest; message says so", st_ == 200 and d["result"]["restored"] == 2 and "restored 2" in d["message"] and not d["view"]["lockdown"]["active"] and g.chs[12].sendv() is False, str(d)[:300])
    check("server unlock when nothing is locked -> 409", (await call(api.lockdown_unlock(R("senior", body={"scope": "server", "confirm": True}))))[0] == 409)
    st_, d = await call(api.lockdown_lock(R("senior", body={"scope": "channel", "channel_id": "10"})))
    check("single channel lock ok + audited as channel_lock", st_ == 200 and g.chs[10].sendv() is False and (await db.fetchone("SELECT * FROM mod_audit WHERE action='channel_lock'"))["target_name"] == "#general")
    await lk.unlock(db, g, reason="x")
    mk()
    for c in g.text_channels: c.manage = False
    st_, d = await call(api.lockdown_lock(R("senior", body={"scope": "server", "confirm": True})))
    check("bot cannot manage any channel -> 502, nothing audited as a lockdown", st_ == 502 and await db.fetchval("SELECT COUNT(*) FROM mod_audit WHERE action='server_lockdown'", (), 0) == 1)
    mk()

    print("API: slowmode")
    S = lambda tier, body: call(api.lockdown_slowmode(R(tier, body=body)))
    check("moderator cannot change slowmode", (await S("moderator", {"channel_id": "10", "seconds": 5}))[0] == 403)
    for bad in ({"channel_id": "10", "seconds": -1}, {"channel_id": "10", "seconds": 21601}, {"channel_id": "10", "seconds": "5"}, {"channel_id": "10"}, {"seconds": 5}, {"channel_id": "nope", "seconds": 5}):
        check(f"slowmode body {bad} rejected 400", (await S("senior", bad))[0] == 400)
    check("unknown channel 404", (await S("senior", {"channel_id": "999", "seconds": 5}))[0] == 404)
    st_, d = await S("senior", {"channel_id": "10", "seconds": 30, "reason": "spam wave"})
    check("slowmode set; view shows it", st_ == 200 and g.chs[10].slowmode_delay == 30 and next(c for c in d["view"]["channels"] if c["id"] == "10")["slowmode"] == 30)
    row = await db.fetchone("SELECT * FROM mod_audit WHERE action='slowmode_change'")
    check("audited with previous and new seconds", row and json.loads(row["previous_state"]) == {"seconds": 0} and json.loads(row["new_state"]) == {"seconds": 30} and row["target_id"] == 10)
    check("same value again -> 409 (no empty audit rows)", (await S("senior", {"channel_id": "10", "seconds": 30}))[0] == 409 and await db.fetchval("SELECT COUNT(*) FROM mod_audit WHERE action='slowmode_change'", (), 0) == 1)
    check("0 turns it off", (await S("senior", {"channel_id": "10", "seconds": 0}))[0] == 200 and g.chs[10].slowmode_delay == 0)
    g.chs[11].manage_channels = False
    check("bot lacking Manage Channels -> 400", (await S("senior", {"channel_id": "11", "seconds": 5}))[0] == 400)
    g.chs[10].fail = True
    st_, d = await S("senior", {"channel_id": "10", "seconds": 9})
    check("Discord refuses -> 502, nothing audited", st_ == 502 and await db.fetchval("SELECT COUNT(*) FROM mod_audit WHERE action='slowmode_change'", (), 0) == 2)
    g.chs[10].fail = False

    print("API: new-member restriction")
    N = lambda tier, body: call(api.lockdown_newmember(R(tier, body=body)))
    check("senior cannot change it (admin only, locked)", (await N("senior", {"enabled": True, "minutes": 10}))[0] == 403)
    check("override cannot lower it below admin", modperms.min_tier_for("raid.manage", {"raid.manage": "trial"}) == "admin")
    check("bad bodies 400", (await N("admin", {"enabled": "yes", "minutes": 10}))[0] == 400 and (await N("admin", {"enabled": True, "minutes": 0}))[0] == 400 and (await N("admin", {"minutes": 5}))[0] == 400)
    await db.set("guild_config", 1, quarantine_role=None)
    st_, d = await N("admin", {"enabled": True, "minutes": 15})
    check("enabling without a quarantine role is refused with the reason", st_ == 400 and "quarantine" in d["error"].lower())
    st_, d = await N("admin", {"enabled": False, "minutes": 15})
    check("saving it OFF without a role is fine", st_ == 200 and d["view"]["newmember"]["enabled"] is False and d["view"]["newmember"]["minutes"] == 15)
    await db.set("guild_config", 1, quarantine_role=g.r_high.id)         # above the bot (45 > bot 40)
    check("quarantine role above the bot refused", (await N("admin", {"enabled": True, "minutes": 15}))[0] == 400)
    await db.set("guild_config", 1, quarantine_role=g.r_quar.id)
    st_, d = await N("admin", {"enabled": True, "minutes": 20})
    check("enabled: saved and shown, role name returned", st_ == 200 and d["view"]["newmember"]["enabled"] and d["view"]["newmember"]["minutes"] == 20 and d["view"]["newmember"]["role_name"] == "Quarantine" and d["view"]["newmember"]["problem"] is None)
    row = await db.fetchone("SELECT * FROM mod_audit WHERE action='newmember_restriction' ORDER BY id DESC")
    check("audited with previous and new state", row and json.loads(row["new_state"]) == {"enabled": True, "minutes": 20} and json.loads(row["previous_state"]) == {"enabled": False, "minutes": 15})
    n0 = await db.fetchval("SELECT COUNT(*) FROM mod_audit WHERE action='newmember_restriction'", (), 0)
    await N("admin", {"enabled": True, "minutes": 20})
    check("saving an unchanged value writes no audit row", await db.fetchval("SELECT COUNT(*) FROM mod_audit WHERE action='newmember_restriction'", (), 0) == n0)

    print("join listener (cogs/antiraid.restrict_new_member)")
    try:
        from cogs import antiraid as ca
        class Cog: pass
        fake = types.SimpleNamespace(bot=bot)
        newm = g.add(300, "newbie")
        await ca.AntiRaid.restrict_new_member(fake, newm)
        row = await db.fetchone("SELECT * FROM temp_actions WHERE user_id=300")
        check("new member gets the quarantine role + a 'newmember' timer of 20 minutes", g.r_quar in newm.roles and row and row["action"] == "newmember" and 1150 < row["expires_at"] - int(time.time()) <= 1200, str(row))
        bot_m = g.add(301, "somebot"); bot_m.bot = True
        await ca.AntiRaid.restrict_new_member(fake, bot_m)
        check("bots are skipped", g.r_quar not in bot_m.roles)
        again = g.add(302, "has-role", [g.r_quar])
        await ca.AntiRaid.restrict_new_member(fake, again)
        check("someone who already has the role (raid logic got there first) gets no extra timer", await db.fetchval("SELECT COUNT(*) FROM temp_actions WHERE user_id=302", (), 0) == 0)
        await db.set("newmember_restriction", 1, enabled=0) if False else await lk.save_newmember(db, 1, False, 20, 100)
        off = g.add(303, "off")
        await ca.AntiRaid.restrict_new_member(fake, off)
        check("disabled: nothing happens", g.r_quar not in off.roles)
        await lk.save_newmember(db, 1, True, 20, 100)
        await db.set("guild_config", 1, quarantine_role=None)
        nr = g.add(304, "norole")
        await ca.AntiRaid.restrict_new_member(fake, nr)
        check("no quarantine role configured: nothing happens, no crash", not nr.calls)
        await db.set("guild_config", 1, quarantine_role=g.r_quar.id)
        broken = g.add(305, "broken"); broken.fail = discord.HTTPException
        await ca.AntiRaid.restrict_new_member(fake, broken)
        check("Discord error: no timer row left behind", await db.fetchval("SELECT COUNT(*) FROM temp_actions WHERE user_id=305", (), 0) == 0)
    except Exception as e:
        check("cogs.antiraid importable with stubs", False, repr(e))

    print("staff quarantine replaces the new-member timer (utils/modexec)")
    src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "utils", "modexec.py")).read()
    check("modexec deletes the 'newmember' timer on quarantine and unquarantine", src.count("'newmember'") >= 2)
    src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cogs", "tasks_cog.py")).read()
    check("expiry loop removes the role for 'newmember' rows too (source check, loop itself not run)", 'in ("quarantine", "newmember")' in src)

    print("audit actions + capabilities registered")
    check("audit actions exist", all(a in modauditlog.ACTIONS for a in ("slowmode_change", "newmember_restriction", "server_lockdown", "server_unlock", "channel_lock", "channel_unlock")))
    check("lockdown.use stays senior and overridable; raid.manage admin and locked", modperms.CAPS["lockdown.use"][0] == "senior" and modperms.min_tier_for("lockdown.use", {"lockdown.use": "moderator"}) == "moderator" and "raid.manage" in modperms.LOCKED_CAPS)

    print(f"\n{passed} ok, {failed} failed" + ("  [stubs]" if STUB_DISCORD else ""))
    sys.exit(1 if failed else 0)
asyncio.run(main())

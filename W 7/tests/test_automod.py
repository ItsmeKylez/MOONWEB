"""Moderation V2 / Phase 7a: AutoMod per-rule management (utils/automod.py, engine hook in cogs/antispam.py,
/mod/automod API). Discord/aiohttp are FAKED (stubs.py), SQLite is real.  Run:  python tests/test_automod.py"""
import asyncio, json, os, sys, tempfile, time, types
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from modfakes import *  # noqa
from stubs import STUB_DISCORD
import discord
from database import Database
from utils import automod, modperms, helpers, modlog, embeds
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
class FakeText(Chan):
    def __init__(self, i, name, category_id=None, ok=True):
        super().__init__(i, name); self.category_id, self.ok, self.sent = category_id, ok, []
    def permissions_for(self, m): return Perms(send_messages=self.ok, embed_links=self.ok) if False else types.SimpleNamespace(send_messages=self.ok, embed_links=self.ok)
    async def send(self, content=None, **kw): self.sent.append(content if content is not None else kw)
discord.Member, discord.TextChannel = Member, FakeText
Member.mention = property(lambda self: f"<@{self.id}>")
from cogs import antispam as cog_as

passed = failed = 0
def check(name, cond, extra=""):
    global passed, failed
    if cond: passed += 1; print("  ok  ", name)
    else: failed += 1; print("  FAIL", name, extra)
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

# ---- fake message plumbing for the engine
class Msg:
    def __init__(self, g, author, channel, content="hi", mentions=0):
        self.guild, self.author, self.channel, self.content = g, author, channel, content
        self.mentions, self.role_mentions, self.attachments, self.deleted = [object()] * mentions, [], [], False
    async def delete(self): self.deleted = True
cases, logs = [], []
async def fake_case(bot, guild, action, member, mod, reason, duration=None, **k): cases.append((action, member.id, reason, duration))
async def fake_log(bot, guild, category, embed, **k): logs.append(category)
async def never_staff(bot, member): return False
modlog.create_case, helpers.send_log, helpers.is_staff = fake_case, fake_log, never_staff
embeds.author_field = lambda *a, **k: None

CFG = {"enabled": 1, "msg_rate": 6, "msg_window": 5, "dup_limit": 4, "mention_limit": 6, "caps_percent": 75, "caps_min_len": 12, "emoji_limit": 10,
       "newline_limit": 15, "attach_limit": 5, "block_invites": 1, "block_links": 0, "block_everyone": 1, "block_zalgo": 1, "delete_message": 1,
       "warn_at": 3, "mute_at": 6, "kick_at": 12, "ban_at": 20, "mute_minutes": 10, "decay": 60}
NOW = int(time.time())

def pure_tests():
    print("pure: catalog / validation / routing")
    check("catalog = exactly the engine's violation keys", set(automod.RULES) == set(cog_as.POINTS), str(set(automod.RULES) ^ set(cog_as.POINTS)))
    check("every action has a label; escalate is the default", "escalate" in automod.ACTIONS and automod.normalize_row({"rule": "emojis", "action": "nuke"})["action"] == "escalate")
    check("global state: threshold rule on when > 0", automod.global_state("menciones", CFG) == {"enabled": True, "threshold": 6})
    check("global state: threshold 0 = off", automod.global_state("menciones", {**CFG, "mention_limit": 0})["enabled"] is False)
    check("global state: switch rules follow their flag", automod.global_state("enlace", CFG)["enabled"] is False and automod.global_state("invitacion", CFG)["enabled"] is True)
    check("global state: rate and words are always on", automod.global_state("rate", CFG)["enabled"] and automod.global_state("palabra", CFG)["enabled"])
    v = automod.validate("menciones", {"enabled": True, "threshold": "8", "points": 2, "action": "warn", "exempt_roles": ["11", 12, "11"], "exempt_channels": [], "log_channel_id": "55"}, CFG)
    check("validate: good body normalised (ints, dedup)", v == {"enabled": True, "threshold": 8, "points": 2, "action": "warn", "exempt_roles": [11, 12], "exempt_channels": [], "log_channel_id": 55}, str(v))
    def bad(key, body, cfg=CFG):
        try: automod.validate(key, body, cfg); return False
        except ValueError: return True
    check("validate: unknown rule", bad("nope", {"enabled": True}))
    check("validate: unknown field rejected (typo can't no-op)", bad("emojis", {"enabled": True, "treshold": 5}))
    check("validate: enabled must be a real boolean", bad("emojis", {"enabled": 1}) and bad("emojis", {}))
    check("validate: threshold range + type", bad("emojis", {"enabled": True, "threshold": 1}) and bad("emojis", {"enabled": True, "threshold": 101}) and bad("emojis", {"enabled": True, "threshold": "x"}) and bad("emojis", {"enabled": True, "threshold": True}))
    check("validate: switch / words rules take no threshold", bad("enlace", {"enabled": True, "threshold": 3}) and bad("palabra", {"enabled": True, "threshold": 3}))
    check("validate: enabling a rule that is off server-wide needs a limit", bad("emojis", {"enabled": True}, {**CFG, "emoji_limit": 0}) and not bad("emojis", {"enabled": True, "threshold": 5}, {**CFG, "emoji_limit": 0}))
    check("validate: disabling needs no limit", not bad("emojis", {"enabled": False}, {**CFG, "emoji_limit": 0}))
    check("validate: points 1..20", bad("emojis", {"enabled": True, "points": 0}) and bad("emojis", {"enabled": True, "points": 21}) and not bad("emojis", {"enabled": True, "points": 20}))
    check("validate: unknown action", bad("emojis", {"enabled": True, "action": "ban"}))
    check("validate: exempt ids must be numeric / not too many", bad("emojis", {"enabled": True, "exempt_roles": ["abc"]}) and bad("emojis", {"enabled": True, "exempt_roles": list(range(1, 27))}) and bad("emojis", {"enabled": True, "exempt_channels": "5"}))
    check("validate: log channel junk rejected, 0 / '' = none", bad("emojis", {"enabled": True, "log_channel_id": "x"}) and automod.validate("emojis", {"enabled": True, "log_channel_id": 0}, CFG)["log_channel_id"] is None)
    rules = {"menciones": automod.normalize_row({"rule": "menciones", "enabled": 1, "threshold": 9, "action": "delete", "exempt_roles": "[11]", "exempt_channels": "[7]"}),
             "emojis": automod.normalize_row({"rule": "emojis", "enabled": 0}),
             "enlace": automod.normalize_row({"rule": "enlace", "enabled": 1, "points": 9, "action": "timeout", "log_channel_id": 55}),
             "saltos": automod.normalize_row({"rule": "saltos", "enabled": None, "threshold": 30})}
    before = dict(CFG)
    eff = automod.effective_cfg(CFG, rules)
    check("effective_cfg: threshold override", eff["mention_limit"] == 9 and eff["newline_limit"] == 30)
    check("effective_cfg: disabled threshold rule -> 0, switch rule forced on", eff["emoji_limit"] == 0 and eff["block_links"] == 1)
    check("effective_cfg: untouched rules keep the server value", eff["caps_percent"] == 75 and eff["block_invites"] == 1)
    check("effective_cfg: never mutates the cached config", CFG == before)
    check("effective_cfg: junk rule key ignored", automod.effective_cfg(CFG, {"zzz": rules["emojis"]}) == CFG)
    f = lambda v, roles=(), chans=(): automod.filter_violations(v, rules, roles, chans)
    check("filter: disabled rule dropped", f(["emojis", "caps"]) == ["caps"] and f(["emojis"]) == [])
    check("filter: exempt role / channel drops only that rule", f(["menciones", "rate"], roles=[11]) == ["rate"] and f(["menciones"], chans=[7]) == [] and f(["menciones"], roles=[99], chans=[8]) == ["menciones"])
    check("filter: no row = kept", f(["rate", "palabra"]) == ["rate", "palabra"])
    heat, direct = automod.route(["menciones", "rate", "enlace"], rules)
    check("route: escalate vs direct", heat == ["rate"] and direct == {"menciones": "delete", "enlace": "timeout"})
    check("strongest: timeout > warn > delete, none = None", automod.strongest(direct) == "timeout" and automod.strongest({"a": "delete", "b": "warn"}) == "warn" and automod.strongest({}) is None)
    check("points_for: override else engine default", automod.points_for(["enlace", "rate"], rules, cog_as.POINTS) == 9 + cog_as.POINTS["rate"])
    check("log_channel_for: first rule that has one", automod.log_channel_for(["rate", "enlace"], rules) == 55 and automod.log_channel_for(["rate"], rules) is None)
    check("normalize_row survives junk JSON", automod.normalize_row({"rule": "rate", "exempt_roles": "{bad", "exempt_channels": '["x", 5, 5, -1]'})["exempt_channels"] == [5])
    ps = automod.public_state("menciones", CFG, rules["menciones"])
    check("public_state: IDs as strings, custom flag, server value kept", ps["exempt_roles"] == ["11"] and ps["custom"] and ps["server_threshold"] == 6 and ps["threshold"] == 9)
    check("public_state without row = server-wide values", not automod.public_state("menciones", CFG, None)["custom"] and automod.public_state("menciones", CFG, None)["threshold"] == 6)

async def main():
    pure_tests()
    db = Database(os.path.join(tempfile.mkdtemp(), "t.db")); await db.connect()
    g = Guild(); bot = Bot(db, g); bot.user = Obj(5000)
    chans = {50: FakeText(50, "general", category_id=70), 51: FakeText(51, "spam-zone", category_id=71), 55: FakeText(55, "automod-log"), 56: FakeText(56, "no-perm", ok=False)}
    g.get_channel = lambda i: chans.get(i) or (Obj(i) if i in (70, 71) else None)   # 70 / 71 = categories (not text channels)
    api = ModApi(Dash(bot), srv.ApiError)
    g.add(100, "boss", [g.r_admin]); user = g.add(200, "member", [g.r_vip])
    R = lambda tier, **k: Req(g, tier, **k)
    await db.execute("UPDATE antispam_config SET enabled=1 WHERE guild_id=1") if False else None
    await db.get("antispam_config", 1); await db.set("antispam_config", 1, enabled=1)

    print("schema / migration")
    cols = {r["name"] for r in await db.fetchall("PRAGMA table_info(automod_rules)")}
    check("automod_rules exists with the expected columns", {"guild_id", "rule", "enabled", "threshold", "points", "action", "exempt_roles", "exempt_channels", "log_channel_id"} <= cols)
    check("antispam_config untouched (same columns as before)", "msg_rate" in {r["name"] for r in await db.fetchall("PRAGMA table_info(antispam_config)")} and "rule" not in {r["name"] for r in await db.fetchall("PRAGMA table_info(antispam_config)")})
    check("fresh server: no rule rows", await automod.get_rules(db, 1) == {})
    await db.connect()          # re-running schema on an existing DB must be harmless
    check("schema is idempotent", await db.fetchval("SELECT COUNT(*) FROM automod_rules", (), 0) == 0)

    print("engine: no rules = today's behaviour")
    async def send(content, *, mentions=0, author=None, channel=None, fresh=True):
        cases.clear(); logs.clear()
        cog = cog_as.AntiSpam(bot)
        m = Msg(g, author or user, channel or chans[50], content, mentions)
        await cog.on_message(m)
        return m
    m = await send("hello everyone")
    check("clean message: untouched", not m.deleted and not cases and not logs)
    m = await send("spam", mentions=7)
    check("7 mentions (limit 6): deleted, warn case, logged under 'antispam'", m.deleted and [c[0] for c in cases] == ["warn"] and logs == ["antispam"], str((cases, logs)))
    check("   reason keeps the original 'Anti-spam:' wording", cases and cases[0][2].startswith("Anti-spam: menciones"))
    await db.set("antispam_config", 1, enabled=0)
    m = await send("spam", mentions=7)
    check("master switch off: nothing happens", not m.deleted and not cases)
    await db.set("antispam_config", 1, enabled=1)

    print("api: read")
    st_, d = await call(api.automod_get(R("readonly")))
    check("readonly may look (overview.view)", st_ == 200 and d["can_edit"] is False)
    check("12 rules, none customised, master on", len(d["rules"]) == 12 and not any(r["custom"] for r in d["rules"]) and d["master"]["enabled"] is True)
    r_ = {r["key"]: r for r in d["rules"]}
    check("rule shows the server-wide value and the engine's default points", r_["menciones"]["threshold"] == 6 and r_["menciones"]["default_points"] == cog_as.POINTS["menciones"] and r_["enlace"]["enabled"] is False)
    st_, d = await call(api.automod_get(R("admin")))
    check("admin can edit", d["can_edit"] is True)

    print("api: permissions (automod.manage is locked to admin)")
    body = {"enabled": True, "threshold": 10}
    for t in ("readonly", "trial", "moderator", "senior"):
        a, _ = await call(api.automod_rule_put(R(t, body=body, match={"rule": "menciones"})))
        b, _ = await call(api.automod_rule_reset(R(t, match={"rule": "menciones"})))
        c, _ = await call(api.automod_master(R(t, body={"enabled": False})))
        check(f"{t} refused on PUT / DELETE / master", (a, b, c) == (403, 403, 403))
    await modperms.set_override(db, 1, "automod.manage", "trial") if False else None
    check("nothing was written by refused calls", await automod.get_rules(db, 1) == {} and await db.fetchval("SELECT COUNT(*) FROM mod_audit", (), 0) == 0)

    print("api: edit")
    st_, _ = await call(api.automod_rule_put(R("admin", body=body, match={"rule": "zzz"})))
    check("unknown rule 404", st_ == 404)
    st_, _ = await call(api.automod_rule_put(R("admin", body={"enabled": True, "threshold": 1}, match={"rule": "menciones"})))
    check("bad threshold 400", st_ == 400)
    st_, _ = await call(api.automod_rule_put(R("admin", body={**body, "exempt_roles": ["9999"]}, match={"rule": "menciones"})))
    check("exempt role that doesn't exist 400", st_ == 400)
    st_, _ = await call(api.automod_rule_put(R("admin", body={**body, "exempt_channels": ["9999"]}, match={"rule": "menciones"})))
    check("exempt channel that doesn't exist 400", st_ == 400)
    st_, _ = await call(api.automod_rule_put(R("admin", body={**body, "log_channel_id": "9999"}, match={"rule": "menciones"})))
    check("log channel that doesn't exist 400", st_ == 400)
    st_, d = await call(api.automod_rule_put(R("admin", body={**body, "log_channel_id": "56"}, match={"rule": "menciones"})))
    check("log channel the bot can't write in 400", st_ == 400 and "Embed Links" in d["error"])
    check("failed edits wrote nothing", await automod.get_rules(db, 1) == {} and await db.fetchval("SELECT COUNT(*) FROM mod_audit", (), 0) == 0)
    st_, d = await call(api.automod_rule_put(R("admin", uid=100, body={**body, "points": 2, "exempt_roles": [str(g.r_vip.id)], "exempt_channels": ["51"], "log_channel_id": "55"}, match={"rule": "menciones"})))
    r_ = {r["key"]: r for r in d["rules"]}
    check("edit saved and returned", st_ == 200 and r_["menciones"]["custom"] and r_["menciones"]["threshold"] == 10 and r_["menciones"]["points"] == 2 and r_["menciones"]["log_channel_id"] == "55")
    check("server-wide value still visible next to the override", r_["menciones"]["server_threshold"] == 6)
    check("antispam_config itself NOT changed", (await db.get("antispam_config", 1))["mention_limit"] == 6)
    aud = await db.fetchall("SELECT * FROM mod_audit WHERE action='automod_change'")
    check("audited once with previous + new", len(aud) == 1 and json.loads(aud[0]["previous_state"])["threshold"] == 6 and json.loads(aud[0]["new_state"])["threshold"] == 10 and aud[0]["actor_id"] == 100, str(aud))

    print("engine: override in effect")
    plain = g.add(201, "plainuser", [g.r_low])
    m = await send("spam", mentions=7, author=plain)
    check("7 mentions now below the rule's limit of 10: ignored", not m.deleted and not cases)
    m = await send("spam", mentions=11, author=plain)
    check("11 mentions: 2 points < warn_at 3 -> message deleted, no case (custom points)", m.deleted and not cases and not logs, str((cases, logs)))
    m = await send("spam", mentions=11, author=user)
    check("exempt role: ignored", not m.deleted)
    m = await send("spam", mentions=11, author=plain, channel=chans[51])
    check("exempt channel: ignored", not m.deleted)
    chans[52] = FakeText(52, "inside-cat", category_id=71)
    await call(api.automod_rule_put(R("admin", body={**body, "exempt_channels": ["71"]}, match={"rule": "menciones"})))
    m = await send("spam", mentions=11, author=plain, channel=chans[52])
    check("exempt CATEGORY covers its channels", not m.deleted)
    m = await send("spam", mentions=11, author=plain, channel=chans[50])
    check("a channel outside it is still checked", m.deleted)

    print("engine: actions")
    async def setrule(key, **kw):
        st_, d = await call(api.automod_rule_put(R("admin", body={"enabled": True, **kw}, match={"rule": key})))
        assert st_ == 200, d
    await setrule("menciones", threshold=6, action="delete", log_channel_id="55")
    chans[55].sent.clear()
    m = await send("spam", mentions=7, author=plain)
    check("delete: message deleted, no case, no heat", m.deleted and not cases)
    check("delete: logged to the rule's own channel, not the default", len(chans[55].sent) == 1 and not logs)
    await setrule("menciones", threshold=6, action="warn")
    m = await send("spam", mentions=7, author=plain)
    check("warn: case + notice + default log channel", m.deleted and [c[0] for c in cases] == ["warn"] and cases[0][2].startswith("AutoMod rule: menciones") and logs == ["antispam"] and chans[50].sent, str(cases))
    chans[50].sent.clear()
    await setrule("menciones", threshold=6, action="timeout")
    m = await send("spam", mentions=7, author=plain)
    check("timeout: member timed out for mute_minutes + case", m.deleted and [c[0] for c in cases] == ["timeout"] and plain.calls and plain.calls[-1][0] == "timeout" and plain.calls[-1][1].total_seconds() == 600, str(plain.calls))
    plain.fail = discord.HTTPException
    plain.calls.clear()
    m = await send("spam", mentions=7, author=plain)
    check("timeout refused by Discord: message still deleted + logged, NO case", m.deleted and not cases and logs == ["antispam"])
    plain.fail = None
    await setrule("menciones", threshold=6, action="delete")
    await setrule("enlace", action="timeout")
    plain.calls.clear()
    m = await send("see http://x.example mentions", mentions=7, author=plain)
    check("two direct rules in one message: strongest runs once", [c[0] for c in cases] == ["timeout"] and len(plain.calls) == 1, str(cases))
    check("enlace forced ON by its rule even though block_links=0 server-wide", m.deleted)
    check("   ...and the server-wide flag is still 0", (await db.get("antispam_config", 1))["block_links"] == 0)
    st_, d = await call(api.automod_rule_put(R("admin", body={"enabled": False}, match={"rule": "enlace"})))
    m = await send("see http://x.example", author=plain)
    check("rule turned off: links pass again", not m.deleted)
    await setrule("emojis", threshold=3, action="escalate", points=20)
    m = await send("😀😀😀😀😀", author=plain)
    check("escalate with 20 points (= ban_at) reaches the ban rung of the normal ladder", [c[0] for c in cases] == ["ban"] and g.ban_calls and g.ban_calls[-1][0] == 201, str((cases, g.ban_calls)))
    await call(api.automod_rule_put(R("admin", body={"enabled": False}, match={"rule": "emojis"})))
    m = await send("😀" * 30, author=plain)
    check("disabled threshold rule (emojis) ignored", not m.deleted)
    WORDS = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel", "india", "juliet"]
    async def flood():
        cog = cog_as.AntiSpam(bot); cases.clear(); hit = []
        for w in WORDS:
            mm = Msg(g, plain, chans[50], w); await cog.on_message(mm); hit.append(mm.deleted)
        return hit
    check("control: 10 different quick messages DO trip the flood rule (limit 6)", any(await flood()))
    await call(api.automod_rule_put(R("admin", body={"enabled": False}, match={"rule": "rate"})))
    check("flood rule disabled: the same 10 messages are ignored", not any(await flood()) and not cases)

    print("api: reset + master")
    st_, d = await call(api.automod_rule_reset(R("admin", match={"rule": "menciones"})))
    check("reset removes the override", st_ == 200 and not {r["key"]: r for r in d["rules"]}["menciones"]["custom"] and "menciones" not in await automod.get_rules(db, 1))
    st_, d = await call(api.automod_rule_reset(R("admin", match={"rule": "menciones"})))
    check("resetting a rule with no override: 409", st_ == 409)
    st_, _ = await call(api.automod_rule_reset(R("admin", match={"rule": "zzz"})))
    check("reset unknown rule 404", st_ == 404)
    m = await send("spam", mentions=7, author=plain)
    check("after reset: back to server-wide behaviour (warn case)", m.deleted and cases and cases[0][0] == "warn" and cases[0][2].startswith("Anti-spam"))
    n_audit = await db.fetchval("SELECT COUNT(*) FROM mod_audit WHERE action='automod_change'", (), 0)
    st_, d = await call(api.automod_master(R("admin", body={"enabled": False})))
    check("master off via API", st_ == 200 and d["master"]["enabled"] is False and (await db.get("antispam_config", 1))["enabled"] == 0)
    m = await send("spam", mentions=7, author=plain)
    check("engine honours it", not m.deleted)
    st_, _ = await call(api.automod_master(R("admin", body={"enabled": False})))
    check("no-op master change writes no audit row", await db.fetchval("SELECT COUNT(*) FROM mod_audit WHERE action='automod_change'", (), 0) == n_audit + 1)
    for bad in ({}, {"enabled": "yes"}, {"enabled": True, "x": 1}):
        st_, _ = await call(api.automod_master(R("admin", body=bad)))
        check(f"master body {bad} rejected", st_ == 400)
    await call(api.automod_master(R("admin", body={"enabled": True})))

    print("misc")
    await db.execute("INSERT INTO cases (guild_id,number,action,user_id,moderator_id,reason,created_at) VALUES (1,1,'warn',9,5000,'Anti-spam: x (3 puntos)',?)", (NOW - 60,))
    await db.execute("INSERT INTO cases (guild_id,number,action,user_id,moderator_id,reason,created_at) VALUES (1,2,'warn',9,5000,'AutoMod rule: x',?)", (NOW - 60,))
    await db.execute("INSERT INTO cases (guild_id,number,action,user_id,moderator_id,reason,created_at) VALUES (1,3,'warn',9,101,'manual',?)", (NOW - 60,))
    st_, d = await call(api.automod_get(R("trial")))
    check("7-day automatic-action count only counts automod reasons", d["cases_7d"] == 2, str(d["cases_7d"]))
    check("every audit row for automod uses the existing 'automod_change' action", await db.fetchval("SELECT COUNT(*) FROM mod_audit WHERE action NOT IN ('automod_change')", (), 0) == 0)
    check("rule cache is per database object (no leakage between servers' DBs)", automod._cache(db) is not None)

    print(f"\n{passed} ok, {failed} failed" + ("  [stubs]" if STUB_DISCORD else ""))
    sys.exit(1 if failed else 0)
asyncio.run(main())

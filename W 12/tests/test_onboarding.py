"""Member Management 4A: onboarding roles (utils/onboarding.py + web/modapi.py + cog hooks). Discord/aiohttp FAKED, SQLite real.
Run:  python tests/test_onboarding.py   - proves the logic, NOT a real Discord server."""
import asyncio, json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from modfakes import *  # noqa
from stubs import STUB_DISCORD  # noqa
import discord  # noqa
from database import Database
from utils import onboarding
from web import server as srv
from web.modapi import ModApi

passed = failed = 0
def check(name, cond, extra=""):
    global passed, failed
    if cond: passed += 1; print("  ok  ", name)
    else: failed += 1; print("  FAIL", name, extra)
class Dash(srv.Dashboard):
    def __init__(self, bot): self.bot = bot; self.sessions = {}
    async def _body(self, request): return request.body
class Req(dict):
    def __init__(self, guild, tier, body=None):
        super().__init__(guild=guild, session={"user_id": 1, "name": "u1"}, tier=tier)
        self.body, self.query, self.match_info = body if body is not None else {}, {}, {}
async def call(coro):
    try: r = await coro
    except srv.ApiError as e: return e.status, {"error": e.message}
    return getattr(r, "status", 200), (r.data if hasattr(r, "data") else json.loads(r.body))
def ids(items): return [x["id"] for x in items]

async def main():
    db = Database(os.path.join(tempfile.mkdtemp(), "t.db")); await db.connect()
    g = Guild(); bot = Bot(db, g); bot.get_guild = lambda i: g if i == 1 else None; bot.user = Obj(id=555)
    mapi = ModApi(Dash(bot), srv.ApiError)
    extra = Role(20, "Newbie", 6); g._roles[20] = extra
    extra2 = Role(21, "Member", 7); g._roles[21] = extra2
    unver = Role(22, "Unverified", 8); g._roles[22] = unver
    for i in range(23, 30): g._roles[i] = Role(i, f"R{i}", 9)
    await db.set("guild_config", 1, staff_role=g.r_mod.id)           # r_mod = protected staff role
    await db.execute("INSERT INTO verification_panels (guild_id, role_id, captcha) VALUES (1, ?, 1)", (g.r_vip.id,))

    print("capabilities")
    for tier, want in (("readonly", 403), ("trial", 403), ("moderator", 200), ("senior", 200), ("admin", 200)):
        st, _ = await call(mapi.onboarding_get(Req(g, tier))); check(f"GET {tier} -> {want}", st == want, st)
    for tier, want in (("moderator", 403), ("senior", 403), ("admin", 200)):
        st, _ = await call(mapi.onboarding_put(Req(g, tier, {"verified_add": []}))); check(f"PUT {tier} -> {want}", st == want, st)
    from utils import modperms
    check("onboarding.manage is admin-locked", "onboarding.manage" in modperms.LOCKED_CAPS)

    print("read view")
    st, d = await call(mapi.onboarding_get(Req(g, "moderator")))
    check("empty config, no picker for a non-manager", d["join_roles"] == [] and d["verified_add"] == [] and d["verified_remove"] == [] and "picker" not in d and d["can"]["manage"] is False)
    check("verification role is shown read-only", d["verification"]["configured"] and d["verification"]["role_name"] == "VIP" and d["verification"]["role_id"] == str(g.r_vip.id))
    st, d = await call(mapi.onboarding_get(Req(g, "admin")))
    pk = {r["id"]: r for r in d["picker"]}
    check("admin gets a picker with the reason a role can't be used", pk[str(g.r_mod.id)]["problem_add"] and pk[str(g.r_managed.id)]["problem_add"] and pk[str(extra.id)]["problem_add"] is None and "1" not in pk)

    print("save: validation (nothing written when refused)")
    def bad(label, body, tier="admin"):
        return label, body, tier
    cases = [("join: staff role", {"join_roles": [str(g.r_mod.id)]}), ("join: managed role", {"join_roles": [str(g.r_managed.id)]}),
             ("join: role above the bot", {"join_roles": [str(g.r_high.id)]}), ("join: @everyone", {"join_roles": ["1"]}),
             ("join: unknown role", {"join_roles": ["999999"]}), ("join: not a number", {"join_roles": ["abc"]}), ("join: not a list", {"join_roles": "12"}),
             ("join: bool id", {"join_roles": [True]}), ("join: too many", {"join_roles": [str(i) for i in range(23, 29)]}),
             ("empty body", {}), ("unknown keys only", {"foo": []}),
             ("verified_add: verification role itself", {"verified_add": [str(g.r_vip.id)]}),
             ("verified_remove: managed role", {"verified_remove": [str(g.r_managed.id)]}),
             ("verified_remove: above the bot", {"verified_remove": [str(g.r_high.id)]}),
             ("verified_remove == verification role", {"verified_remove": [str(g.r_vip.id)]}),
             ("add and remove the same role", {"verified_add": [str(extra.id)], "verified_remove": [str(extra.id)]}),
             ("join and verified_add overlap", {"join_roles": [str(extra.id)], "verified_add": [str(extra.id)]})]
    for label, body in cases:
        st, r = await call(mapi.onboarding_put(Req(g, "admin", body)))
        check(f"{label} -> 400", st == 400, (st, r))
    check("refused calls wrote nothing", await db.fetchval("SELECT COUNT(*) FROM onboarding_roles", (), 0) == 0 and (await db.get("guild_config", 1)).get("autorole") is None and await db.fetchval("SELECT COUNT(*) FROM mod_audit WHERE action='onboarding_change'", (), 0) == 0)

    print("save: behaviour")
    st, _ = await call(mapi.onboarding_put(Req(g, "admin", {"verified_add": []})))
    check("saving identical lists is 200 and writes no audit row", st == 200 and await db.fetchval("SELECT COUNT(*) FROM mod_audit WHERE action='onboarding_change'", (), 0) == 0)
    st, d = await call(mapi.onboarding_put(Req(g, "admin", {"join_roles": [str(extra.id), str(extra2.id)], "verified_add": [str(g.r_low.id)], "verified_remove": [str(unver.id)]})))
    check("admin saves all three lists", st == 200 and ids(d["join_roles"]) == [str(extra.id), str(extra2.id)] and ids(d["verified_add"]) == [str(g.r_low.id)] and ids(d["verified_remove"]) == [str(unver.id)], (st, d))
    cfg = await db.get("guild_config", 1)
    check("first join role is mirrored in guild_config.autorole (old /autorole + welcome cog keep working), the rest in the table", cfg["autorole"] == extra.id and await db.fetchval("SELECT COUNT(*) FROM onboarding_roles WHERE kind='join'", (), 0) == 1)
    a = await db.fetchone("SELECT * FROM mod_audit WHERE action='onboarding_change' ORDER BY id DESC LIMIT 1")
    check("audited with before/after, actor = staff member", a and a["actor_id"] == 1 and json.loads(a["previous_state"])["join"] == [] and json.loads(a["new_state"])["join"] == [str(extra.id), str(extra2.id)], a)
    st, d = await call(mapi.onboarding_put(Req(g, "admin", {"verified_add": []})))
    check("a key that is not sent stays unchanged", ids(d["join_roles"]) == [str(extra.id), str(extra2.id)] and d["verified_add"] == [] and ids(d["verified_remove"]) == [str(unver.id)])
    st, d = await call(mapi.onboarding_put(Req(g, "admin", {"join_roles": [str(extra2.id)]})))
    check("replacing the list moves the primary role, no duplicates left", (await db.get("guild_config", 1))["autorole"] == extra2.id and await db.fetchval("SELECT COUNT(*) FROM onboarding_roles WHERE kind='join'", (), 0) == 0)
    st, d = await call(mapi.onboarding_put(Req(g, "admin", {"join_roles": [str(extra2.id), str(extra2.id), str(extra.id)]})))
    check("duplicates in the request are collapsed", ids(d["join_roles"]) == [str(extra2.id), str(extra.id)])
    st, d = await call(mapi.onboarding_put(Req(g, "admin", {"join_roles": []})))
    check("empty list clears the join roles (autorole off)", d["join_roles"] == [] and (await db.get("guild_config", 1))["autorole"] is None)
    await db.set("guild_config", 1, autorole=g.r_mod.id)                      # a LEGACY autorole that would not pass today's rule
    st, d = await call(mapi.onboarding_get(Req(g, "moderator")))
    check("a legacy autorole is listed and flagged with its problem", ids(d["join_roles"]) == [str(g.r_mod.id)] and d["join_roles"][0]["problem"])
    st, d = await call(mapi.onboarding_put(Req(g, "admin", {"verified_add": [str(extra.id)]})))
    check("saving another list does not trip over the legacy role", st == 200 and ids(d["join_roles"]) == [str(g.r_mod.id)], (st, d))
    st, _ = await call(mapi.onboarding_put(Req(g, "admin", {"join_roles": [str(g.r_mod.id), str(g.r_admin.id)]})))
    check("but a NEW unsafe role in the same list is still refused", st == 400)
    await db.set("guild_config", 1, autorole=None); await db.execute("DELETE FROM onboarding_roles")
    await onboarding.save(bot, g, {"join_roles": [str(extra.id), str(extra2.id)], "verified_add": [str(g.r_low.id)], "verified_remove": [str(unver.id)]})

    print("join: the bot gives the EXTRA roles")
    m = g.add(300, "newbie")
    out = await onboarding.apply_join(bot, m)
    check("extra join role given (the first one stays with cogs/welcome.py)", out == [extra2.id] and extra2 in m.roles and extra not in m.roles, out)
    out2 = await onboarding.apply_join(bot, m); check("running twice does not give it twice", out2 == [] and m.roles.count(extra2) == 1)
    b = g.add(301, "botuser"); b.bot = True
    check("bots get nothing", await onboarding.apply_join(bot, b) == [] and b.roles == [EVERY])
    await db.execute("INSERT INTO onboarding_roles (guild_id, kind, role_id, position) VALUES (1,'join',?,5)", (g.r_mod.id,))       # stale row: role became staff later
    await db.execute("INSERT INTO onboarding_roles (guild_id, kind, role_id, position) VALUES (1,'join',?,6)", (424242,))          # deleted role
    m2 = g.add(302, "n2"); out = await onboarding.apply_join(bot, m2)
    check("a role that became unsafe (staff) or was deleted is skipped at grant time", g.r_mod not in m2.roles and out == [extra2.id], out)
    await db.execute("DELETE FROM onboarding_roles WHERE role_id IN (?,?)", (g.r_mod.id, 424242))
    m3 = g.add(303, "n3"); m3.fail = discord.Forbidden
    check("a Discord refusal never raises", await onboarding.apply_join(bot, m3) == [])

    print("verification: roles after verifying")
    m4 = g.add(304, "v1", roles=[unver]); out = await onboarding.apply_verified(bot, m4)
    check("after-verification role added, Unverified removed", g.r_low in m4.roles and unver not in m4.roles and out == {"added": [g.r_low.id], "removed": [unver.id]}, out)
    out = await onboarding.apply_verified(bot, m4); check("second run is a no-op", out == {"added": [], "removed": []})
    m5 = g.add(305, "v2"); out = await onboarding.apply_verified(bot, m5)
    check("member without the remove-role: nothing to remove", out["removed"] == [] and g.r_low in m5.roles)
    m6 = g.add(306, "v3", roles=[unver]); m6.fail = discord.Forbidden
    check("a Discord refusal never raises", (await onboarding.apply_verified(bot, m6)) == {"added": [], "removed": []})
    unver.managed = True
    m7 = g.add(307, "v4", roles=[unver]); out = await onboarding.apply_verified(bot, m7)
    check("a remove-role that became managed is skipped", out["removed"] == [] and unver in m7.roles); unver.managed = False

    print("isolation / safety")
    check("the other server's config is untouched", await db.fetchval("SELECT COUNT(*) FROM onboarding_roles WHERE guild_id<>1", (), 0) == 0)
    st, d = await call(mapi.onboarding_get(Req(g, "admin")))
    check("no secrets / tokens in the answer", "token" not in json.dumps(d).lower() and "secret" not in json.dumps(d).lower())
    check("ids are strings in JSON", all(isinstance(x["id"], str) for x in d["join_roles"] + d["verified_add"] + d["verified_remove"]))
    src = open(os.path.join(os.path.dirname(__file__), "..", "cogs", "welcome.py"), "rb").read(); ver = open(os.path.join(os.path.dirname(__file__), "..", "cogs", "verification.py"), encoding="utf-8").read()
    check("cogs call the hooks; welcome.py kept CRLF", b"onboarding.apply_join" in src and b"\r\n" in src and src.count(b"\n") == src.count(b"\r\n") and "onboarding.apply_verified" in ver)
    print(f"\n{passed} passed, {failed} failed"); sys.exit(1 if failed else 0)
asyncio.run(main())

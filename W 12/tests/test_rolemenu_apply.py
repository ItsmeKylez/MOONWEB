"""Self-Service role panel editor backend. Discord/aiohttp FAKED (stubs.py), SQLite real.
Run:  python tests/test_rolepanels.py   - proves the logic, NOT a real Discord post."""
import asyncio, os, sys, tempfile, types
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from modfakes import *  # noqa
from stubs import STUB_DISCORD
import discord
if STUB_DISCORD:                                  # let the REAL cogs/rolemenu.py import under the stub
    class _Sub:
        def __class_getitem__(cls, i): return cls
        def __init_subclass__(cls, **k): pass
        def __init__(self, *a, **k): pass
    class _Select(_Sub):
        def __init__(self, custom_id=None, placeholder=None, min_values=1, max_values=1, options=None):
            self.custom_id, self.min_values, self.max_values, self.options = custom_id, min_values, max_values, options or []
    class _DI(_Sub):
        def __init__(self, item=None): self.item = item
    class _View(_Sub):
        def __init__(self, timeout=None): self.items = []
        def add_item(self, i): self.items.append(i)
    class _SO:
        def __init__(self, label=None, value=None, description=None, emoji=None): self.label, self.value, self.description, self.emoji = label, value, description, emoji
    discord.ui.DynamicItem, discord.ui.Select, discord.ui.View, discord.SelectOption = _DI, _Select, _View, _SO
    cm = sys.modules["discord.ext.commands"]
    cm.Cog = type("Cog", (), {"listener": staticmethod(lambda *a, **k: (lambda f: f)), "__init_subclass__": classmethod(lambda cls, **k: None)})
    cm.Bot = object; sys.modules["discord.ext"].commands = cm
    ac = sys.modules["discord.app_commands"]
    class _Grp:
        def __init__(self, *a, **k): pass
        def command(self, *a, **k): return lambda f: f
    class _Rng:
        def __class_getitem__(cls, i): return int
    ac.Group, ac.Range, ac.describe, ac.command = _Grp, _Rng, (lambda **k: (lambda f: f)), (lambda **k: (lambda f: f))
    discord.Permissions = lambda **k: None
    import utils.checks as _chk; _chk.admin_only = lambda: (lambda f: f)
from database import Database
from cogs.rolemenu import RoleMenus
Role.mention = property(lambda s: f"<@&{s.id}>")   # the shared fake Role has no mention

passed = failed = 0
def check(name, cond, extra=""):
    global passed, failed
    if cond: passed += 1; print("  ok  ", name)
    else: failed += 1; print("  FAIL", name, extra)
class Resp:
    def __init__(s): s.sent = []
    async def send_message(s, **kw): s.sent.append(kw)
class Inter:
    def __init__(s, guild, member): s.guild, s.user, s.response = guild, member, Resp()
class Bot2(Bot):
    def __init__(self, db, g): super().__init__(db, g); self.cogs = {}
    def get_cog(self, n): return self.cogs.get(n)
    def add_dynamic_items(self, *a): pass
def text(inter):
    e = inter.response.sent[-1].get("embed")
    return " ".join(str(getattr(e, a, "")) for a in ("description", "title")) if e is not None else ""

async def main():
    db = Database(os.path.join(tempfile.mkdtemp(), "t.db")); await db.connect()
    g = Guild(); bot = Bot2(db, g); cog = RoleMenus(bot)
    # menu in guild 1 with: VIP(12 safe), Low(13 safe), Admin(10 staff), Managed(16), Higher(17)
    mid = await db.execute("INSERT INTO role_menus (guild_id,title) VALUES (1,'m')")
    for r in (12, 13, 10, 16, 17): await db.execute("INSERT INTO role_menu_options (menu_id,role_id,label) VALUES (?,?,?)", (mid, r, str(r)))
    await db.execute("INSERT INTO role_menus (guild_id,title) VALUES (2,'other')"); other = (await db.fetchone("SELECT id FROM role_menus WHERE guild_id=2"))["id"]
    await db.execute("INSERT INTO role_menu_options (menu_id,role_id,label) VALUES (?,?,?)", (other, 12, "x"))
    await db.execute("INSERT OR IGNORE INTO guild_config (guild_id) VALUES (1)")
    await db.execute("UPDATE guild_config SET admin_role=? WHERE guild_id=1", (10,))

    print("safe roles still work")
    m = g.add(100, "ann"); i = Inter(g, m); await cog.apply(i, mid, [12, 13])
    ids = sorted(r.id for r in m.roles if r.id not in (1,))
    check("safe roles are added", ids == [12, 13], ids)
    await cog.apply(i := Inter(g, m), mid, [12])
    check("deselecting a safe role removes it", sorted(r.id for r in m.roles if r.id != 1) == [12])

    print("unsafe roles are never granted")
    m2 = g.add(101, "bob"); i = Inter(g, m2); await cog.apply(i, mid, [12, 10, 16, 17])
    got = sorted(r.id for r in m2.roles if r.id != 1)
    check("staff/managed/higher roles are NOT added, safe one is", got == [12], got)
    check("the member is told which options were refused", "No disponibles" in text(i), text(i))
    m3 = g.add(102, "cy"); i = Inter(g, m3); await cog.apply(i, mid, [10])
    check("only unsafe chosen -> nothing granted, nothing sent to Discord", [r.id for r in m3.roles] == [1] and m3.calls == [], m3.calls)

    print("unsafe roles are never taken away")
    m4 = g.add(103, "di", roles=[g.r_admin, g.r_vip]); i = Inter(g, m4); await cog.apply(i, mid, [])
    got = sorted(r.id for r in m4.roles if r.id != 1)
    check("a staff role given another way survives an empty selection; safe role is removed", got == [10], got)

    print("menu checks")
    m5 = g.add(104, "ed"); i = Inter(g, m5); await cog.apply(i, other, [12])
    check("a menu of another server is refused", not [r for r in m5.roles if r.id == 12] and "ya no existe" in text(i), text(i))
    i = Inter(g, m5); await cog.apply(i, 99999, [12])
    check("unknown menu is refused", "ya no existe" in text(i))
    await db.execute("DELETE FROM role_menu_options WHERE menu_id=?", (mid,))
    i = Inter(g, m5); await cog.apply(i, mid, [12])
    check("menu without options is refused", "ya no existe" in text(i) and m5.calls == [])

    print("discord failure still handled")
    await db.execute("INSERT INTO role_menu_options (menu_id,role_id,label) VALUES (?,?,?)", (mid, 12, "v"))
    m6 = g.add(105, "fy"); m6.fail = discord.HTTPException; i = Inter(g, m6); await cog.apply(i, mid, [12])
    check("HTTPException -> friendly error, no crash", len(i.response.sent) == 1 and "No he podido" in text(i), text(i))
    print(f"\n{passed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
asyncio.run(main())

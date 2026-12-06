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
from utils import rolepanels as rp, modperms
from web import server as srv
from web.modapi import ModApi
from cogs.rolemenu import RoleMenus

passed = failed = 0
def check(name, cond, extra=""):
    global passed, failed
    if cond: passed += 1; print("  ok  ", name)
    else: failed += 1; print("  FAIL", name, extra)
class Dash(srv.Dashboard):
    def __init__(self, bot): self.bot = bot; self.sessions = {}
    async def _body(self, request): return request.body
class Req(dict):
    def __init__(self, guild, uid, tier, body=None, pid=None):
        super().__init__(guild=guild, session={"user_id": uid, "name": f"u{uid}"}, tier=tier)
        self.body, self.query, self.match_info = body or {}, {}, ({"pid": str(pid)} if pid is not None else {})
async def call(coro):
    try: r = await coro
    except srv.ApiError as e: return e.status, {"error": e.message}
    return getattr(r, "status", 200), getattr(r, "data", None)
class CPerms:
    def __init__(s, send=True): s.view_channel, s.send_messages, s.embed_links = True, send, True
class Msg:
    def __init__(s, i, chan): s.id, s.chan, s.deleted = i, chan, False
    async def delete(s):
        if s.chan.delfail: raise s.chan.delfail("x")
        s.deleted = True; s.chan.msgs.pop(s.id, None)
class Chan:
    def __init__(self, i, name, send=True): self.id, self.name, self.perms, self.msgs, self.fail, self.delfail, self.n = i, name, CPerms(send), {}, None, None, 0
    def permissions_for(self, m): return self.perms
    async def send(self, embed=None, view=None):
        if self.fail: raise self.fail("nope")
        self.n += 1; m = Msg(self.id * 1000 + self.n, self); m.embed, m.view = embed, view; self.msgs[m.id] = m; return m
    async def fetch_message(self, i):
        if i not in self.msgs: raise discord.NotFound("gone")
        return self.msgs[i]
class G2(Guild):
    def __init__(self):
        super().__init__()
        self.chans = {50: Chan(50, "roles"), 51: Chan(51, "locked", send=False), 52: Chan(52, "other")}
    @property
    def text_channels(self): return list(self.chans.values())
    def get_channel(self, i): return self.chans.get(i)
class Bot2(Bot):
    def __init__(self, db, g): super().__init__(db, g); self.cogs = {}
    def get_cog(self, n): return self.cogs.get(n)
    def add_dynamic_items(self, *a): pass

async def main():
    db = Database(os.path.join(tempfile.mkdtemp(), "t.db")); await db.connect()
    g = G2(); bot = Bot2(db, g); bot.cogs["Roles"] = RoleMenus(bot); mapi = ModApi(Dash(bot), srv.ApiError)
    A, S, M, R = (lambda **k: Req(g, 1, "admin", **k)), (lambda **k: Req(g, 2, "senior", **k)), (lambda **k: Req(g, 3, "moderator", **k)), (lambda **k: Req(g, 4, "readonly", **k))
    opt = lambda rid, **k: {"role_id": str(rid), **k}
    good = {"title": "Pick your roles", "description": "Choose", "max_roles": 2, "options": [opt(12, emoji="🎮"), opt(13, label="Low role", description="desc")]}

    print("validation (pure)")
    c = rp.clean(good); check("valid", c["title"] == "Pick your roles" and c["max_roles"] == 2 and len(c["options"]) == 2 and c["options"][0]["role_id"] == 12)
    for name, b in [("empty", {}), ("blank title", {"title": "  "}), ("title not text", {"title": 5}), ("title too long", {"title": "x" * 201}),
                    ("desc too long", {"title": "a", "description": "x" * 2001}), ("max 26", {"title": "a", "max_roles": 26}), ("max negative", {"title": "a", "max_roles": -1}),
                    ("max bool", {"title": "a", "max_roles": True}), ("options not list", {"title": "a", "options": "x"}), ("26 options", {"title": "a", "options": [opt(i + 1) for i in range(26)]}),
                    ("duplicate role", {"title": "a", "options": [opt(12), opt(12)]}), ("bad role id", {"title": "a", "options": [opt("abc")]}),
                    ("option not object", {"title": "a", "options": [5]}), ("label too long", {"title": "a", "options": [opt(12, label="x" * 101)]}),
                    ("text as emoji", {"title": "a", "options": [opt(12, emoji="hello")]}), ("mention as emoji", {"title": "a", "options": [opt(12, emoji="<@123>")]}), ("not an object", [1])]:
        try: rp.clean(b); check("rejects " + name, False)
        except ValueError: check("rejects " + name, True)
    check("custom emoji ok", rp.clean({"title": "a", "options": [opt(12, emoji="<:pog:123456789012345678>")]})["options"][0]["emoji"])
    m = rp.clean({"description": "new"}, {"title": "T", "description": "d", "max_roles": 3}); check("PUT merge keeps title/max, options untouched (None)", m["title"] == "T" and m["max_roles"] == 3 and m["options"] is None and m["description"] == "new")
    check("empty options list means clear", rp.clean({"options": []}, {"title": "T"})["options"] == [])

    print("permissions")
    check("read-only can't view", (await call(mapi.pn_list(R())))[0] == 403)
    st, d = await call(mapi.pn_list(M())); check("moderator can view, no picker, manage false", st == 200 and "picker" not in d and d["can"]["manage"] is False)
    check("moderator can't create", (await call(mapi.pn_create(M(body=good))))[0] == 403)
    check("senior can't create (admin only)", (await call(mapi.pn_create(S(body=good))))[0] == 403)
    st, d = await call(mapi.pn_list(A()))
    pr = {r["name"]: r["problem"] for r in d["picker"]["roles"]}
    check("admin gets picker with block reasons", st == 200 and pr["VIP"] is None and pr["Managed"] and pr["Admin"] and pr["Higher"] and "@everyone" not in pr)
    check("channels carry bot can_send", {c["name"]: c["can_send"] for c in d["picker"]["channels"]}["locked"] is False)
    check("panels.manage is admin and locked", modperms.CAPS["panels.manage"][0] == "admin" and "panels.manage" in modperms.LOCKED_CAPS and modperms.CAPS["panels.view"][0] == "moderator")

    print("create / edit")
    st, p = await call(mapi.pn_create(A(body=good))); check("admin creates (201)", st in (200, 201) and p["title"] == "Pick your roles", (st, p))
    pid = p["id"]; check("ids are strings, options usable, labels default to role name", [o["role_id"] for o in p["options"]] == ["12", "13"] and p["options"][0]["label"] == "VIP" and p["options"][1]["label"] == "Low role" and all(o["usable"] for o in p["options"]) and not p["published"])
    check("blank body 400", (await call(mapi.pn_create(A(body={}))))[0] == 400)
    for rid, why in [(10, "admin-ish role above bot"), (16, "managed"), (17, "above bot"), (999, "unknown")]:
        check(f"new option refused: {why}", (await call(mapi.pn_create(A(body={"title": "x", "options": [opt(rid)]}))))[0] == 400)
    await db.execute("INSERT INTO guild_config (guild_id) VALUES (1) ON CONFLICT(guild_id) DO NOTHING"); await db.set("guild_config", 1, staff_role=11)
    check("config staff role refused", (await call(mapi.pn_create(A(body={"title": "x", "options": [opt(11)]}))))[0] == 400)
    st, e = await call(mapi.pn_edit(A(pid=pid, body={"description": "Edited"}))); check("edit merges, options kept", st == 200 and e["description"] == "Edited" and e["title"] == "Pick your roles" and len(e["options"]) == 2)
    st, e = await call(mapi.pn_edit(A(pid=pid, body={"options": [opt(13), opt(12)]}))); check("options order follows the list", [o["role_id"] for o in e["options"]] == ["13", "12"])
    check("edit with bad role leaves panel unchanged", (await call(mapi.pn_edit(A(pid=pid, body={"options": [opt(16)]}))))[0] == 400 and len((await call(mapi.pn_get(A(pid=pid))))[1]["options"]) == 2)
    check("senior can't edit", (await call(mapi.pn_edit(S(pid=pid, body={"title": "x"}))))[0] == 403)
    check("get unknown 404 / bad id 404", (await call(mapi.pn_get(A(pid=9999))))[0] == 404 and (await call(mapi.pn_get(A(pid="abc"))))[0] == 404)
    await db.execute("INSERT INTO role_menus (guild_id,title) VALUES (2,'other server')"); oid = (await db.fetchone("SELECT id FROM role_menus WHERE guild_id=2"))["id"]
    sts = [(await call(f))[0] for f in [
        mapi.pn_get(A(pid=oid)), mapi.pn_edit(A(pid=oid, body={"title": "x"})), mapi.pn_publish(A(pid=oid, body={"confirm": True, "channel_id": "50"})),
        mapi.pn_unpublish(A(pid=oid)), mapi.pn_delete(A(pid=oid, body={"confirm": True}))]]
    check("another server's panel is invisible (404 on get/edit/publish/unpublish/delete)", sts == [404] * 5, sts)
    st, d = await call(mapi.pn_list(A())); check("list shows only this server", all(i["id"] != str(oid) for i in d["items"]))

    print("menus made with /rolemenu appear and stay safe")
    old = await db.execute("INSERT INTO role_menus (guild_id,title,max_roles) VALUES (1,'Old menu',0)")
    for r in (12, 10): await db.execute("INSERT INTO role_menu_options (menu_id,role_id,label) VALUES (?,?,?)", (old, r, f"r{r}"))
    st, o = await call(mapi.pn_get(A(pid=old))); check("old menu listed with the unsafe role flagged", st == 200 and [x["usable"] for x in o["options"]] == [True, False] and o["options"][1]["problem"])
    st, o = await call(mapi.pn_edit(A(pid=old, body={"title": "Renamed old"}))); check("renaming keeps its options (incl. the unsafe one, unchanged)", st == 200 and len(o["options"]) == 2)
    st, o = await call(mapi.pn_edit(A(pid=old, body={"options": [opt(12), opt(10)]}))); check("saving the same options keeps an existing unsafe role", st == 200)
    check("but adding another unsafe role is refused", (await call(mapi.pn_edit(A(pid=old, body={"options": [opt(12), opt(10), opt(17)]}))))[0] == 400)
    st, d = await call(mapi.pn_publish(A(pid=old, body={"confirm": True, "channel_id": "50"}))); check("publish blocked while an option is unsafe (names it)", st == 400 and "Admin" in d["error"], d)

    print("publish")
    ch = g.chans[50]
    check("needs confirm", (await call(mapi.pn_publish(A(pid=pid, body={"channel_id": "50"}))))[0] == 400)
    check("senior can't publish", (await call(mapi.pn_publish(S(pid=pid, body={"confirm": True, "channel_id": "50"}))))[0] == 403)
    check("no channel 400", (await call(mapi.pn_publish(A(pid=pid, body={"confirm": True}))))[0] == 400)
    check("unknown channel 400", (await call(mapi.pn_publish(A(pid=pid, body={"confirm": True, "channel_id": "999"}))))[0] == 400)
    check("bot can't send there 400", (await call(mapi.pn_publish(A(pid=pid, body={"confirm": True, "channel_id": "51"}))))[0] == 400)
    st, empty = await call(mapi.pn_create(A(body={"title": "Empty"}))); check("empty panel can't be published", (await call(mapi.pn_publish(A(pid=empty["id"], body={"confirm": True, "channel_id": "50"}))))[0] == 400)
    ch.fail = discord.Forbidden; st, d = await call(mapi.pn_publish(A(pid=pid, body={"confirm": True, "channel_id": "50"}))); check("Discord Forbidden -> 502, nothing stored", st == 502 and not (await db.fetchone("SELECT message_id FROM role_menus WHERE id=?", (int(pid),)))["message_id"], d)
    ch.fail = None
    st, d = await call(mapi.pn_publish(A(pid=pid, body={"confirm": True, "channel_id": "50"})))
    msg = list(ch.msgs.values())[0] if ch.msgs else None
    check("publish ok, stored location", st == 200 and d["published"] and d["channel_id"] == "50" and d["message_id"] == str(msg.id), d)
    sel = msg.view.items[0].item
    check("posted select has the panel's roles, in order, and the max", [o.value for o in sel.options] == ["13", "12"] and sel.max_values == 2 and sel.custom_id == f"rm:{pid}")
    check("embed carries the title", msg.embed.title == "Pick your roles")
    st, d = await call(mapi.pn_publish(A(pid=pid, body={"confirm": True, "channel_id": "52"}))); other = g.chans[52]
    check("re-publish elsewhere: new post, old one deleted", st == 200 and len(other.msgs) == 1 and not ch.msgs and msg.deleted and d["channel_id"] == "52")
    st, d = await call(mapi.pn_unpublish(A(pid=pid))); check("unpublish deletes the message and clears location", st == 200 and not d["published"] and not other.msgs and d["message_removed"] is True)
    check("unpublish a panel that isn't published 409", (await call(mapi.pn_unpublish(A(pid=pid))))[0] == 409)
    await call(mapi.pn_publish(A(pid=pid, body={"confirm": True, "channel_id": "50"}))); m2 = list(ch.msgs.values())[0]; ch.msgs.clear()
    st, d = await call(mapi.pn_unpublish(A(pid=pid))); check("message already deleted by hand: still unpublishes cleanly", st == 200 and not d["published"])
    await call(mapi.pn_publish(A(pid=pid, body={"confirm": True, "channel_id": "50"}))); ch.delfail = discord.Forbidden
    st, d = await call(mapi.pn_unpublish(A(pid=pid))); check("Discord refuses to delete: location cleared, user told", st == 200 and d["message_removed"] is False)
    ch.delfail = None; ch.msgs.clear()

    print("delete")
    check("delete needs confirm", (await call(mapi.pn_delete(A(pid=pid, body={}))))[0] == 400)
    check("senior can't delete", (await call(mapi.pn_delete(S(pid=pid, body={"confirm": True}))))[0] == 403)
    await call(mapi.pn_publish(A(pid=pid, body={"confirm": True, "channel_id": "50"})))
    st, d = await call(mapi.pn_delete(A(pid=pid, body={"confirm": True}))); check("delete removes rows and the posted message", st == 200 and not ch.msgs and await rp.get(db, 1, int(pid)) is None and not await rp.options_of(db, int(pid)))
    check("other server's panel survived", await rp.get(db, 2, oid) is not None)
    check("delete again 404", (await call(mapi.pn_delete(A(pid=pid, body={"confirm": True}))))[0] == 404)

    print("limits")
    for i in range(rp.MAX_PANELS): await db.execute("INSERT INTO role_menus (guild_id,title) VALUES (1,'f')")
    st, d = await call(mapi.pn_create(A(body={"title": "one too many"}))); check("panel cap -> 409", st == 409, (st, d))

    print("audit + wiring")
    rows = await db.fetchall("SELECT * FROM mod_audit WHERE action='panel_change' ORDER BY id")
    check("writes are audited", len(rows) >= 9, len(rows))
    check("audit has previous+new on edit", any("edited" in (r["reason"] or "") and r["previous_state"] and r["new_state"] for r in rows))
    check("audit stores ids/titles only, no option text", all("desc" not in ((r["new_state"] or "") + (r["previous_state"] or "")) for r in rows))
    src = open(os.path.join(os.path.dirname(__file__), "..", "web", "modapi.py")).read()
    check("routes are wired", all(x in src for x in ['"/mod/panels"', '"/mod/panels/{pid}"', "/publish", "/unpublish", "/delete"]))
    from utils import selfservice
    class Mem:                                   # a plain member: self-service still only offers safe roles
        roles = []
    menus = await selfservice.selfrole_menus(bot, g, Mem())
    check("member side still filters unsafe roles from the old menu", [[o["role_id"] for o in m["options"]] for m in menus if m["title"] == "Renamed old"] == [[12]])
    print(f"\n{passed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
asyncio.run(main())

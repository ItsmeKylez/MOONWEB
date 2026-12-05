"""Shared fake Discord objects for the moderation-action tests (Discord is stubbed, see stubs.py)."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stubs import STUB_DISCORD  # noqa
from datetime import datetime, timedelta, timezone
import discord

class Obj:                                        # real discord.Object has .id; the stub's doesn't
    def __init__(self, id): self.id = id
discord.Object = Obj

class Perms:
    def __init__(self, **k):
        for n in ("administrator", "ban_members", "kick_members", "moderate_members", "manage_roles", "manage_nicknames", "move_members"):
            setattr(self, n, k.get(n, False))
FULL = dict(ban_members=True, kick_members=True, moderate_members=True, manage_roles=True, manage_nicknames=True, move_members=True)

class Role:
    def __init__(self, i, name, pos, managed=False, default=False): self.id, self.name, self.position, self.managed, self._d = i, name, pos, managed, default
    def is_default(self): return self._d
    def __ge__(s, o): return s.position >= o.position
    def __gt__(s, o): return s.position > o.position
    def __lt__(s, o): return s.position < o.position
    def __le__(s, o): return s.position <= o.position
    def __eq__(s, o): return isinstance(o, Role) and s.id == o.id
    def __hash__(s): return s.id

EVERY = Role(1, "@everyone", 0, default=True)
class Voice:
    def __init__(self, ch): self.channel = ch
class Chan:
    def __init__(self, i, name): self.id, self.name, self.mention = i, name, f"<#{i}>"
class Member:
    def __init__(self, guild, uid, name, roles=(), admin=False, nick=None):
        self.guild, self.id, self.name, self.display_name, self.nick, self.bot = guild, uid, name, nick or name, nick, False
        self.roles = [EVERY, *roles]; self.guild_permissions = Perms(administrator=admin, **({} if not admin else FULL)); self.timed_out_until = None
        self.voice = None; self.dms = []; self.fail = None; self.calls = []
    @property
    def top_role(self): return max(self.roles, key=lambda r: r.position)
    def _boom(self):
        if self.fail: raise self.fail("nope")
    async def timeout(self, td, reason=None):
        self._boom(); self.calls.append(("timeout", td, reason)); self.timed_out_until = None if td is None else datetime.now(timezone.utc) + td
    async def kick(self, reason=None): self._boom(); self.calls.append(("kick", reason)); self.guild.members.remove(self)
    async def add_roles(self, *r, reason=None): self._boom(); self.calls.append(("add", [x.id for x in r])); self.roles += list(r)
    async def remove_roles(self, *r, reason=None): self._boom(); self.calls.append(("remove", [x.id for x in r])); self.roles = [x for x in self.roles if x not in r]
    async def edit(self, nick=None, reason=None): self._boom(); self.calls.append(("nick", nick)); self.nick = nick
    async def move_to(self, ch, reason=None): self._boom(); self.calls.append(("move", ch)); self.voice = None
    async def send(self, **kw): self.dms.append(kw)
    def __str__(self): return self.name

class Guild:
    def __init__(self):
        self.id, self.name, self.icon, self.owner_id = 1, "G", None, 900
        self.r_admin, self.r_mod, self.r_vip, self.r_low, self.r_quar, self.r_bot, self.r_managed, self.r_high = (
            Role(10, "Admin", 50), Role(11, "Mod", 30), Role(12, "VIP", 5), Role(13, "Low", 2), Role(14, "Quarantine", 3), Role(15, "BotRole", 40),
            Role(16, "Managed", 4, managed=True), Role(17, "Higher", 45))
        self.members, self.banned, self.unbanned, self.ban_calls = [], {}, [], []
        self.me = Member(self, 5000, "zynbot", [self.r_bot]); self.me.guild_permissions = Perms(**FULL)
        self._roles = {r.id: r for r in (self.r_admin, self.r_mod, self.r_vip, self.r_low, self.r_quar, self.r_bot, self.r_managed, self.r_high)}
    def add(self, *a, **k): m = Member(self, *a, **k); self.members.append(m); return m
    def get_member(self, i): return next((m for m in self.members if m.id == i), None)
    async def fetch_member(self, i):
        m = self.get_member(i)
        if m is None: raise discord.NotFound("no")
        return m
    @property
    def roles(self): return [EVERY, *self._roles.values()]       # discord.Guild.roles is a list
    def get_role(self, i): return self._roles.get(i)
    def get_channel(self, i): return None
    async def ban(self, target, reason=None, delete_message_seconds=0):
        if self.me.fail: raise self.me.fail("x")
        self.ban_calls.append((target.id, delete_message_seconds, reason)); self.banned[target.id] = reason
        m = self.get_member(target.id)
        if m: self.members.remove(m)
    async def unban(self, target, reason=None): self.unbanned.append(target.id); self.banned.pop(target.id, None)
    async def fetch_ban(self, target):
        if target.id not in self.banned: raise discord.NotFound("not banned")
        return object()
class User:
    def __init__(self, i, name): self.id, self.name = i, name
    async def send(self, **kw): pass
    def __str__(self): return self.name
class Bot:
    def __init__(self, db, g): self.db, self.owner_id, self.g, self.users = db, 777, g, {}
    def get_user(self, i): return self.g.get_member(i) or self.users.get(i)
    async def fetch_user(self, i):
        if i in self.users: return self.users[i]
        raise discord.NotFound("unknown user")


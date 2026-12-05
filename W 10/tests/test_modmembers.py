"""Moderation V2 / Phase 2b tests: member search, filters, profile, permission gating, staff-only session.
Discord/aiohttp are FAKED (see stubs.py), SQLite is real.  Run:  python tests/test_modmembers.py"""
import asyncio, json, os, sys, tempfile, time, types
from datetime import datetime, timezone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stubs import STUB_DISCORD  # noqa
from database import Database
from utils import memberintel as mi, modperms as mp
from web import server as srv
from web.modapi import ModApi

passed = failed = 0
def check(name, cond):
    global passed, failed
    if cond: passed += 1; print("  ok  ", name)
    else: failed += 1; print("  FAIL", name)

NOW = int(time.time()); DAY = 86400
def dt(ago): return datetime.fromtimestamp(NOW - ago, tz=timezone.utc)
# realistic snowflakes (created ~2020-2024)
A, B, C, D, E, F, G_, X = (1100000000000000000 + i * 1000003 for i in (1, 2, 3, 4, 5, 6, 7, 8))
MOD, ADMIN = 1200000000000000001, 1200000000000000002

class Color: value = 0
class Role:
    def __init__(self, i, name, pos=1, default=False): self.id, self.name, self.position, self.color, self._d = i, name, pos, Color(), default
    def is_default(self): return self._d
class Avatar: url = "http://cdn/x.png"
class Member:
    def __init__(self, uid, name, joined_ago, roles=(), bot=False, timeout=None):
        self.id, self.name, self.display_name, self.global_name, self.bot = uid, name, name.title(), None, bot
        self.joined_at, self.roles, self.timed_out_until, self.display_avatar = dt(joined_ago * DAY), list(roles), timeout, Avatar()
class Guild:
    def __init__(self):
        self.id, self.owner_id, self.name = 1, 999, 'Test'
        self.everyone, self.r_vip, self.r_mod = Role(1, "@everyone", 0, True), Role(50, "VIP", 5), Role(51, "Staff", 9)
        self.members = [Member(A, "alice", 400, [self.everyone, self.r_vip, self.r_mod]),
                        Member(B, "bob_99", 2, [self.everyone], timeout=dt(-3600)),
                        Member(C, "carol", 30, [self.everyone]),
                        Member(E, "erin", 1, [self.everyone]), Member(G_, "gus", 3, [self.everyone])]
    def get_member(self, i): return next((m for m in self.members if m.id == i), None)
    def get_role(self, i): return {50: self.r_vip, 51: self.r_mod}.get(i)
class Bot:
    def __init__(self, db, g): self.db, self.owner_id, self.g = db, 555, g
    def get_user(self, i): return self.g.get_member(i)
class Dash:
    def __init__(self, bot): self.bot = bot
    def _users(self, guild, ids): return {str(i): {"id": str(i), "name": (guild.get_member(i).name if guild.get_member(i) else f"Unknown ({i})"), "avatar": None} for i in set(ids) if i}
    async def _member(self, guild, uid): return guild.get_member(uid)
    _cached_name_ids = srv.Dashboard._cached_name_ids
class Req(dict):
    def __init__(self, guild, tier, query=None, uid=None):
        super().__init__(guild=guild, tier=tier, session={"user_id": 7, "name": "u7"})
        self.query = query or {}; self.match_info = {"uid": str(uid)} if uid else {}
async def raises(coro, status):
    try: await coro
    except srv.ApiError as e: return e.status == status
    return False

async def case(db, num, user, action, mod=MOD, reason="r", ago=3600, status=None, ends=None, name=None, voided=False, modname=None):
    await db.execute("INSERT INTO cases (guild_id,number,action,user_id,moderator_id,reason,created_at,status,ends_at,target_name,moderator_name,voided_at) VALUES (1,?,?,?,?,?,?,?,?,?,?,?)",
                     (num, action, user, mod, reason, NOW - ago, status, ends, name, modname, NOW if voided else None))

async def main():
    tmp = tempfile.mkdtemp(); db = Database(os.path.join(tmp, "t.db")); await db.connect()
    g = Guild(); bot = Bot(db, g); api = ModApi(Dash(bot), srv.ApiError)

    # ---- data -----------------------------------------------------------------------------------
    await case(db, 1, B, "warn", reason="spam", ago=5 * DAY, name="bob_99")
    await case(db, 2, B, "warn", reason="spam again", ago=3 * DAY, name="bob_99")
    await case(db, 3, B, "timeout", reason="raid", ago=3600, status="active", ends=NOW + 7200, name="bob_99", mod=0, modname="OldMod")
    await case(db, 4, B, "kick", ago=9 * DAY, voided=True)                         # voided: not counted
    await case(db, 5, C, "tempban", status="active", ends=NOW + DAY, ago=100, name="carol")
    await case(db, 6, D, "kick", reason="rude", ago=20 * DAY, name="dave_the_great")  # D already left (underscore for LIKE test)
    await case(db, 7, F, "ban", reason="alt", ago=10 * DAY, name="frank")           # F banned (left)
    await db.execute("INSERT INTO case_evidence (guild_id,case_number,filename,stored_path,added_by,added_at) VALUES (1,1,'a.png','x/a.png',?,?)", (MOD, NOW))
    await db.execute("INSERT INTO case_evidence (guild_id,case_number,filename,stored_path,added_by,added_at) VALUES (1,1,'b.png','x/b.png',?,?)", (MOD, NOW))
    await db.execute("INSERT INTO appeals (guild_id,case_number,user_id,reason,status,created_at) VALUES (1,5,?,?,?,?)", (C, "pls", "pending", NOW - 50))
    await db.execute("INSERT INTO warns (guild_id,user_id,moderator_id,reason,created_at) VALUES (1,?,?,?,?)", (B, MOD, "spam", NOW - 5 * DAY))
    await db.execute("INSERT INTO warns (guild_id,user_id,moderator_id,reason,created_at,expired_at) VALUES (1,?,?,?,?,?)", (B, MOD, "old", NOW - 90 * DAY, NOW - DAY))
    await db.execute("INSERT INTO notes (guild_id,user_id,author_id,content,created_at) VALUES (1,?,?,?,?)", (B, MOD, "watch <b>this</b> one", NOW - 100))
    ev = lambda uid, kind, ago, data=None, ch=None, actor=None: db.execute(
        "INSERT INTO member_events (guild_id,user_id,kind,actor_id,channel_id,data,created_at) VALUES (1,?,?,?,?,?,?)",
        (uid, kind, actor, ch, json.dumps(data) if data else None, NOW - ago))
    await ev(B, "join", 2 * DAY); await ev(B, "nickname", DAY, {"old": None, "new": "Bobby"}); await ev(B, "role_add", 3600, {"role_id": 50, "role": "VIP"})
    await ev(B, "voice_join", 600, ch=77); await ev(B, "message_delete", 500, {"message_id": 1, "attachments": 0}, ch=77); await ev(B, "message_edit", 400, {"message_id": 2}, ch=77)
    await ev(D, "join", 40 * DAY); await ev(D, "leave", 19 * DAY, {"roles": [50, 9999]})
    await ev(F, "leave", 9 * DAY); await ev(E, "join", DAY)
    ins = lambda uid, conf, code, inviter, ago, cands=None, reason=None: db.execute(
        "INSERT INTO member_invites (guild_id,user_id,joined_at,code,inviter_id,confidence,reason,candidates) VALUES (1,?,?,?,?,?,?,?)",
        (uid, NOW - ago, code, inviter, conf, reason, json.dumps(cands) if cands else None))
    await ins(E, "exact", "abc", A, DAY); await ins(F, "likely", "abc", A, 11 * DAY, reason="vanished"); await ins(G_, "exact", "abc", A, 3 * DAY)
    await ins(B, "ambiguous", None, None, 2 * DAY, ["x1", "x2"], "Several invites were used at the same moment.")
    await ins(D, "exact", "zzz", C, 40 * DAY); await ins(D, "unknown", None, None, 5 * DAY, reason="vanity")      # D rejoined -> 2 rows
    await db.execute("INSERT INTO invite_codes (guild_id,code,inviter_id,channel_id,created_at,max_uses,uses,deleted_at) VALUES (1,'abc',?,5,?,0,3,NULL)", (A, NOW - 50 * DAY))

    print("pure helpers")
    check("account_created from snowflake is in the past, ~2020+", 1577836800 < mi.account_created(A) < NOW)
    check("known snowflake", mi.account_created(175928847299117063) == 1462015105)          # Discord docs example (2016-04-30 11:18:25 UTC)
    check("like_escape", mi.like_escape("a_b%c\\") == "a\\_b\\%c\\\\")

    print("search")
    r = (await api.members(Req(g, "readonly"))).data
    ids = [i["id"] for i in r["items"]]
    check("default = members in server, newest join first", ids == [str(E), str(B), str(G_), str(C), str(A)])
    check("ids are strings, page size", all(isinstance(i["id"], str) for i in r["items"]) and r["page_size"] == 25 and r["total"] == 5)
    b = next(i for i in r["items"] if i["id"] == str(B))
    check("row: cases exclude voided, active punishment, in_server", b["cases"] == 3 and b["active_punishment"] and b["in_server"] and b["created_at"] == mi.account_created(B))
    r = (await api.members(Req(g, "readonly", {"q": "bob"}))).data
    check("name search (cached member)", [i["id"] for i in r["items"]] == [str(B)])
    r = (await api.members(Req(g, "readonly", {"q": "BOB_99"}))).data
    check("name search is case-insensitive, finds underscore literally", [i["id"] for i in r["items"]] == [str(B)])
    r = (await api.members(Req(g, "readonly", {"q": "dave_the"}))).data
    check("member who LEFT is found by the name saved in a case", [i["id"] for i in r["items"]] == [str(D)] and not r["items"][0]["in_server"])
    r = (await api.members(Req(g, "readonly", {"q": "d_ve"}))).data
    check("LIKE wildcard '_' is NOT a wildcard", r["items"] == [])
    r = (await api.members(Req(g, "readonly", {"q": "%%"}))).data
    check("LIKE wildcard '%' matches nothing", r["items"] == [])
    r = (await api.members(Req(g, "readonly", {"q": "' OR 1=1 --"}))).data
    check("SQL injection text is just text", r["items"] == [] and r["total"] == 0)
    r = (await api.members(Req(g, "readonly", {"q": str(A)}))).data
    check("search by exact user ID", [i["id"] for i in r["items"]] == [str(A)])
    r = (await api.members(Req(g, "readonly", {"q": str(D)}))).data
    check("search by ID of a member who left (known to the DB)", [i["id"] for i in r["items"]] == [str(D)])
    r = (await api.members(Req(g, "readonly", {"q": str(X)}))).data
    check("ID nobody knows -> empty, not a fake row", r["items"] == [] and r["total"] == 0)
    check("1-char text -> 400", await raises(api.members(Req(g, "readonly", {"q": "a"})), 400))
    check("unknown filter -> 400", await raises(api.members(Req(g, "readonly", {"filter": "zzz"})), 400))
    check("no members.view -> 403", await raises(api.members(Req(g, None)), 403))

    print("filters")
    async def fl(flt, **k): return [i["id"] for i in (await api.members(Req(g, "readonly", {"filter": flt, **k}))).data["items"]]
    check("in_server", sorted(await fl("in_server")) == sorted(str(x) for x in (A, B, C, E, G_)))
    check("left (recorded leaves, not currently in the server)", sorted(await fl("left")) == sorted([str(D), str(F)]))
    check("recent (<= 7 days)", sorted(await fl("recent")) == sorted(str(x) for x in (B, E, G_)))
    check("new_accounts (fake old snowflakes -> none)", await fl("new_accounts") == [])
    new_id = ((NOW - 1000) * 1000 - 1420070400000) << 22
    g.members.append(Member(new_id, "newbie", 1)); check("new_accounts finds an account created minutes ago", await fl("new_accounts") == [str(new_id)]); g.members.pop()
    check("punished (any non-voided case), latest case first", await fl("punished") == [str(C), str(B), str(F), str(D)])
    check("multiple_cases (>=2, voided not counted)", await fl("multiple_cases") == [str(B)])
    check("invited_by A", sorted(await fl("invited_by", inviter=str(A))) == sorted(str(x) for x in (E, F, G_)))
    check("invited_by needs an id", await raises(api.members(Req(g, "readonly", {"filter": "invited_by"})), 400) and await raises(api.members(Req(g, "readonly", {"filter": "invited_by", "inviter": "x"})), 400))
    check("combined: q + filter", await fl("punished", q="carol") == [str(C)] and await fl("punished", q="alice") == [])
    check("watchlist filter removed -> 400 unknown filter", await raises(api.members(Req(g, "readonly", {"filter": "watchlist"})), 400))
    r = (await api.members(Req(g, "readonly", {"page": "2"}))).data
    check("paging beyond the end -> empty page, total kept", r["items"] == [] and r["total"] == 5)
    left = (await api.members(Req(g, "readonly", {"filter": "left"}))).data["items"]
    check("left rows carry left_at", all(i["left_at"] for i in left) and not any(i["in_server"] for i in left))
    other = Guild(); other.id = 2; other.members = []
    ro = (await api.members(Req(other, "readonly", {"filter": "punished"}))).data
    check("other server sees none of this server's data", ro["total"] == 0)

    print("profile")
    p = (await api.member(Req(g, "readonly", uid=B))).data
    check("identity + membership", p["member"]["id"] == str(B) and p["member"]["name"] == "Bob_99" and p["membership"]["in_server"] and 2 * DAY - 5 < p["membership"]["duration_seconds"] < 2 * DAY + 60)
    check("timeout shown while active", p["timed_out_until"] and p["timed_out_until"] > NOW)
    check("roles exclude @everyone", p["roles"] == [] )
    pa = (await api.member(Req(g, "readonly", uid=A))).data
    check("roles sorted by position, @everyone excluded", [r["name"] for r in pa["roles"]] == ["Staff", "VIP"] and pa["timed_out_until"] is None)
    check("moderation: counts exclude voided", p["moderation"]["cases_total"] == 3 and len(p["moderation"]["cases"]) == 4 and p["moderation"]["counts"] == {"warn": 2, "timeout": 1})
    check("voided case flagged", next(c for c in p["moderation"]["cases"] if c["number"] == 4)["voided"])
    check("active punishments", [c["number"] for c in p["moderation"]["active"]] == [3])
    check("warn counts (active/expired)", p["moderation"]["warns"] == {"total": 2, "active": 1, "expired": 1})
    check("moderator 0 = unknown, never invented", next(c for c in p["moderation"]["cases"] if c["number"] == 3)["moderator_id"] is None)
    check("evidence count visible to readonly? NO (needs trial)", p["moderation"]["cases"][-1]["evidence_count"] is None and not p["moderation"]["evidence_visible"])
    check("notes hidden from readonly", p["notes"] is None and p["messages"] is None)
    pt = (await api.member(Req(g, "trial", uid=B))).data
    c1 = next(c for c in pt["moderation"]["cases"] if c["number"] == 1)
    check("trial sees evidence count + notes + message counts", c1["evidence_count"] == 2 and pt["notes"][0]["content"].startswith("watch") and pt["messages"] == {"deleted": 1, "edited": 1})
    check("note content returned raw (UI escapes)", "<b>" in pt["notes"][0]["content"])
    kinds = [t["kind"] for t in p["timeline"]]
    check("timeline merges cases + events, newest first", p["timeline"] == sorted(p["timeline"], key=lambda t: -t["at"]) and "timeout" in kinds and "nickname" in kinds and "role_add" in kinds and "join" in kinds)
    check("timeline never includes message events (no content, no ids)", not any(k.startswith("message_") for k in kinds))
    check("voided case still shown in timeline, flagged", any(t["source"] == "case" and t["number"] == 4 and t["voided"] for t in p["timeline"]))
    check("invite: ambiguous join shows candidates, no inviter asserted", p["invite"]["latest"]["confidence"] == "ambiguous" and p["invite"]["latest"]["candidates"] == ["x1", "x2"] and p["invite"]["latest"]["inviter_id"] is None)
    pc = (await api.member(Req(g, "readonly", uid=C))).data
    check("appeal status on its case + in timeline", pc["moderation"]["cases"][0]["appeal"]["status"] == "pending" and any(t["source"] == "appeal" for t in pc["timeline"]))
    check("member with no invite row: tracked=false", pc["invite"]["tracked"] is False and pc["invite"]["latest"] is None)
    pa = (await api.member(Req(g, "readonly", uid=A))).data
    s = pa["invite"]["invited"]
    check("inviter summary: total/remaining/left/banned", (s["total"], s["remaining"], s["left"], s["banned"]) == (3, 2, 0, 1) and (s["exact"], s["likely"]) == (2, 1))
    check("codes created by A listed", [c["code"] for c in pa["invite"]["codes_created"]] == ["abc"] and pa["invite"]["codes_created"][0]["uses"] == 3)
    pd = (await api.member(Req(g, "readonly", uid=D))).data
    check("left member: not in server, left_at, stay length, roles at leave (deleted role named)", not pd["membership"]["in_server"] and pd["membership"]["left_at"] == NOW - 19 * DAY
          and abs(pd["membership"]["last_stay_seconds"] - 21 * DAY) < 5 and [r["name"] for r in pd["roles"]] == ["VIP", "(deleted role)"] and pd["roles_note"])
    check("rejoin: two join rows -> history, two joins noted", len(pd["invite"]["history"]) == 2 and pd["invite"]["latest"]["confidence"] == "unknown" and pd["membership"]["joins_recorded"] == 1)
    check("left member name from saved case", pd["member"]["name"] == "dave_the_great" and pd["member"]["known"] is False)
    check("unknown member -> 404", await raises(api.member(Req(g, "readonly", uid=X)), 404))
    check("bad id -> 400", await raises(api.member(Req(g, "readonly", uid="abc")), 400) and await raises(api.member(Req(g, "readonly", uid="0")), 400))
    check("no tier -> 403", await raises(api.member(Req(g, None, uid=B)), 403))
    check("no case data -> moderation counts are zero, not invented", (await api.member(Req(g, "readonly", uid=E))).data["moderation"]["cases_total"] == 0)
    await mp.set_override(db, 1, "cases.view", "senior")
    ph = (await api.member(Req(g, "readonly", uid=B))).data
    check("override hides cases from readonly: moderation null, timeline has no cases", ph["moderation"] is None and not any(t["source"] == "case" for t in ph["timeline"]))
    await mp.set_override(db, 1, "cases.view", None)

    print("session API: staff-only servers")
    class SrvBot:
        owner_id = 555
        def __init__(self, db, g): self.db, self.guilds = db, [g]
        def get_guild(self, i): return self.guilds[0] if self.guilds[0].id == i else None
    class AdminGuildMember(Member):
        pass
    helpers_is_admin = srv.helpers.is_admin
    async def fake_admin(bot, member): return getattr(member, "_admin", False)
    srv.helpers.is_admin = fake_admin
    try:
        sg = Guild(); sg.members.append(Member(MOD, "modguy", 100, [sg.everyone, sg.r_mod])); sg.members.append(Member(ADMIN, "adm", 100, [sg.everyone]))
        sg.members[-1]._admin = True; sg.member_count = 7; sg.icon = None
        for m_ in sg.members: m_.guild = sg
        await mp.set_role_map(db, 1, {51: "moderator"}, 1)
        d = srv.Dashboard.__new__(srv.Dashboard); d.bot = SrvBot(db, sg); d.client_id = "1"
        d._is_music_admin = lambda uid: False
        async def member_(guild, uid): return guild.get_member(uid)
        d._member = member_
        for uid, expect in ((ADMIN, False), (MOD, True)):
            out = (await srv.Dashboard.api_session(d, {"session": {"user_id": uid, "name": "n", "avatar": None}})).data
            gl = out["guilds"]
            check(f"user {'staff' if expect else 'admin'}: server listed, staff_only={expect}", len(gl) == 1 and gl[0]["staff_only"] is expect and (gl[0].get("tier") == "moderator" if expect else "tier" not in gl[0]))
        sg.members.append(Member(B + 1, "plain", 5, [sg.everyone])); sg.members[-1].guild = sg
        out = (await srv.Dashboard.api_session(d, {"session": {"user_id": B + 1, "name": "n", "avatar": None}})).data
        # Self-Service Panel (Feature 1): a plain member now sees the server, flagged member_only (no staff/admin pages)
        gl = out["guilds"]
        check("plain member: listed only as member_only (self-service), no tier", len(gl) == 1 and gl[0].get("member_only") is True and gl[0]["staff_only"] is True and "tier" not in gl[0])
        check("old admin routes still refuse staff (404, same as before)", await raises(srv.Dashboard._authorize(d, {"user_id": MOD}, "1"), 404))
    finally:
        srv.helpers.is_admin = helpers_is_admin

    print(f"\n{passed} ok, {failed} failed  [{'stubs' if STUB_DISCORD else 'real discord'}]")
    sys.exit(1 if failed else 0)
asyncio.run(main())

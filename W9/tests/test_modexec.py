"""Moderation V2 / Phase 3a: shared action executor (utils/modexec.py).
Discord is FAKED (see stubs.py), SQLite is real.  Run:  python tests/test_modexec.py"""
import asyncio, json, os, sys, tempfile, time
from datetime import datetime, timedelta, timezone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stubs import STUB_DISCORD  # noqa
import discord
from database import Database
from utils import modexec as mx, modlog, modauditlog, modperms

passed = failed = 0
def check(name, cond, extra=""):
    global passed, failed
    if cond: passed += 1; print("  ok  ", name)
    else: failed += 1; print("  FAIL", name, extra)

from modfakes import *  # noqa
import modfakes
from modfakes import Obj, Perms, FULL, Role, EVERY, Voice, Chan, Member, Guild, User, Bot

ROLEMAP = {}
async def count(db, table, where="1=1", p=()): return await db.fetchval(f"SELECT COUNT(*) FROM {table} WHERE guild_id=1 AND {where}", p, 0)

async def main():
    db = Database(os.path.join(tempfile.mkdtemp(), "t.db")); await db.connect()
    g = Guild(); bot = Bot(db, g)
    ADMINM = g.add(100, "boss", [g.r_admin])                  # actor, top role 50
    MODM = g.add(101, "modguy", [g.r_mod])                    # lower actor, top role 30
    alice = g.add(200, "alice", [g.r_vip]); bob = g.add(201, "bob", [g.r_vip, g.r_low]); carl = g.add(202, "carl")
    owner = g.add(900, "owner", [g.r_admin]); big = g.add(203, "bigmod", [g.r_high])
    bot.users[300] = User(300, "ghost")                       # exists on Discord, not in this server
    await db.set("guild_config", 1, quarantine_role=14, dm_on_punish=0)
    actor = ADMINM

    print("registry")
    check("17 actions, unique keys", len(mx.SPECS) == 17 and len(mx.BY_KEY) == 17)
    check("every audit name is a known audit action", all(s.audit in modauditlog.ACTIONS for s in mx.SPECS))
    check("every case action is a known case action", all(s.case is None or s.case in modlog.ACTIONS for s in mx.SPECS))
    check("every capability exists in modperms", all(s.cap in modperms.CAPS for s in mx.SPECS))
    check("only low/high caps; bulk cap is high", {s.cap for s in mx.SPECS} == {"actions.low", "actions.high"} and mx.BULK_CAP == "actions.high")
    check("punitive actions need a reason", all(mx.BY_KEY[k].reason == "required" for k in ("warn", "timeout", "kick", "ban", "tempban", "softban", "quarantine", "strip")))

    print("request cleaning")
    S = mx.BY_KEY
    check("reason required (too short)", mx.clean_request(S["warn"], {}, "a")[2] is not None and mx.clean_request(S["warn"], {}, None)[2] is not None)
    check("reason optional for reversals", mx.clean_request(S["untimeout"], {}, None)[2] is None)
    check("timeout duration parsed", mx.clean_request(S["timeout"], {"duration": "2h"}, "spam")[0] == {"duration": 7200})
    check("timeout > 28d refused", mx.clean_request(S["timeout"], {"duration": "29d"}, "spam")[2] is not None and mx.clean_request(S["timeout"], {"duration": "28d"}, "spam")[2] is None)
    check("duration missing / junk refused", mx.clean_request(S["timeout"], {}, "spam")[2] and mx.clean_request(S["timeout"], {"duration": "soon"}, "spam")[2] and mx.clean_request(S["tempban"], {"duration": True}, "x y z")[2])
    check("quarantine duration optional", mx.clean_request(S["quarantine"], {}, "raid")[2] is None and mx.clean_request(S["quarantine"], {"duration": "1d"}, "raid")[0] == {"duration": 86400})
    check("delete_hours bounds", mx.clean_request(S["ban"], {"delete_hours": 169}, "abc")[2] and mx.clean_request(S["ban"], {"delete_hours": "x"}, "abc")[2] and mx.clean_request(S["ban"], {"delete_hours": 24}, "abc")[0] == {"delete_hours": 24})
    check("nickname 1..32", mx.clean_request(S["nickname"], {"nickname": "x" * 33}, None)[2] and mx.clean_request(S["nickname"], {"nickname": "  "}, None)[2] and mx.clean_request(S["nickname"], {"nickname": " Bob "}, None)[0] == {"nickname": "Bob"})
    check("role / warn_id must be ids", mx.clean_request(S["role_add"], {"role": "x"}, None)[2] and mx.clean_request(S["unwarn"], {"warn_id": "-1"}, None)[2] and mx.clean_request(S["role_add"], {"role": "12"}, None)[0] == {"role": 12})
    check("params of the wrong type don't crash", mx.clean_request(S["warn"], "junk", "good reason")[2] is None)
    check("targets: ids only, deduped", mx.clean_targets(["200", 200, "201"], S["warn"])[0] == [200, 201] and mx.clean_targets(["x"], S["warn"])[1] and mx.clean_targets([], S["warn"])[1] and mx.clean_targets("200", S["warn"])[1])
    check("targets: max 25, single-only actions", mx.clean_targets([str(i + 1) for i in range(26)], S["warn"])[1] and mx.clean_targets(["1", "2"], S["unwarn"])[1] and mx.clean_targets(["1", "2"], S["nickname"])[1])

    print("planning is a pure dry run")
    before = [await count(db, t) for t in ("cases", "warns", "mod_audit", "temp_actions")]
    pl = await mx.build_plan(bot, g, actor, "timeout", ["200", "201", "900", "100", "999999"], {"duration": "1h"}, "spamming")
    after = [await count(db, t) for t in ("cases", "warns", "mod_audit", "temp_actions")]
    check("no rows written, nobody touched", before == after and all(not m.calls for m in g.members))
    by = {t.user_id: t for t in pl.targets}
    check("eligible members planned", by[200].ok and by[201].ok and "1h" in by[200].summary)
    check("owner refused (hierarchy)", not by[900].ok and by[900].code == "hierarchy" and "owner" in by[900].problem)
    check("self refused", not by[100].ok and "yourself" in by[100].problem)
    check("not in server refused", not by[999999].ok and by[999999].code == "not_in_server")
    check("plan JSON shape", pl.out()["eligible"] == 2 and pl.out()["skipped"] == 3 and pl.out()["targets"][0]["user_id"] == "200")
    low = await mx.build_plan(bot, g, MODM, "timeout", ["200", "203", "100"], {"duration": "1h"}, "spamming")
    lb = {t.user_id: t for t in low.targets}
    check("lower-ranked actor: can act on VIP, not on higher/equal roles", lb[200].ok and not lb[203].ok and lb[203].code == "hierarchy" and not lb[100].ok)
    adm = g.add(205, "adm", [g.r_low], admin=True)
    check("can't time out an administrator", not (await mx.build_plan(bot, g, actor, "timeout", ["205"], {"duration": "1h"}, "xxx")).targets[0].ok)
    higher = g.add(206, "above_bot", [g.r_admin, Role(99, "Top", 100)])
    check("member above the bot -> refused with a clear reason (server owner as actor, so only the bot's rank blocks)", "bot's role" in (await mx.build_plan(bot, g, owner, "kick", ["206"], {}, "xxx")).targets[0].problem
          and "equal to or above yours" in (await mx.build_plan(bot, g, actor, "kick", ["206"], {}, "xxx")).targets[0].problem)
    g.me.guild_permissions = Perms(); pm = await mx.build_plan(bot, g, actor, "kick", ["200"], {}, "xxx")
    check("bot missing permission -> whole plan refused (bot_perms)", pm.error and pm.code == "bot_perms" and "Kick Members" in pm.error)
    g.me.guild_permissions = Perms(**FULL)
    check("unknown action / no actor", (await mx.build_plan(bot, g, actor, "nuke", ["200"], {}, "xxx")).error and (await mx.build_plan(bot, g, None, "warn", ["200"], {}, "xxx")).code == "denied")

    print("warn / unwarn")
    r = await mx.execute(bot, g, actor, "warn", ["200"], {}, "bad words")
    case = await db.fetchone("SELECT * FROM cases WHERE guild_id=1 AND user_id=200 AND action='warn'")
    check("warn: ok, warning row + case (source dashboard, our moderator)", r["ok"] and await count(db, "warns", "user_id=200") == 1 and case["source"] == "dashboard" and case["moderator_id"] == 100)
    check("warn: audit entry has actor, target, case, reason", (await db.fetchone("SELECT * FROM mod_audit WHERE action='warn'"))["case_number"] == case["number"])
    check("warn result message mentions case and count", f"#{case['number']}" in r["results"][0]["message"] and "1 active" in r["results"][0]["message"])
    wid = (await db.fetchone("SELECT id FROM warns WHERE user_id=200"))["id"]
    r = await mx.execute(bot, g, actor, "unwarn", ["200"], {"warn_id": wid}, None)
    check("unwarn: row deleted + 'unwarn' case + audit warn_remove", r["ok"] and await count(db, "warns", "user_id=200") == 0 and await count(db, "cases", "action='unwarn'") == 1 and await count(db, "mod_audit", "action='warn_remove'") == 1)
    r = await mx.execute(bot, g, actor, "unwarn", ["200"], {"warn_id": wid}, None)
    check("unwarn of a missing / foreign warning refused", not r["ok"] and r["results"][0]["code"] == "not_found")
    await db.execute("INSERT INTO warns (guild_id,user_id,moderator_id,reason,created_at) VALUES (1,201,100,'x',1)")
    fw = (await db.fetchone("SELECT id FROM warns WHERE user_id=201"))["id"]
    check("can't remove another member's warning through this member", not (await mx.execute(bot, g, actor, "unwarn", ["200"], {"warn_id": fw}, None))["ok"] and await count(db, "warns", "user_id=201") == 1)

    print("timeout / untimeout")
    r = await mx.execute(bot, g, actor, "timeout", ["200"], {"duration": "2h"}, "raid")
    check("timeout applied on Discord + case with duration + ends_at + audit", r["ok"] and alice.calls[-1][0] == "timeout" and alice.calls[-1][1] == timedelta(hours=2)
          and (await db.fetchone("SELECT * FROM cases WHERE user_id=200 AND action='timeout'"))["duration"] == 7200 and await count(db, "mod_audit", "action='timeout'") == 1)
    check("timeout case is active with ends_at", (await db.fetchone("SELECT status, ends_at FROM cases WHERE user_id=200 AND action='timeout'"))["status"] == "active")
    r = await mx.execute(bot, g, actor, "untimeout", ["200"], {}, None)
    check("untimeout (reuses modactions.revoke_timeout): removed + case + old case marked reverted", r["ok"] and alice.timed_out_until is None
          and (await db.fetchone("SELECT status FROM cases WHERE user_id=200 AND action='timeout'"))["status"] == "reverted")
    check("untimeout when not timed out is refused in the plan", (await mx.execute(bot, g, actor, "untimeout", ["200"], {}, None))["results"][0]["code"] == "not_active")

    print("kick / softban")
    k = g.add(210, "kickme", [g.r_low])
    r = await mx.execute(bot, g, actor, "kick", ["210"], {}, "trolling")
    check("kick: gone from server, case, audit", r["ok"] and g.get_member(210) is None and await count(db, "cases", "action='kick' AND user_id=210") == 1 and await count(db, "mod_audit", "action='kick'") == 1)
    k2 = g.add(211, "kickfail", [g.r_low]); k2.fail = discord.Forbidden
    r = await mx.execute(bot, g, actor, "kick", ["211"], {}, "trolling")
    check("kick refused by Discord: honest failure, says the case already exists, NO audit entry", not r["ok"] and "already recorded" in r["results"][0]["message"] and await count(db, "mod_audit", "target_id=211") == 0)
    s = g.add(212, "soft", [g.r_low])
    r = await mx.execute(bot, g, actor, "softban", ["212"], {}, "cleanup")
    check("softban: banned with 24h delete then unbanned, case", r["ok"] and g.ban_calls[-1][:2] == (212, 86400) and 212 in g.unbanned and await count(db, "cases", "action='softban'") == 1)

    print("ban / tempban / unban")
    r = await mx.execute(bot, g, actor, "ban", ["202"], {"delete_hours": 24}, "alt account")
    check("ban member: banned, delete hours passed, permanent case (status active)", r["ok"] and g.ban_calls[-1][:2] == (202, 86400) and (await db.fetchone("SELECT status, duration FROM cases WHERE user_id=202 AND action='ban'"))["status"] == "active")
    r = await mx.execute(bot, g, actor, "ban", ["202"], {}, "again")
    check("ban twice refused (already banned)", not r["ok"] and r["results"][0]["code"] == "not_active")
    r = await mx.execute(bot, g, actor, "ban", ["300"], {}, "left already")
    check("ban a user who is NOT in the server (by ID)", r["ok"] and 300 in g.banned and await count(db, "cases", "user_id=300 AND action='ban'") == 1)
    check("ban a nonexistent ID refused", (await mx.execute(bot, g, actor, "ban", ["301"], {}, "who is this"))["results"][0]["code"] == "not_found")
    t = g.add(213, "temp", [g.r_low])
    r = await mx.execute(bot, g, actor, "tempban", ["213"], {"duration": "3d"}, "cooling off")
    row = await db.fetchone("SELECT * FROM temp_actions WHERE user_id=213")
    check("tempban: temp_actions row expires in ~3d + tempban case", r["ok"] and row["action"] == "ban" and abs(row["expires_at"] - (time.time() + 3 * 86400)) < 10 and await count(db, "cases", "action='tempban' AND user_id=213") == 1)
    r = await mx.execute(bot, g, actor, "unban", ["300"], {}, None)
    check("unban (reuses modactions.revoke_ban): unbanned + 'unban' case + ban case reverted", r["ok"] and 300 not in g.banned
          and (await db.fetchone("SELECT status FROM cases WHERE user_id=300 AND action='ban'"))["status"] == "reverted")
    check("unban someone not banned refused", (await mx.execute(bot, g, actor, "unban", ["300"], {}, None))["results"][0]["code"] == "not_active")
    check("unban removes the temp_actions row", (await mx.execute(bot, g, actor, "unban", ["213"], {}, None))["ok"] and await count(db, "temp_actions", "user_id=213") == 0)
    g.me.fail = discord.Forbidden
    r = await mx.execute(bot, g, actor, "ban", ["201"], {}, "should fail")
    g.me.fail = None
    check("ban refused by Discord: failure reported, NO case, NO audit", not r["ok"] and await count(db, "cases", "user_id=201 AND action='ban'") == 0 and await count(db, "mod_audit", "target_id=201 AND action='ban'") == 0)

    print("quarantine / strip / roles / nickname / voice")
    r = await mx.execute(bot, g, actor, "quarantine", ["201"], {"duration": "1d"}, "suspicious")
    check("quarantine: role given, temp_actions timer, case", r["ok"] and g.r_quar in bob.roles and await count(db, "temp_actions", "user_id=201 AND action='quarantine'") == 1 and await count(db, "cases", "action='quarantine'") == 1)
    check("quarantine twice refused", (await mx.execute(bot, g, actor, "quarantine", ["201"], {}, "again again"))["results"][0]["code"] == "not_active")
    r = await mx.execute(bot, g, actor, "unquarantine", ["201"], {}, None)
    check("unquarantine: role gone, timer removed, 'unquarantine' case", r["ok"] and g.r_quar not in bob.roles and await count(db, "temp_actions", "user_id=201") == 0 and await count(db, "cases", "action='unquarantine'") == 1)
    await db.set("guild_config", 1, quarantine_role=None)
    check("quarantine without a configured role: clear refusal, no silent fallback", "No quarantine role" in (await mx.execute(bot, g, actor, "quarantine", ["201"], {}, "no role"))["results"][0]["message"])
    await db.set("guild_config", 1, quarantine_role=14)
    r = await mx.execute(bot, g, actor, "strip", ["201"], {}, "compromised")
    check("strip: removes only removable roles (not managed / not default)", r["ok"] and set(bob.calls[-1][1]) == {12, 13} and await count(db, "cases", "action='strip'") == 1)
    sm = g.add(214, "stripme", [g.r_vip, g.r_managed, g.r_high])
    pl = await mx.build_plan(bot, g, MODM, "strip", ["214"], {}, "xxxx")
    check("strip by a lower actor: refused (member holds a role above the actor)", not pl.targets[0].ok)
    sm2 = g.add(215, "stripme2", [g.r_vip, g.r_managed])
    pl = await mx.build_plan(bot, g, MODM, "strip", ["215"], {}, "xxxx")
    check("strip skips managed roles", pl.targets[0].ok and "1 role" in pl.targets[0].summary)
    carl2 = g.add(216, "carl2")
    n_cases = await count(db, "cases"); r = await mx.execute(bot, g, actor, "role_add", ["216"], {"role": "13"}, None)
    check("role_add: role given, audit role_change, no case created", r["ok"] and g.r_low in carl2.roles and await count(db, "cases") == n_cases and json.loads((await db.fetchone("SELECT new_state FROM mod_audit WHERE target_id=216"))["new_state"])["role"]["name"] == "Low")
    for rid, why in ((17, "above"), (15, "above"), (16, "managed"), (1, "everyone"), (999, "missing")):
        pr = await mx.build_plan(bot, g, actor if rid != 17 else MODM, "role_add", ["216"], {"role": str(rid)}, None)
        check(f"role_add refuses a {why} role", not pr.targets[0].ok, pr.targets[0].problem)
    check("role_add of a role the member has / role_remove of one they don't: refused", not (await mx.execute(bot, g, actor, "role_add", ["216"], {"role": "13"}, None))["ok"] and not (await mx.execute(bot, g, actor, "role_remove", ["216"], {"role": "12"}, None))["ok"])
    r = await mx.execute(bot, g, actor, "role_remove", ["216"], {"role": "13"}, None)
    check("role_remove works", r["ok"] and g.r_low not in carl2.roles)
    r = await mx.execute(bot, g, actor, "nickname", ["216"], {"nickname": "Neo"}, None)
    a = await db.fetchone("SELECT * FROM mod_audit WHERE action='nickname_change' ORDER BY id DESC")
    check("nickname: changed, audit has old and new, no case", r["ok"] and carl2.nick == "Neo" and json.loads(a["new_state"])["nickname"] == "Neo" and json.loads(a["previous_state"])["nickname"] is None)
    check("nickname same value refused; reset clears; reset again refused", not (await mx.execute(bot, g, actor, "nickname", ["216"], {"nickname": "Neo"}, None))["ok"]
          and (await mx.execute(bot, g, actor, "nickname_reset", ["216"], {}, None))["ok"] and carl2.nick is None and not (await mx.execute(bot, g, actor, "nickname_reset", ["216"], {}, None))["ok"])
    check("nickname refused on the owner", not (await mx.build_plan(bot, g, actor, "nickname", ["900"], {"nickname": "x"}, None)).targets[0].ok)
    vm = g.add(217, "talker", [g.r_low]); vm.voice = Voice(Chan(55, "General"))
    r = await mx.execute(bot, g, actor, "voice_disconnect", ["217"], {}, "mic spam")
    c = await db.fetchone("SELECT * FROM cases WHERE user_id=217 AND action='voice_disconnect'")
    check("voice_disconnect: moved out, case with the channel, audit", r["ok"] and vm.voice is None and c["channel_id"] == 55 and await count(db, "mod_audit", "action='voice_disconnect'") == 1)
    check("voice_disconnect when not in voice refused", (await mx.execute(bot, g, actor, "voice_disconnect", ["217"], {}, None))["results"][0]["code"] == "not_active")

    print("bulk")
    pool = [g.add(400 + i, f"u{i}", [g.r_low]) for i in range(4)]
    r = await mx.execute(bot, g, actor, "warn", ["400", "401", "402"], {}, "bulk warn", confirm_count=2, delay=0)
    check("bulk: confirm_count must match the eligible count (stale preview refused, nothing done)", not r["ok"] and r["code"] == "stale" and await count(db, "warns", "user_id BETWEEN 400 AND 402") == 0)
    r = await mx.execute(bot, g, actor, "warn", ["400", "401", "402"], {}, "bulk warn", confirm_count=3, delay=0)
    check("bulk: each member gets own warning, case and audit row", r["ok"] and r["summary"] == {"applied": 3, "failed": 0, "skipped": 0} and await count(db, "warns", "user_id BETWEEN 400 AND 402") == 3 and await count(db, "mod_audit", "action='warn' AND target_id BETWEEN 400 AND 402") == 3)
    pool[1].fail = discord.Forbidden
    r = await mx.execute(bot, g, actor, "timeout", ["400", "401", "402", "100", "999"], {"duration": "1h"}, "bulk to", confirm_count=3, delay=0)
    check("bulk: one Discord failure doesn't stop the others; ineligible are skipped", r["code"] == "partial" and r["summary"] == {"applied": 2, "failed": 1, "skipped": 2}
          and [x["applied"] for x in r["results"]] == [True, False, True, False, False])
    check("bulk: the failed one left no case or audit entry", await count(db, "cases", "user_id=401 AND action='timeout'") == 0 and await count(db, "mod_audit", "target_id=401 AND action='timeout'") == 0)
    r = await mx.execute(bot, g, actor, "timeout", ["100", "900"], {"duration": "1h"}, "nobody", confirm_count=0, delay=0)
    check("nothing eligible -> clear error, nothing done", not r["ok"] and r["code"] == "nothing")

    print("stale preview can't bypass checks")
    stale = g.add(420, "promoted", [g.r_low])
    pv = await mx.build_plan(bot, g, MODM, "timeout", ["420"], {"duration": "1h"}, "xxxx")
    stale.roles.append(g.r_admin)                                         # got promoted after the preview
    r = await mx.execute(bot, g, MODM, "timeout", ["420"], {"duration": "1h"}, "xxxx")
    check("preview said ok, execute re-checks hierarchy and refuses", pv.targets[0].ok and not r["ok"] and not stale.calls)

    print("DM toggle")
    d1 = g.add(430, "dm1", [g.r_low]); d2 = g.add(431, "dm2", [g.r_low]); d3 = g.add(432, "dm3", [g.r_low])
    await db.set("guild_config", 1, dm_on_punish=0)
    await mx.execute(bot, g, actor, "warn", ["430"], {}, "dm default off", dm=None)
    await mx.execute(bot, g, actor, "warn", ["431"], {}, "dm forced on", dm=True)
    await db.set("guild_config", 1, dm_on_punish=1)
    await mx.execute(bot, g, actor, "warn", ["432"], {}, "dm forced off", dm=False)
    check("dm=None follows the server setting (off -> no DM), dm=True forces a DM, dm=False suppresses it", not d1.dms and len(d2.dms) == 1 and not d3.dms)
    d4 = g.add(433, "dm4", [g.r_low]); await mx.execute(bot, g, actor, "warn", ["433"], {}, "server on", dm=None)
    check("dm=None with the setting on -> DM sent", len(d4.dms) == 1)

    print("concurrency")
    c1 = g.add(440, "dbl", [g.r_low])
    mx._inflight.add((1, 440, "warn"))
    r = await mx.execute(bot, g, actor, "warn", ["440"], {}, "double click")
    mx._inflight.discard((1, 440, "warn"))
    check("same action on the same member in flight -> busy, nothing written", r["results"][0]["code"] == "busy" and await count(db, "warns", "user_id=440") == 0)
    check("inflight is released after a run", not any(k[1] == 440 for k in mx._inflight) and (await mx.execute(bot, g, actor, "warn", ["440"], {}, "second try"))["ok"])

    print("actor resolution")
    check("member actor found", (await mx.resolve_actor(bot, g, 100)) is ADMINM)
    bot.users[777] = User(777, "botowner")
    check("bot owner outside the server -> plain user", (await mx.resolve_actor(bot, g, 777)).id == 777)
    check("stranger -> None", await mx.resolve_actor(bot, g, 4242) is None)
    ow = await mx.build_plan(bot, g, bot.users[777], "timeout", ["200"], {"duration": "1h"}, "owner acting")
    check("bot-owner actor (no roles): hierarchy limited to owner/bot/bot-rank", ow.targets[0].ok and not (await mx.build_plan(bot, g, bot.users[777], "timeout", ["900"], {"duration": "1h"}, "owner acting")).targets[0].ok)
    print(f"\n{passed} ok, {failed} failed" + ("  [stubs]" if STUB_DISCORD else ""))
    sys.exit(1 if failed else 0)
asyncio.run(main())

"""Feature 5 / stage 5E: temporary roles (utils/temproles.py + role_add/role_remove in utils/modexec.py + the temp_roles table).
Discord is FAKED (see stubs.py / modfakes.py), SQLite is real.  Run:  python tests/test_temproles.py"""
import asyncio, json, os, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stubs import STUB_DISCORD  # noqa
import discord
from database import Database
from utils import modexec as mx, temproles
from modfakes import *  # noqa
from modfakes import Obj, Guild, Bot

passed = failed = 0
def check(name, cond, extra=""):
    global passed, failed
    if cond: passed += 1; print("  ok  ", name)
    else: failed += 1; print("  FAIL", name, extra)
async def rows(db, where="1=1", p=()): return await db.fetchall(f"SELECT * FROM temp_roles WHERE {where}", p)

async def main():
    db = Database(os.path.join(tempfile.mkdtemp(), "t.db")); await db.connect()
    g = Guild(); bot = Bot(db, g); bot.get_guild = lambda i: g if i == 1 else None; bot.user = Obj(id=555)
    actor = g.add(100, "boss", [g.r_admin])
    alice = g.add(200, "alice"); bob = g.add(201, "bob"); carl = g.add(202, "carl")
    await db.set("guild_config", 1, dm_on_punish=0)
    VIP, LOW = g.r_vip, g.r_low
    now = int(time.time())

    print("request cleaning / plan")
    S = mx.BY_KEY
    check("role_add accepts an optional duration", S["role_add"].duration == "optional" and mx.clean_request(S["role_add"], {"role": "12", "duration": "2h"}, None)[0] == {"role": 12, "duration": 7200})
    check("role_add without duration is unchanged", mx.clean_request(S["role_add"], {"role": "12"}, None)[0] == {"role": 12})
    check("role_add bad / too long duration refused", mx.clean_request(S["role_add"], {"role": "12", "duration": "soon"}, None)[2] and mx.clean_request(S["role_add"], {"role": "12", "duration": "400d"}, None)[2])
    check("role_remove has no duration", S["role_remove"].duration == "none")
    pl = await mx.build_plan(bot, g, actor, "role_add", ["200"], {"role": str(LOW.id), "duration": "1h"}, None)
    check("preview mentions the time and writes nothing", pl.targets[0].ok and "for 1h" in pl.targets[0].summary and not await rows(db) and LOW not in alice.roles, pl.targets[0].summary)

    print("giving a temporary role")
    r = await mx.execute(bot, g, actor, "role_add", ["200"], {"role": str(LOW.id), "duration": "1h"}, None)
    tr = await rows(db)
    check("role given and one timer row stored", r["ok"] and LOW in alice.roles and len(tr) == 1 and tr[0]["user_id"] == 200 and tr[0]["role_id"] == LOW.id and tr[0]["created_by"] == 100)
    check("expiry is about 1 hour away", abs(tr[0]["expires_at"] - (now + 3600)) < 30)
    check("result text and audit say how long", "removed in 1h" in r["results"][0]["message"] and json.loads((await db.fetchone("SELECT new_state FROM mod_audit WHERE target_id=200"))["new_state"]).get("seconds") == 3600)
    r2 = await mx.execute(bot, g, actor, "role_add", ["201"], {"role": str(LOW.id)}, None)
    check("role_add without duration creates NO timer", r2["ok"] and LOW in bob.roles and len(await rows(db)) == 1)
    check("adding it again to the same member is still refused (already has it)", not (await mx.execute(bot, g, actor, "role_add", ["200"], {"role": str(LOW.id), "duration": "2h"}, None))["ok"] and len(await rows(db)) == 1)
    await temproles.schedule(db, 1, 200, LOW.id, now + 100, 100)
    check("schedule() twice for the same member+role keeps ONE row and restarts the timer", len(await rows(db)) == 1 and (await rows(db))[0]["expires_at"] == now + 100)
    await temproles.schedule(db, 1, 200, LOW.id, now + 3600, 100)

    print("expiry loop")
    out = await temproles.expire_due(bot, now + 10)
    check("nothing is removed before the time", out == {"removed": 0, "skipped": 0, "failed": 0, "retry": 0} and LOW in alice.roles and len(await rows(db)) == 1)
    n_audit = await db.fetchval("SELECT COUNT(*) FROM mod_audit", (), 0)
    out = await temproles.expire_due(bot, now + 3601)
    a = await db.fetchone("SELECT * FROM mod_audit ORDER BY id DESC LIMIT 1")
    check("after the time the role is taken back and the row is gone", out["removed"] == 1 and LOW not in alice.roles and not await rows(db), str(out))
    check("expiry is audited (role_change, system, actor = the bot)", await db.fetchval("SELECT COUNT(*) FROM mod_audit", (), 0) == n_audit + 1 and a["action"] == "role_change" and a["source"] == "system" and a["actor_id"] == 555 and a["target_id"] == 200 and json.loads(a["new_state"])["change"] == "expired")
    check("other members with the same role (no timer) keep it", LOW in bob.roles)
    out = await temproles.expire_due(bot, now + 9999)
    check("running again does nothing", out["removed"] == 0 and LOW in bob.roles)

    print("edge cases")
    await temproles.schedule(db, 1, 202, VIP.id, now - 5, 100)                                  # member does not have the role any more
    out = await temproles.expire_due(bot, now)
    check("member no longer has the role: row dropped quietly, no audit", out["skipped"] == 1 and not await rows(db) and await db.fetchval("SELECT COUNT(*) FROM mod_audit", (), 0) == n_audit + 1)
    await temproles.schedule(db, 1, 999, VIP.id, now - 5, 100)                                  # member left the server
    await temproles.schedule(db, 1, 200, 424242, now - 5, 100)                                  # role was deleted
    await temproles.schedule(db, 7, 200, VIP.id, now - 5, 100)                                  # server the bot is not in
    out = await temproles.expire_due(bot, now)
    check("member left / role deleted / unknown server: rows dropped", out["skipped"] == 3 and not await rows(db), str(out))
    carl.roles.append(VIP); await temproles.schedule(db, 1, 202, VIP.id, now - 5, 100); carl.fail = discord.Forbidden
    out = await temproles.expire_due(bot, now); a = await db.fetchone("SELECT * FROM mod_audit ORDER BY id DESC LIMIT 1")
    check("Discord refuses (Forbidden): row dropped, role kept, failure audited", out["failed"] == 1 and VIP in carl.roles and not await rows(db) and json.loads(a["new_state"])["change"] == "expire_failed" and "too low" in a["reason"], str(out))
    await temproles.schedule(db, 1, 202, VIP.id, now - 5, 100); carl.fail = discord.HTTPException
    out = await temproles.expire_due(bot, now)
    check("temporary Discord error: row kept for a retry", out["retry"] == 1 and len(await rows(db)) == 1 and VIP in carl.roles, str(out))
    carl.fail = None; out = await temproles.expire_due(bot, now)
    check("retry works once Discord answers", out["removed"] == 1 and VIP not in carl.roles and not await rows(db))
    for u, rl in ((200, VIP), (201, VIP)):
        (alice if u == 200 else bob).roles.append(rl)
    alice.fail = discord.Forbidden
    await temproles.schedule(db, 1, 200, VIP.id, now - 9, 100); await temproles.schedule(db, 1, 201, VIP.id, now - 8, 100)
    out = await temproles.expire_due(bot, now)
    check("first row fails, second still handled", out["failed"] == 1 and out["removed"] == 1 and VIP not in bob.roles and VIP in alice.roles, str(out)); alice.fail = None

    print("manual removal cancels the timer")
    alice.roles = [x for x in alice.roles if x != VIP]
    r = await mx.execute(bot, g, actor, "role_add", ["200"], {"role": str(LOW.id), "duration": "1d"}, None)
    check("timer exists", len(await rows(db, "user_id=200")) == 1)
    r = await mx.execute(bot, g, actor, "role_remove", ["200"], {"role": str(LOW.id)}, None)
    check("role_remove deletes the timer", r["ok"] and not await rows(db, "user_id=200") and LOW not in alice.roles)

    print("safety / scope")
    pr = await mx.build_plan(bot, g, actor, "role_add", ["202"], {"role": str(g.r_admin.id), "duration": "1h"}, None)
    check("the usual role safety checks still apply to a temporary role (role above the actor/managed/@everyone)", not pr.targets[0].ok and not await rows(db, "user_id=202"))
    carl.fail = discord.Forbidden; r = await mx.execute(bot, g, actor, "role_add", ["202"], {"role": str(LOW.id), "duration": "1h"}, None); carl.fail = None
    check("add refused by Discord: no role, no timer", not r["ok"] and LOW not in carl.roles and not await rows(db, "user_id=202"))
    src = open(os.path.join(os.path.dirname(__file__), "..", "utils", "temproles.py")).read()
    check("module only touches temp_roles and the audit log", "temp_actions" not in src and "cases" not in src.replace("created", ""))
    check("tasks cog runs the loop", "expire_temp_roles" in open(os.path.join(os.path.dirname(__file__), "..", "cogs", "tasks_cog.py")).read())
    print(f"\n{passed} passed, {failed} failed"); sys.exit(1 if failed else 0)
asyncio.run(main())

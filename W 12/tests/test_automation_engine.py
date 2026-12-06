"""Feature 6 / stage 6A: automation engine (utils/automation.py + tables automations / automation_runs).
NO real actions exist in 6A: Discord is not touched at all; executors in this test are fakes that only record calls.
Run:  python tests/test_automation_engine.py"""
import asyncio, json, os, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stubs import STUB_DISCORD  # noqa
from database import Database
from utils import automation as au, membertrack

passed = failed = 0
def check(name, cond, extra=""):
    global passed, failed
    if cond: passed += 1; print("  ok  ", name)
    else: failed += 1; print("  FAIL", name, extra)
def bad(defn, frag=None):
    try: au.validate(defn)
    except au.RuleError as e: return frag is None or frag.lower() in str(e).lower()
    except Exception: return False
    return False
def rule(**k):
    d = {"version": 1, "name": "Welcome", "trigger": {"type": "member_joined"}, "conditions": [], "actions": [{"type": "add_role", "role_id": 12}]}
    d.update(k); return d
GID, NOW = 1, 1_800_000_000

async def rows(db, t="automation_runs", w="1=1", p=()): return await db.fetchall(f"SELECT * FROM {t} WHERE {w}", p)

async def main():
    db = Database(os.path.join(tempfile.mkdtemp(), "t.db")); await db.connect()

    print("validation: good rules")
    c = au.validate(rule(name="  Hi  ", trigger={"type": "role_added", "role_id": "55"}, conditions=[{"type": "has_role", "role_id": "7"}, {"type": "account_older_than_days", "days": 3}, {"type": "invite_code_is", "code": "abc-12"}],
                         actions=[{"type": "add_role", "role_id": "12", "duration_seconds": 3600}, {"type": "send_dm", "text": " hello "}, {"type": "post_message", "channel_id": "9", "text": "welcome"}]))
    check("clean copy: ids are ints, text trimmed, version set", c["name"] == "Hi" and c["trigger"]["role_id"] == 55 and c["conditions"][0]["role_id"] == 7 and c["actions"][0]["role_id"] == 12 and c["actions"][1]["text"] == "hello" and c["version"] == 1)
    check("add_note may contain mention-like text (staff-only)", au.validate(rule(actions=[{"type": "add_note", "text": "joined via <@1>"}]))["actions"][0]["type"] == "add_note")

    print("validation: refusals")
    check("not an object / list / string", bad(None) and bad([]) and bad("x"))
    check("unknown top-level key refused (not ignored)", bad({**rule(), "run": "os.system('x')"}, "unknown"))
    check("wrong version refused", bad(rule(version=2), "version"))
    check("name missing / empty / too long", bad({k: v for k, v in rule().items() if k != "name"}) and bad(rule(name="  ")) and bad(rule(name="x" * 61), "too long"))
    check("unknown trigger refused", bad(rule(trigger={"type": "message_sent"})) and bad(rule(trigger="member_joined")))
    check("join/verified triggers take no role; role triggers may", bad(rule(trigger={"type": "member_joined", "role_id": 5})) and au.validate(rule(trigger={"type": "role_removed"}))["trigger"] == {"type": "role_removed"})
    check("unknown condition / key refused", bad(rule(conditions=[{"type": "is_admin"}])) and bad(rule(conditions=[{"type": "has_role", "role_id": 1, "x": 1}]), "unknown"))
    check("condition limits: count, days range, bad code", bad(rule(conditions=[{"type": "has_role", "role_id": 1}] * 6), "at most 5") and bad(rule(conditions=[{"type": "account_older_than_days", "days": 0}])) and bad(rule(conditions=[{"type": "joined_within_days", "days": 99999}])) and bad(rule(conditions=[{"type": "invite_code_is", "code": "a b!"}])))
    check("ids: bool, float, negative, text refused", bad(rule(actions=[{"type": "add_role", "role_id": True}])) and bad(rule(actions=[{"type": "add_role", "role_id": 1.5}])) and bad(rule(actions=[{"type": "add_role", "role_id": -3}])) and bad(rule(actions=[{"type": "add_role", "role_id": "abc"}])))
    check("action count 0 or 4 refused", bad(rule(actions=[]), "1 to 3") and bad(rule(actions=[{"type": "add_note", "text": "x"}] * 4), "1 to 3"))
    check("destructive actions are not in the vocabulary", all(bad(rule(actions=[{"type": t, "role_id": 1}])) for t in ("kick", "ban", "timeout", "delete_channel", "eval", "http_request")))
    check("duration only on add_role, within 1 min..365 d", bad(rule(actions=[{"type": "remove_role", "role_id": 1, "duration_seconds": 100}])) and bad(rule(actions=[{"type": "add_role", "role_id": 1, "duration_seconds": 5}])) and bad(rule(actions=[{"type": "add_role", "role_id": 1, "duration_seconds": 400 * 86400}])))
    for t in ("@everyone hi", "hey @here", "<@123> hi", "<@&5> go", "see <#9>", "@EVERYONE"):
        check(f"DM/post text with mention refused: {t!r}", bad(rule(actions=[{"type": "send_dm", "text": t}]), "mention") and bad(rule(actions=[{"type": "post_message", "channel_id": 1, "text": t}]), "mention"))
    check("text empty / too long / not text refused", bad(rule(actions=[{"type": "send_dm", "text": " "}])) and bad(rule(actions=[{"type": "send_dm", "text": "x" * 501}])) and bad(rule(actions=[{"type": "send_dm", "text": 5}])) and bad(rule(actions=[{"type": "add_note", "text": "x" * 301}])))
    check("post_message needs a channel", bad(rule(actions=[{"type": "post_message", "text": "hi"}])))

    print("storage: saved DISABLED, limits, re-validation")
    rid = await au.save_rule(db, GID, rule(), 100, now=NOW)
    r = (await au.list_rules(db, GID))[0]
    check("new rule is stored disabled with the clean JSON", r["id"] == rid and r["enabled"] == 0 and r["definition"]["actions"][0]["role_id"] == 12 and r["created_by"] == 100)
    try: await au.save_rule(db, GID, {"name": "x"}, 1); ok = False
    except au.RuleError: ok = True
    check("invalid rule is refused and nothing is saved", ok and len(await au.list_rules(db, GID)) == 1)
    await au.set_enabled(db, GID, rid, True)
    check("enable works", (await au.list_rules(db, GID))[0]["enabled"] == 1)
    await au.save_rule(db, GID, rule(name="Edited"), 100, rule_id=rid, now=NOW + 5)
    r = (await au.list_rules(db, GID))[0]
    check("editing turns the rule OFF again and says why", r["enabled"] == 0 and r["name"] == "Edited" and "enable it again" in r["disabled_reason"])
    await au.set_enabled(db, GID, rid, True)
    await db.execute("UPDATE automations SET definition_json=? WHERE id=?", ('{"version":1,"name":"x","trigger":{"type":"member_joined"},"actions":[{"type":"kick"}]}', rid))
    try: await au.set_enabled(db, GID, rid, True); ok = False
    except au.RuleError: ok = True
    check("a tampered stored rule can't be enabled", ok)
    res = await au.process_event(db, {"guild_id": GID, "user_id": 5, "kind": "member_joined"}, executors={}, now=NOW)
    check("a tampered stored rule that IS enabled is refused at run time (counted as a failure)", res and res[0]["status"] == "failed" and "invalid" in res[0]["detail"])
    check("other server can't touch it", not await au.delete_rule(db, 2, rid) and len(await au.list_rules(db, GID)) == 1)
    check("edit of a rule of another server refused", await _raises(au.save_rule(db, 2, rule(), 1, rule_id=rid)))
    for i in range(au.MAX_RULES - 1): await au.save_rule(db, GID, rule(name=f"r{i}"), 1)
    check(f"max {au.MAX_RULES} rules per server", await _raises(au.save_rule(db, GID, rule(name="one too many"), 1)) and len(await au.list_rules(db, GID)) == au.MAX_RULES)
    check("delete removes rule and its runs", await au.delete_rule(db, GID, rid) and not await rows(db, "automations", "id=?", (rid,)) and not await rows(db, "automation_runs", "automation_id=?", (rid,)))
    await db.execute("DELETE FROM automations"); await db.execute("DELETE FROM automation_runs")

    print("dry run (no executors): reports, writes NOTHING")
    r1 = await au.save_rule(db, GID, rule(name="Join"), 1); await au.set_enabled(db, GID, r1, True)
    r2 = await au.save_rule(db, GID, rule(name="Old only", conditions=[{"type": "account_older_than_days", "days": 30}]), 1); await au.set_enabled(db, GID, r2, True)
    r3 = await au.save_rule(db, GID, rule(name="Off"), 1)                                     # stays disabled
    r4 = await au.save_rule(db, GID, rule(name="Verified", trigger={"type": "member_verified"}), 1); await au.set_enabled(db, GID, r4, True)
    new_acct = ((NOW - 86400) * 1000 - 1420070400000) << 22; old_acct = ((NOW - 400 * 86400) * 1000 - 1420070400000) << 22
    ev = lambda uid, **k: {"guild_id": GID, "user_id": uid, "kind": "member_joined", **k}
    facts_new = {"account_created": NOW - 86400}
    out = await au.process_event(db, ev(5), facts=facts_new, now=NOW)
    st = {o["name"]: o["status"] for o in out}
    check("matching enabled rules would fire; unmet condition skipped; disabled/other-trigger rules absent", st == {"Join": "would_fire", "Old only": "skipped_conditions"}, st)
    check("dry run wrote no run rows and changed no counters", not await rows(db) and await db.fetchval("SELECT SUM(consecutive_failures) FROM automations") == 0)
    out = await au.process_event(db, ev(5), facts={"account_created": NOW - 90 * 86400}, now=NOW)
    check("old account: both fire", {o["name"]: o["status"] for o in out} == {"Join": "would_fire", "Old only": "would_fire"})
    out = await au.process_event(db, ev(5), facts={}, now=NOW)
    check("missing fact is reported as unknown, not guessed", [o for o in out if o["name"] == "Old only"][0]["unknown_conditions"] == ["account_older_than_days"])
    check("unknown event kind and other server: nothing", await au.process_event(db, {"guild_id": GID, "user_id": 5, "kind": "message_sent"}) == [] and await au.process_event(db, ev(5) | {"guild_id": 99}, now=NOW) == [])

    print("condition logic")
    cc = lambda conds, facts: au.check_conditions(conds, facts, NOW)
    check("has_role / lacks_role", cc([{"type": "has_role", "role_id": 1}], {"role_ids": {1}})[0] and not cc([{"type": "has_role", "role_id": 1}], {"role_ids": set()})[0] and cc([{"type": "lacks_role", "role_id": 1}], {"role_ids": set()})[0] and not cc([{"type": "lacks_role", "role_id": 1}], {"role_ids": {1}})[0])
    check("joined_within_days", cc([{"type": "joined_within_days", "days": 2}], {"joined_at": NOW - 86400})[0] and not cc([{"type": "joined_within_days", "days": 2}], {"joined_at": NOW - 3 * 86400})[0])
    check("invite_code_is", cc([{"type": "invite_code_is", "code": "a1"}], {"invite_code": "a1"})[0] and not cc([{"type": "invite_code_is", "code": "a1"}], {"invite_code": "zz"})[0])
    check("AND semantics: one false condition fails the rule even if another is unknown", cc([{"type": "has_role", "role_id": 1}, {"type": "invite_code_is", "code": "x"}], {"role_ids": set()}) == (False, ["invite_code_is"]))
    check("role trigger filters by role", au.trigger_matches(au.validate(rule(trigger={"type": "role_added", "role_id": 5})), {"kind": "role_added", "role_id": 5}) and not au.trigger_matches(au.validate(rule(trigger={"type": "role_added", "role_id": 5})), {"kind": "role_added", "role_id": 6}))

    print("live path with FAKE executors")
    calls = []
    async def ok_ex(rule_, act, event): calls.append((rule_["name"], act["type"], event["user_id"]))
    EX = {"add_role": ok_ex, "send_dm": ok_ex, "add_note": ok_ex, "post_message": ok_ex, "remove_role": ok_ex}
    await db.execute("DELETE FROM automations WHERE id NOT IN (?)", (r1,))
    out = await au.process_event(db, ev(6, key="e1"), facts=facts_new, executors=EX, now=NOW)
    run = await rows(db)
    check("rule runs its actions and is logged ok", out[0]["status"] == "ok" and calls == [("Join", "add_role", 6)] and len(run) == 1 and run[0]["status"] == "ok" and run[0]["user_id"] == 6)
    out = await au.process_event(db, ev(6, key="e1"), facts=facts_new, executors=EX, now=NOW + 1)
    check("same event again (gateway replay) = duplicate, no second action", out[0]["status"] == "duplicate" and len(calls) == 1)
    out = await au.process_event(db, ev(6, key="e2"), facts=facts_new, executors=EX, now=NOW + 2)
    check("a different event of the same member runs", out[0]["status"] == "ok" and len(calls) == 2)
    out = await au.process_event(db, ev(7, key="x1"), facts={"role_ids": None, "account_created": None}, executors=EX, now=NOW)
    check("rule without conditions still runs when facts are missing", out[0]["status"] == "ok")
    r5 = await au.save_rule(db, GID, rule(name="Needs role", conditions=[{"type": "has_role", "role_id": 3}]), 1); await au.set_enabled(db, GID, r5, True)
    n = len(calls); out = await au.process_event(db, ev(8, key="k"), facts={}, executors=EX, now=NOW)
    check("live run with an unknown condition is skipped, never guessed", [o for o in out if o["name"] == "Needs role"][0]["status"] == "skipped_conditions" and len(calls) == n + 1)
    await au.set_enabled(db, GID, r5, False)

    print("loop guard")
    au.reset_guard(); n = len(calls)
    au.mark_own(GID, 9, "member_joined", None, now=NOW)
    out = await au.process_event(db, ev(9, key="l1"), facts=facts_new, executors=EX, now=NOW)
    check("an event the automation caused is ignored as a trigger", out[0]["status"] == "skipped_loop" and len(calls) == n)
    out = await au.process_event(db, ev(9, key="l2", caused_by_automation=True), facts=facts_new, executors=EX, now=NOW)
    check("explicit flag is ignored too", out[0]["status"] == "skipped_loop" and len(calls) == n)
    check("guard is per member/kind/role and expires", not au.is_own(GID, 10, "member_joined") and not au.is_own(GID, 9, "role_added") and au.is_own(GID, 9, "member_joined", None, now=NOW + au.OWN_TTL - 1) and not au.is_own(GID, 9, "member_joined", None, now=NOW + au.OWN_TTL + 5))
    au.mark_own(GID, 11, "role_added", 5, now=time.time())
    check("role-specific guard: same role blocked, other role not", au.is_own(GID, 11, "role_added", 5) and not au.is_own(GID, 11, "role_added", 6))
    au.reset_guard()
    # chain depth 1: an executor that "causes" a role_added must mark it; a rule on role_added then does not fire
    rr = await au.save_rule(db, GID, rule(name="On role", trigger={"type": "role_added", "role_id": 12}), 1); await au.set_enabled(db, GID, rr, True)
    async def role_ex(rule_, act, event): au.mark_own(event["guild_id"], event["user_id"], "role_added", act["role_id"]); calls.append(("role", act["role_id"]))
    await au.process_event(db, ev(12, key="c1"), facts=facts_new, executors={"add_role": role_ex}, now=NOW + 50)
    out = await au.process_event(db, {"guild_id": GID, "user_id": 12, "kind": "role_added", "role_id": 12, "key": "c2"}, executors={"add_role": role_ex}, now=NOW + 51)
    check("automation A's role grant does NOT fire automation B (no chains)", out[0]["status"] == "skipped_loop" and ("role", 12) in calls and len([c for c in calls if c[0] == "role"]) == 1)
    au.reset_guard(); await au.set_enabled(db, GID, rr, False)

    print("rate limits")
    await db.execute("DELETE FROM automation_runs")
    for i in range(au.RULE_PER_HOUR):
        await au.process_event(db, ev(1000 + i, key=f"r{i}"), facts=facts_new, executors=EX, now=NOW + 100)
    n = len(calls); out = await au.process_event(db, ev(2000, key="over"), facts=facts_new, executors=EX, now=NOW + 101)
    check(f"{au.RULE_PER_HOUR} runs/hour per rule, then skipped and logged", out[0]["status"] == "rate_limited" and len(calls) == n and (await rows(db, w="status='rate_limited'")))
    out = await au.process_event(db, ev(2001, key="later"), facts=facts_new, executors=EX, now=NOW + 100 + 3601)
    check("limit lifts after the hour", out[0]["status"] == "ok")
    await db.execute("DELETE FROM automation_runs")
    for i in range(au.GUILD_PER_MINUTE):
        await db.execute("INSERT INTO automation_runs (guild_id,automation_id,user_id,trigger,status,created_at) VALUES (?,?,?,?,?,?)", (GID, 9999, i, "member_joined", "ok", NOW + 200))
    out = await au.process_event(db, ev(3000, key="g"), facts=facts_new, executors=EX, now=NOW + 210)
    check(f"{au.GUILD_PER_MINUTE} runs/minute per server across rules", out[0]["status"] == "rate_limited")

    print("failures and auto-disable")
    await db.execute("DELETE FROM automation_runs"); await db.execute("UPDATE automations SET consecutive_failures=0, enabled=1 WHERE id=?", (r1,))
    async def boom(rule_, act, event): raise RuntimeError("Missing Permissions")
    for i in range(au.AUTO_DISABLE_AFTER - 1):
        out = await au.process_event(db, ev(4000 + i, key=f"f{i}"), facts=facts_new, executors={"add_role": boom}, now=NOW + 300 + i)
    row = await db.fetchone("SELECT * FROM automations WHERE id=?", (r1,))
    check("failure is returned, logged, counted; the handler did not raise", out[0]["status"] == "failed" and "Missing Permissions" in out[0]["detail"] and row["consecutive_failures"] == au.AUTO_DISABLE_AFTER - 1 and row["enabled"] == 1)
    await au.process_event(db, ev(4100, key="f-last"), facts=facts_new, executors={"add_role": boom}, now=NOW + 310)
    row = await db.fetchone("SELECT * FROM automations WHERE id=?", (r1,))
    check(f"auto-disabled after {au.AUTO_DISABLE_AFTER} failures in a row, with the reason", row["enabled"] == 0 and "automatically" in row["disabled_reason"] and "Missing Permissions" in row["disabled_reason"])
    await au.set_enabled(db, GID, r1, True); await au.process_event(db, ev(4200, key="ok1"), facts=facts_new, executors=EX, now=NOW + 400)
    check("a success resets the failure counter; re-enabling clears the reason", (await db.fetchone("SELECT consecutive_failures c, disabled_reason d FROM automations WHERE id=?", (r1,))) == {"c": 0, "d": None})
    out = await au.process_event(db, ev(4300, key="nx"), facts=facts_new, executors={}, now=NOW + 410)
    check("action with no executor fails cleanly (6A has none)", out[0]["status"] == "failed" and "not available" in out[0]["detail"])
    class Broken:
        async def fetchall(self, *a, **k): raise RuntimeError("db down")
    check("engine never raises into the event handler", await au.process_event(Broken(), ev(1), now=NOW) == [])

    print("preview from stored events (read only)")
    au.reset_guard()
    await db.execute("DELETE FROM automations"); await db.execute("DELETE FROM automation_runs"); await db.execute("DELETE FROM member_events")
    U_NEW, U_OLD1, U_OLD2 = new_acct | 1, old_acct | 2, old_acct | 3
    await membertrack.record_event(db, GID, U_NEW, "join", at=NOW - 3600)
    await membertrack.record_event(db, GID, U_OLD1, "join", at=NOW - 7200)
    await membertrack.record_event(db, GID, U_OLD2, "join", at=NOW - 10 * 86400)           # outside the 7 day window
    await membertrack.record_event(db, GID, 77, "join", data={"bot": True}, at=NOW - 60)     # bots never match
    await membertrack.record_event(db, GID, U_OLD1, "role_add", data={"role_id": 55}, at=NOW - 100)
    await membertrack.record_event(db, GID, U_OLD2, "role_add", data={"role_id": 56}, at=NOW - 100)
    await membertrack.record_event(db, GID, U_OLD1, "verified", at=NOW - 50)
    before = (await db.fetchval("SELECT COUNT(*) FROM member_events"), await db.fetchval("SELECT COUNT(*) FROM automations"), await db.fetchval("SELECT COUNT(*) FROM automation_runs"))
    p = await au.preview(db, GID, rule(), now=NOW)
    check("preview: joins in the last 7 days, bots skipped", p["would_fire"] == 2 and {e["user_id"] for e in p["events"]} == {U_NEW, U_OLD1} and p["side_effects"] is False and p["actions"] == ["add_role"], p)
    p = await au.preview(db, GID, rule(conditions=[{"type": "account_older_than_days", "days": 30}]), now=NOW)
    check("preview: account age condition uses the snowflake", p["would_fire"] == 1 and p["events"][0]["user_id"] == U_OLD1 and p["skipped_by_conditions"] == 1, p)
    p = await au.preview(db, GID, rule(conditions=[{"type": "has_role", "role_id": 3}]), now=NOW)
    check("preview: live-role condition with no role source is 'unknown', not guessed", p["would_fire"] == 2 and p["with_unknown_conditions"] == 2)
    p = await au.preview(db, GID, rule(conditions=[{"type": "has_role", "role_id": 3}]), roles_of=lambda u: {3} if u == U_NEW else set(), now=NOW)
    check("preview: with a role source the condition is judged", p["would_fire"] == 1 and p["events"][0]["user_id"] == U_NEW and p["with_unknown_conditions"] == 0)
    p = await au.preview(db, GID, rule(trigger={"type": "role_added", "role_id": 55}), now=NOW)
    check("preview: role trigger filters by role id", p["would_fire"] == 1 and p["events"][0]["user_id"] == U_OLD1)
    p = await au.preview(db, GID, rule(trigger={"type": "member_verified"}), now=NOW)
    check("preview: verified trigger", p["would_fire"] == 1)
    p = await au.preview(db, GID, rule(), days=30, now=NOW)
    check("preview: wider window finds the older join", p["would_fire"] == 3)
    p = await au.preview(db, GID, rule(conditions=[{"type": "invite_code_is", "code": "zz"}]), now=NOW)
    check("preview: invite condition without recorded invite is unknown", p["with_unknown_conditions"] == 2)
    await db.execute("INSERT INTO member_invites (guild_id,user_id,joined_at,code,confidence) VALUES (?,?,?,?,?)", (GID, U_NEW, NOW - 3600, "zz", "exact"))
    p = await au.preview(db, GID, rule(conditions=[{"type": "invite_code_is", "code": "zz"}]), now=NOW)
    known = [e for e in p["events"] if e["user_id"] == U_NEW][0]
    check("preview: recorded invite is judged; the member with no recorded invite stays 'unknown'", p["would_fire"] == 2 and known["unknown_conditions"] == [] and p["with_unknown_conditions"] == 1, p)
    p = await au.preview(db, GID, rule(conditions=[{"type": "invite_code_is", "code": "other"}]), now=NOW)
    check("preview: a different recorded invite code is a real mismatch (skipped)", p["skipped_by_conditions"] == 1 and p["would_fire"] == 1)
    check("preview refuses an invalid rule", await _raises(au.preview(db, GID, {"name": "x"})))
    after = (await db.fetchval("SELECT COUNT(*) FROM member_events"), await db.fetchval("SELECT COUNT(*) FROM automations"), await db.fetchval("SELECT COUNT(*) FROM automation_runs"))
    check("preview wrote nothing (events, rules, runs unchanged except my invite fixture)", before == after)

    print("pruning")
    await db.execute("INSERT INTO automation_runs (guild_id,automation_id,trigger,status,created_at) VALUES (1,1,'member_joined','ok',?)", (NOW - 40 * 86400,))
    await db.execute("INSERT INTO automation_runs (guild_id,automation_id,trigger,status,created_at) VALUES (1,1,'member_joined','ok',?)", (NOW - 86400,))
    await au.prune_runs(db, NOW)
    check("runs older than 30 days are pruned", await db.fetchval("SELECT COUNT(*) FROM automation_runs") == 1)
    src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "utils", "automation.py")).read()
    check("engine module imports no discord / aiohttp (6A cannot touch Discord)", "import discord" not in src and "from discord" not in src and "aiohttp" not in src)

    await db.close()
    print(f"\n{passed} passed, {failed} failed"); sys.exit(1 if failed else 0)

async def _raises(coro):
    try: await coro
    except au.RuleError: return True
    except Exception: return False
    return False
asyncio.run(main())

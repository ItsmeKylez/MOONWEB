"""Moderation V2 / Phase 3b: Cases v2, Warnings v2, escalation settings (data layer + /mod/* endpoints).
Discord/aiohttp are FAKED (stubs.py), SQLite is real.  Run:  python tests/test_modcases.py"""
import asyncio, json, os, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from modfakes import *  # noqa
import discord
from database import Database
from utils import modperms, modcases, modauditlog, escalation
from web import server as srv
from web.modapi import ModApi

passed = failed = 0
def check(name, cond, extra=""):
    global passed, failed
    if cond: passed += 1; print("  ok  ", name)
    else: failed += 1; print("  FAIL", name, extra)

class FakeResp:                                   # the aiohttp stub's Response is an exception class; give it a real shape
    def __init__(self, body=None, text=None, content_type=None, status=200, **k):
        self.body, self.text, self.content_type, self.status, self.headers = body, text, content_type, status, {}
if srv.web.Response.__name__ == "Response": srv.web.Response = FakeResp

class Dash(srv.Dashboard):
    def __init__(self, bot): self.bot = bot
    async def _body(self, request): return request.body
    async def _member(self, guild, uid): return guild.get_member(uid)
class Req(dict):
    def __init__(self, guild, tier, uid=100, body=None, query=None, match=None):
        super().__init__(guild=guild, tier=tier, session={"user_id": uid, "name": f"u{uid}"})
        self.body, self.query, self.match_info = body or {}, query or {}, match or {}
async def status(coro):
    try: r = await coro
    except srv.ApiError as e: return e.status, {"error": e.message}
    return getattr(r, "status", 200), getattr(r, "data", r)
async def all_status(fn, cases, code):
    for c in cases:
        if (await status(fn(c)))[0] != code: return False
    return True
async def cnt(db, t, w="1=1"): return await db.fetchval(f"SELECT COUNT(*) FROM {t} WHERE guild_id=1 AND {w}", (), 0)

async def mkcase(db, n, user, mod, action="warn", reason="spam links", **kw):
    await db.execute("INSERT INTO cases (guild_id, number, action, user_id, moderator_id, reason, created_at, target_name, moderator_name) "
                     "VALUES (1,?,?,?,?,?,?,?,?)", (n, action, user, mod, reason, int(time.time()) - 100 * (10 - n), f"user{user}", f"mod{mod}"))

async def main():
    db = Database(os.path.join(tempfile.mkdtemp(), "t.db")); await db.connect()
    g = Guild(); bot = Bot(db, g); api = ModApi(Dash(bot), srv.ApiError)
    g.add(100, "boss", [g.r_admin]); g.add(101, "modguy", [g.r_mod]); g.add(200, "alice", [g.r_vip]); g.add(201, "bob", [g.r_vip])
    for n, u, m, a in ((1, 200, 101, "warn"), (2, 200, 101, "timeout"), (3, 201, 101, "ban"), (4, 200, 100, "kick")):
        await mkcase(db, n, u, m, a)
    R = lambda tier, **k: Req(g, tier, **k)

    print("permissions")
    check("new caps exist with the intended defaults", modperms.CAPS["cases.export"][0] == "senior" and modperms.CAPS["cases.void"][0] == "admin"
          and modperms.CAPS["warnings.remove"][0] == "moderator" and modperms.CAPS["escalation.manage"][0] == "admin")
    check("escalation.manage can't be lowered by an override", not modperms.allowed("senior", "escalation.manage", {"escalation.manage": "readonly"}))
    for fn, kw in ((api.case_get, dict(match={"number": "1"})), (api.warnings, {}), (api.escalation_get, {})):
        check(f"{fn.__name__}: no tier -> 403", (await status(fn(R(None, **kw))))[0] == 403)
    check("readonly can view a case", (await status(api.case_get(R("readonly", match={"number": "1"}))))[0] == 200)
    check("trial can't edit", (await status(api.case_edit(R("trial", match={"number": "1"}, body={"reason": "new reason"}))))[0] == 403)
    check("moderator can't edit (senior cap)", (await status(api.case_edit(R("moderator", match={"number": "1"}, body={"reason": "new reason"}))))[0] == 403)
    check("senior can't void (admin cap)", (await status(api.case_void(R("senior", match={"number": "1"}, body={"reason": "mistake here"}))))[0] == 403)
    check("moderator can't export (senior cap)", (await status(api.cases_export(R("moderator"))))[0] == 403)
    check("senior can't change escalation", (await status(api.escalation_put(R("senior", body={"op": "enable", "enabled": False}))))[0] == 403)
    check("trial can't remove warnings", (await status(api.warning_remove(R("trial", match={"wid": "1"}, body={"reason": "mistake"}))))[0] == 403)

    print("case detail")
    st, d = await status(api.case_get(R("senior", match={"number": "1"})))
    check("detail: case + string ids", st == 200 and d["case"]["number"] == 1 and d["case"]["user_id"] == "200" and d["case"]["moderator_id"] == "101")
    check("detail: related = same member's other cases only", sorted(r["number"] for r in d["related"]) == [2, 4] and all(r["user_id"] == "200" for r in d["related"]))
    check("detail: caps flags for the UI", d["can"]["cases.edit"] and not d["can"]["cases.void"])
    check("detail: names resolved", d["users"]["200"]["name"] == "alice")
    check("detail: unknown case 404, bad number 400", (await status(api.case_get(R("senior", match={"number": "999"}))))[0] == 404 and (await status(api.case_get(R("senior", match={"number": "x"}))))[0] == 400)
    st, d = await status(api.case_get(R("readonly", match={"number": "1"})))
    check("readonly: evidence is hidden (null), not empty", d["evidence"] is None)

    print("edit / void / restore")
    pre = await cnt(db, "mod_audit")
    st, r = await status(api.case_edit(R("senior", uid=100, body={"reason": "ab"}, match={"number": "1"})))
    check("too short reason refused", st == 409 and "at least" in r["error"] and await cnt(db, "mod_audit") == pre)
    st, r = await status(api.case_edit(R("senior", uid=101, body={"reason": "posted scam links twice"}, match={"number": "2"})))
    row = await db.fetchone("SELECT reason, edited_at FROM cases WHERE number=2")
    check("senior edits a case he didn't create (tier is the authority)", st == 200 and row["reason"] == "posted scam links twice" and row["edited_at"])
    a = await db.fetchone("SELECT * FROM mod_audit WHERE action='case_edit'")
    check("edit audited in mod_audit with old + new", a and "spam links" in a["previous_state"] and "scam links" in a["new_state"] and a["case_number"] == 2)
    check("edit also kept in case_audit (old trail)", await cnt(db, "case_audit", "case_number=2 AND action='edit'") == 1)
    st, r = await status(api.case_edit(R("senior", body={"reason": "posted scam links twice"}, match={"number": "2"})))
    check("same reason refused", st == 409)
    st, r = await status(api.case_void(R("admin", body={"reason": "issued by mistake"}, match={"number": "3"})))
    check("admin voids (sanction itself untouched)", st == 200 and (await db.fetchone("SELECT voided_at, action FROM cases WHERE number=3"))["voided_at"])
    check("void audited", await cnt(db, "mod_audit", "action='case_void' AND case_number=3") == 1)
    st, r = await status(api.case_edit(R("senior", body={"reason": "something else"}, match={"number": "3"})))
    check("voided case can't be edited", st == 409 and "voided" in r["error"])
    st, r = await status(api.case_void(R("admin", body={"reason": "again again"}, match={"number": "3"})))
    check("double void refused", st == 409)
    st, r = await status(api.case_restore(R("admin", match={"number": "3"})))
    check("restore works + audited", st == 200 and not (await db.fetchone("SELECT voided_at FROM cases WHERE number=3"))["voided_at"] and await cnt(db, "mod_audit", "action='case_restore'") == 1)
    check("edit unknown case -> 404", (await status(api.case_edit(R("senior", body={"reason": "whatever it is"}, match={"number": "77"}))))[0] == 404)

    print("case notes")
    st, r = await status(api.case_note_add(R("senior", uid=101, body={"content": "  checked the screenshots  "}, match={"number": "1"})))
    check("note added", st == 200 and await cnt(db, "case_notes", "case_number=1") == 1)
    n = await db.fetchone("SELECT * FROM case_notes")
    check("note trimmed, author stored", n["content"] == "checked the screenshots" and n["author_id"] == 101 and n["author_name"] == "u101")
    check("note audited", await cnt(db, "mod_audit", "action='note_change'") == 1)
    check("empty note refused", (await status(api.case_note_add(R("senior", body={"content": "   "}, match={"number": "1"}))))[0] == 400)
    check("too long note refused", (await status(api.case_note_add(R("senior", body={"content": "x" * 1001}, match={"number": "1"}))))[0] == 400)
    check("non-string note refused", (await status(api.case_note_add(R("senior", body={"content": 5}, match={"number": "1"}))))[0] == 400)
    check("note on unknown case 404", (await status(api.case_note_add(R("senior", body={"content": "hi"}, match={"number": "55"}))))[0] == 404)
    check("moderator can't add notes (cases.edit)", (await status(api.case_note_add(R("moderator", body={"content": "hi"}, match={"number": "1"}))))[0] == 403)
    st, d = await status(api.case_get(R("senior", match={"number": "1"})))
    check("note shows in detail, with note_count", len(d["notes"]) == 1 and d["case"]["note_count"] == 1 and d["notes"][0]["author_id"] == "101")
    ok = True
    for i in range(modcases.MAX_NOTES_PER_CASE):
        ok, _, _ = await modcases.add_case_note(db, 1, 4, 100, "boss", f"n{i}")
    ok2, msg, _ = await modcases.add_case_note(db, 1, 4, 100, "boss", "one more")
    check("per-case note cap", ok and not ok2 and "notes" in msg)

    print("evidence")
    ed = os.path.join(os.path.dirname(os.path.abspath(db.path)), "evidence"); os.makedirs(ed, exist_ok=True)
    open(os.path.join(ed, "a.png"), "wb").write(b"PNGDATA")
    await db.execute("INSERT INTO case_evidence (guild_id, case_number, filename, stored_path, content_type, size, note, added_by, added_at) VALUES (1,1,'shot.png','a.png','image/png',7,'n',101,?)", (int(time.time()),))
    await db.execute("INSERT INTO case_evidence (guild_id, case_number, filename, stored_path, content_type, size, note, added_by, added_at) VALUES (1,1,'evil','../../etc/passwd','text/plain',7,'',101,?)", (int(time.time()),))
    st, d = await status(api.case_get(R("trial", match={"number": "1"})))
    check("trial sees evidence metadata, never the server path", st == 200 and len(d["evidence"]) == 2 and all("stored_path" not in e for e in d["evidence"]))
    eid = d["evidence"][0]["id"]
    resp = await api.case_evidence_file(R("trial", match={"number": "1", "eid": str(eid)}))
    check("download: bytes, attachment, neutral type (never rendered)", resp.body == b"PNGDATA" and resp.content_type == "application/octet-stream"
          and resp.headers["Content-Disposition"].startswith("attachment;") and 'filename="shot.png"' in resp.headers["Content-Disposition"])
    check("readonly can't download evidence", (await status(api.case_evidence_file(R("readonly", match={"number": "1", "eid": str(eid)}))))[0] == 403)
    check("path traversal in stored_path -> 404", (await status(api.case_evidence_file(R("trial", match={"number": "1", "eid": str(d["evidence"][1]["id"])}))))[0] == 404)
    check("evidence of another case -> 404", (await status(api.case_evidence_file(R("trial", match={"number": "2", "eid": str(eid)}))))[0] == 404)
    check("non-numeric evidence id -> 400", (await status(api.case_evidence_file(R("trial", match={"number": "1", "eid": "a"}))))[0] == 400)

    print("export")
    await mkcase(db, 5, 202, 101, "warn", reason='=HYPERLINK("http://evil","x")')
    rows, _ = await __import__("utils").casemgmt.search(bot, 1, state="all")
    body, ctype, ext = modcases.export_cases(rows, "csv")
    check("csv: header + formula injection neutralised", body.splitlines()[0].startswith("number,created_at") and "'=HYPERLINK" in body and ",=HYPERLINK" not in body.replace('"', ''))
    body, ctype, ext = modcases.export_cases(rows, "json")
    j = json.loads(body)
    check("json: only whitelisted columns", ctype == "application/json" and set(j[0]) == set(modcases.EXPORT_COLS))
    pre = await cnt(db, "mod_audit", "action='case_export'")
    st, r = await status(api.cases_export(R("senior", query={"format": "json", "state": "all"})))
    check("export: attachment filename + type", r.content_type == "application/json" and "cases-1.json" in r.headers["Content-Disposition"])
    check("export endpoint ok + audited", st == 200 and await cnt(db, "mod_audit", "action='case_export'") == pre + 1)
    check("bad format / state / action / user rejected", await all_status(api.cases_export, [R("senior", query=q) for q in ({"format": "xml"}, {"state": "x"}, {"action": "zzz"}, {"user": "abc"})], 400))

    print("list delegates to the original filters")
    st, d = await status(api.cases(R("readonly", query={"user": "200"})))
    check("list works for readonly staff and filters by member", st == 200 and d["total"] == 3 and all(i["user_id"] == "200" for i in d["items"]))

    print("warnings v2")
    now = int(time.time())
    for i, (u, exp) in enumerate(((200, None), (200, now - 5), (201, None)), 1):
        await db.execute("INSERT INTO warns (guild_id, user_id, moderator_id, reason, created_at, expired_at) VALUES (1,?,101,?,?,?)", (u, f"w{i}", now - 1000, exp))
    st, d = await status(api.warnings(R("readonly")))
    check("default = active only, with active_total", st == 200 and d["total"] == 2 and d["active_total"] == 2 and all(i["expired_at"] is None for i in d["items"]))
    st, d = await status(api.warnings(R("readonly", query={"state": "expired"})))
    check("expired filter", d["total"] == 1 and d["items"][0]["reason"] == "w2")
    st, d = await status(api.warnings(R("readonly", query={"state": "all", "user": "200"})))
    check("all + member filter, string ids", d["total"] == 2 and all(i["user_id"] == "200" for i in d["items"]))
    await db.set("warn_expiry_config", 1, days=30)
    st, d = await status(api.warnings(R("readonly")))
    check("expiry date computed for active warnings", all(i["expires_at"] == i["created_at"] + 30 * 86400 for i in d["items"]))
    check("bad state / user -> 400", (await status(api.warnings(R("readonly", query={"state": "z"}))))[0] == 400 and (await status(api.warnings(R("readonly", query={"user": "q"}))))[0] == 400)
    wid = (await db.fetchone("SELECT id FROM warns WHERE reason='w1'"))["id"]
    st, r = await status(api.warning_remove(R("moderator", uid=101, match={"wid": str(wid)}, body={"reason": ""})))
    check("removal needs a reason", st == 400 and await cnt(db, "warns", "reason='w1'") == 1)
    st, r = await status(api.warning_remove(R("moderator", uid=101, match={"wid": str(wid)}, body={"reason": "wrong member"})))
    a = await db.fetchone("SELECT * FROM mod_audit WHERE action='warn_remove' ORDER BY id DESC")
    check("removal works, audit keeps the old row + reason", st == 200 and await cnt(db, "warns", "reason='w1'") == 0 and "w1" in a["previous_state"] and a["reason"] == "wrong member")
    check("removing again -> 404", (await status(api.warning_remove(R("moderator", match={"wid": str(wid)}, body={"reason": "again again"}))))[0] == 404)
    check("bad id -> 400", (await status(api.warning_remove(R("moderator", match={"wid": "x"}, body={"reason": "xx yy"}))))[0] == 400)

    print("escalation re-arm on removal")
    await db.execute("INSERT INTO warns (guild_id, user_id, moderator_id, reason, created_at) VALUES (1,300,101,'a',?),(1,300,101,'b',?),(1,300,101,'c',?)", (now, now, now))
    await db.execute("INSERT INTO escalation_history (guild_id, user_id, threshold, action, warn_count, active, created_at) VALUES (1,300,3,'timeout',3,1,?)", (now,))
    w3 = (await db.fetchone("SELECT id FROM warns WHERE user_id=300 AND reason='c'"))["id"]
    await modcases.remove_warning(bot, 1, w3, 101, "x", "mistaken warning")
    check("threshold re-armed after the member drops below it", await cnt(db, "escalation_history", "user_id=300 AND active=1") == 0)

    print("escalation + expiry settings")
    st, d = await status(api.escalation_get(R("readonly")))
    check("get: empty, off, limits, can_edit false for readonly", st == 200 and d["enabled"] is False and d["rules"] == [] and d["limits"]["max_rules"] == 15 and d["can_edit"] is False)
    P = lambda **b: api.escalation_put(R("admin", body=b))
    st, r = await status(P(op="enable", enabled=True))
    check("can't enable with no thresholds", st == 400 and "threshold" in r["error"].lower())
    st, r = await status(P(op="add_rule", threshold=3, action="timeout", duration="1h"))
    check("add rule (duration text)", st == 200 and r["rules"][0]["duration"] == 3600 and r["rules"][0]["threshold"] == 3)
    st, r = await status(P(op="add_rule", threshold=5, action="ban"))
    check("add permanent ban rule", st == 200 and len(r["rules"]) == 2 and r["rules"][1]["duration"] is None)
    for bad in (dict(threshold=0, action="ban"), dict(threshold=51, action="ban"), dict(threshold=4, action="nuke"), dict(threshold=4, action="timeout"),
                dict(threshold=4, action="kick", duration="1h"), dict(threshold=4, action="timeout", duration="99d"), dict(threshold="4", action="ban"),
                dict(threshold=True, action="ban"), dict(threshold=4, action="timeout", duration="soon"), dict(threshold=4, action=None)):
        check(f"invalid rule refused {bad}", (await status(P(op="add_rule", **bad)))[0] == 400)
    st, r = await status(P(op="add_rule", threshold=3, action="kick"))
    check("same threshold = replace (still 2 rules)", st == 200 and len(r["rules"]) == 2 and r["rules"][0]["action"] == "kick" and "updated" in r["message"])
    st, r = await status(P(op="enable", enabled=True))
    check("enable ok", st == 200 and r["enabled"] is True)
    check("enable needs a real boolean", (await status(P(op="enable", enabled="yes")))[0] == 400)
    for t in range(10, 10 + 13): await modcases.upsert_rule(bot, 1, 100, t, "ban", None)
    st, r = await status(P(op="add_rule", threshold=40, action="ban"))
    check("max 15 rules", st == 400 and "15" in r["error"])
    for t in list(range(10, 23)): await modcases.delete_rule(bot, 1, t)
    st, r = await status(P(op="remove_rule", threshold=3))
    check("remove rule", st == 200 and len(r["rules"]) == 1)
    st, r = await status(P(op="remove_rule", threshold=5))
    check("removing the last rule turns escalation off", st == 200 and r["enabled"] is False and "turned off" in r["message"])
    check("remove unknown rule -> 400", (await status(P(op="remove_rule", threshold=9)))[0] == 400)
    st, r = await status(P(op="expiry", days=14, notify=False))
    check("expiry set", st == 200 and r["expiry"]["days"] == 14 and r["expiry"]["notify"] is False)
    check("expiry validation", await all_status(lambda c: P(**c), [dict(op="expiry", days=d) for d in (-1, 4000, "7", 1.5, True)], 400))
    check("expiry 0 = never", (await status(P(op="expiry", days=0)))[1]["expiry"]["days"] == 0)
    check("unknown op -> 400", (await status(P(op="drop")))[0] == 400)
    check("each successful change audited with old + new", await cnt(db, "mod_audit", "action='escalation_change'") >= 8)
    a = await db.fetchone("SELECT * FROM mod_audit WHERE action='escalation_change' ORDER BY id LIMIT 1")
    check("audit keeps previous and new state", a["previous_state"] and a["new_state"] and a["previous_state"] != a["new_state"])
    st, d = await status(api.escalation_get(R("admin")))
    check("admin can_edit true", d["can_edit"] is True)

    print("audit table stays append-only")
    try:
        await db.execute("DELETE FROM mod_audit"); check("delete blocked", False)
    except Exception: check("delete blocked", True)
    print(f"\n{passed} ok, {failed} failed  [{'stubs' if STUB_DISCORD else 'real discord'}]")
    sys.exit(1 if failed else 0)

asyncio.run(main())

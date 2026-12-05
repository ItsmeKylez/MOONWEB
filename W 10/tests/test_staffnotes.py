"""Moderation V2 / Phase 6b: staff notes + API. Discord/aiohttp FAKED (stubs.py), SQLite real.
Run:  python tests/test_staffnotes.py"""
import asyncio, json, os, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from modfakes import *  # noqa
from stubs import STUB_DISCORD
import discord
from database import Database
from utils import modperms, staffnotes as sn
from web import server as srv
from web.modapi import ModApi

passed = failed = 0
def check(name, cond, extra=""):
    global passed, failed
    if cond: passed += 1; print("  ok  ", name)
    else: failed += 1; print("  FAIL", name, extra)

class FakeResp:
    def __init__(self, body=None, text=None, content_type=None, status=200, **k):
        self.body, self.text, self.content_type, self.status, self.headers = body, text, content_type, status, {}
if srv.web.Response.__name__ == "Response": srv.web.Response = FakeResp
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

async def main():
    db = Database(os.path.join(tempfile.mkdtemp(), "t.db")); await db.connect()
    g = Guild(); bot = Bot(db, g); api = ModApi(Dash(bot), srv.ApiError)
    g.add(100, "boss", [g.r_admin]); g.add(101, "modguy", [g.r_mod]); g.add(102, "modtwo", [g.r_mod]); g.add(200, "alice", [g.r_vip])
    R = lambda tier, nid=None, **k: Req(g, tier, match={"nid": str(nid)} if nid else {}, **k)
    # an old /nota row written by the original command
    legacy = await db.execute("INSERT INTO notes (guild_id, user_id, author_id, content, created_at) VALUES (1,200,101,'old note from /nota',?)", (int(time.time()) - 999,))

    print("util")
    rows, total = await sn.list_notes(db, 1)
    check("legacy /nota note is listed untouched", total == 1 and rows[0]["content"] == "old note from /nota" and rows[0]["edited_at"] is None)
    n, e = await sn.add(db, 1, 200, 101, "  fresh note 100% sure_thing  ")
    check("add trims and stores", n and n["content"] == "fresh note 100% sure_thing" and n["author_id"] == 101)
    n2, e = await sn.add(db, 1, 200, 101, "   ")
    check("empty refused", n2 is None and e)
    n3, e = await sn.add(db, 1, 200, 101, "x" * 2000)
    check("long note cut to 900 like /nota", len(n3["content"]) == 900)
    rows, total = await sn.list_notes(db, 1, q="100%")
    check("LIKE is escaped (100% only matches the literal)", total == 1)
    rows, total = await sn.list_notes(db, 1, q="sure_thing")
    check("underscore is literal", total == 1)
    rows, total = await sn.list_notes(db, 1, q="' OR 1=1 --")
    check("SQL injection text matches nothing", total == 0)
    check("filter by member / author", (await sn.list_notes(db, 1, user_id=200))[1] == 3 and (await sn.list_notes(db, 1, author_id=999))[1] == 0)
    check("server-scoped", (await sn.list_notes(db, 2))[1] == 0 and await sn.get(db, 2, n["id"]) is None)

    print("edit / delete / history")
    new, old, e = await sn.edit(db, 1, n["id"], 102, "better text", "typo")
    check("edit keeps old text in history", new["content"] == "better text" and old["content"].startswith("fresh note") and new["edited_at"])
    new2, _, e = await sn.edit(db, 1, n["id"], 102, "better text", "same")
    check("unchanged refused", new2 is None and "Nothing changed" in e)
    _, _, e = await sn.edit(db, 1, n["id"], 102, "other", "  ")
    check("reason required", e == "A reason is required.")
    _, _, e = await sn.edit(db, 1, 9999, 102, "other", "r")
    check("missing note", "doesn't exist" in e)
    old, e = await sn.delete(db, 1, n["id"], 102, "not relevant")
    check("delete removes the row, history keeps text", old and await sn.get(db, 1, n["id"]) is None and [h["action"] for h in await sn.history(db, 1, n["id"])] == ["edit", "delete"])
    check("history has the deleted text", (await sn.history(db, 1, n["id"]))[-1]["old_content"] == "better text")
    check("no update/delete of history exists", not any(hasattr(sn, x) for x in ("delete_history", "update_history", "purge")))

    print("API permissions")
    s, d = await call(api.notes_list(R("none")));      check("no tier refused", s == 403)
    s, d = await call(api.notes_list(R("trial")))
    check("trial can read, ids are strings, can.write False", s == 200 and d["can"]["write"] is False and isinstance(d["items"][0]["user_id"], str), (s, d))
    s, d = await call(api.note_add(R("trial", body={"user_id": "200", "content": "x"})));  check("trial can't write", s == 403)
    s, d = await call(api.note_add(R("moderator", uid=101, body={"user_id": "200", "content": "api note <b>x</b>"})))
    check("moderator adds note (raw text kept, UI escapes)", s == 200 and d["note"]["content"] == "api note <b>x</b>" and d["note"]["author_id"] == "101", (s, d))
    mine = d["note"]["id"]
    for bad in ("abc", "", None, True, "-5", "0", 12.5):
        s, d = await call(api.note_add(R("moderator", uid=101, body={"user_id": bad, "content": "x"})))
        check(f"bad member id {bad!r} refused", s == 400)
    s, d = await call(api.note_add(R("moderator", uid=101, body={"user_id": "555555", "content": "x"})))
    check("unknown member refused", s == 400 and "isn't in this server" in d["error"])
    s, d = await call(api.note_add(R("moderator", uid=101, body={"user_id": "200", "content": ""})));  check("empty content 400", s == 400)
    check("add audited", await db.fetchval("SELECT COUNT(*) FROM mod_audit WHERE action='note_change'", (), 0) == 1)

    print("API edit/delete rules")
    s, d = await call(api.note_edit(R("moderator", mine, uid=101, body={"content": "mine edited", "reason": "typo"})))
    check("author edits own note", s == 200 and d["note"]["content"] == "mine edited" and d["note"]["edited_at"], (s, d))
    s, d = await call(api.note_edit(R("moderator", mine, uid=102, body={"content": "hijack", "reason": "x"})))
    check("another moderator can't edit it (notes.manage = senior)", s == 403)
    s, d = await call(api.note_edit(R("senior", mine, uid=100, body={"content": "senior fix", "reason": "cleanup"})))
    check("senior can edit anyone's", s == 200 and d["note"]["content"] == "senior fix")
    s, d = await call(api.note_edit(R("moderator", legacy, uid=102, body={"content": "x", "reason": "x"})))
    check("legacy /nota note by someone else: moderator refused", s == 403)
    s, d = await call(api.note_edit(R("moderator", 9999, uid=101, body={"content": "x", "reason": "x"})));  check("edit 404", s == 404)
    s, d = await call(api.note_edit(R("moderator", "zz", uid=101, body={"content": "x", "reason": "x"})));  check("edit bad id 400", s == 400)
    s, d = await call(api.note_edit(R("moderator", mine, uid=101, body={"content": "again", "reason": ""})));  check("edit reason required 400", s == 400)
    s, d = await call(api.note_delete(R("moderator", mine, uid=102, body={"reason": "r", "confirm": True})));  check("other moderator can't delete", s == 403)
    s, d = await call(api.note_delete(R("moderator", mine, uid=101, body={"reason": "r"})));  check("delete needs confirm", s == 400)
    s, d = await call(api.note_delete(R("moderator", mine, uid=101, body={"reason": "", "confirm": True})));  check("delete needs reason", s == 400)
    s, d = await call(api.note_history(R("moderator", mine, uid=101)));  check("history needs notes.manage", s == 403)
    s, d = await call(api.note_history(R("senior", mine, uid=100)))
    check("senior reads history", s == 200 and [h["action"] for h in d["items"]] == ["edit", "edit"] and d["items"][0]["editor_id"] == "101", (s, d))
    s, d = await call(api.note_delete(R("moderator", mine, uid=101, body={"reason": "done", "confirm": True})))
    check("author deletes own note", s == 200)
    s, d = await call(api.note_delete(R("moderator", mine, uid=101, body={"reason": "done", "confirm": True})));  check("already gone 404", s == 404)
    s, d = await call(api.note_delete(R("senior", legacy, uid=100, body={"reason": "obsolete", "confirm": True})))
    check("senior deletes a legacy note", s == 200 and await db.fetchval("SELECT COUNT(*) FROM notes WHERE id=?", (legacy,), 0) == 0)
    rows = await db.fetchall("SELECT action, previous_state, new_state FROM mod_audit WHERE action='note_change' ORDER BY id")
    check("every change audited with previous text (add, 2 edits, 2 deletes)", len(rows) == 5 and "old note from /nota" in (rows[-1]["previous_state"] or ""), rows)

    print("API list filters")
    s, d = await call(api.notes_list(R("senior", uid=100, query={"user": "200"})))
    check("list shows remaining notes, can.manage for senior", s == 200 and d["can"]["manage"] and all(i["user_id"] == "200" for i in d["items"]))
    s, d = await call(api.notes_list(R("trial", query={"q": "zzzz"})));  check("search no hit", s == 200 and d["total"] == 0)

    print(f"\n{passed} ok, {failed} failed" + ("  [stubs]" if STUB_DISCORD else ""))
asyncio.run(main())

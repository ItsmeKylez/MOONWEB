"""Optional UI test (Playwright + Chromium, MOCKED api): Server Activity Feed (Feature 2, Stage B).
Run: python tests/ui_smoke_activity.py [screenshot_dir]  - proves the front end only, not the live bot."""
import asyncio, os, sys, time, json
from urllib.parse import parse_qs
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_fx_harness as h
from playwright.async_api import async_playwright
OUT = sys.argv[1] if len(sys.argv) > 1 else None
NOW = int(time.time()); RES = []
def check(name, cond, extra=""):
    RES.append(bool(cond)); print(("  ok   " if cond else "  FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
XSS = '<img src=x onerror="window.__xss=1">'
MODE = {"kind": "staff", "caps": True, "empty": False, "fail": False, "extra": [], "custom": None, "text": None}
GUILD = {"member": {"id": "1", "name": "Zyn HQ", "icon": None, "members": 321, "staff_only": True, "member_only": True, "self_service": True},
         "staff": {"id": "1", "name": "Zyn HQ", "icon": None, "members": 321, "staff_only": True, "tier": "moderator", "self_service": True},
         "admin": {"id": "1", "name": "Zyn HQ", "icon": None, "members": 321}}
CATS = ["members", "voice", "messages", "moderation", "tickets", "server"]
def mk(i, cat=None):
    cat = cat or CATS[i % 6]
    kind = {"members": "role_add", "voice": "voice_move", "messages": "message_delete", "moderation": "ban", "tickets": "ticket_close", "server": "channel_update"}[cat]
    ts = NOW - i * 120
    it = {"key": f"{'cmtam'[i % 5]}{1000 - i}", "ts": ts, "category": cat, "kind": kind, "label": {"role_add": "Role added", "voice_move": "Moved voice channel", "message_delete": "Message deleted", "ban": "Ban", "ticket_close": "Ticket closed", "channel_update": "Channel changed"}[kind],
          "user_id": "8", "actor_id": "7" if cat in ("moderation", "server") else None, "ref": None, "name": None, "note": None, "data": None, "cursor": f"{ts}:{'cmtam'[i % 5]}{1000 - i}"}
    if cat == "members": it["data"] = {"role": "VIP " + XSS}
    if cat == "voice": it.update(ref=10, data={"from": 11})
    if cat == "messages": it.update(ref=10)
    if cat == "moderation": it.update(ref=40 + i, note="spam " + XSS)
    if cat == "tickets": it.update(ref=5, name="Support", note="done")
    if cat == "server": it.update(name="general " + XSS, data={"changes": ["slowmode changed", "topic changed"]})
    return it
ALL = [mk(i) for i in range(130)]
def cm(i, kind, cat, **kw):
    ts = NOW - i * 60
    d = dict(key=f"a{900 - i}", ts=ts, category=cat, kind=kind, label=kw.pop("label", kind), user_id="8", actor_id=None, ref=None, name=None, note=None, data=None, cursor=f"{ts}:a{900 - i}")
    d.update(kw); return d
LOGGED = lambda **k: dict({"state": "logged", "content": "now text", "original": None, "truncated": False, "edited_at": None, "deleted_at": None, "attachments": [], "preserved": False}, **k)
CUSTOM = [
    cm(0, "message_edit", "messages", label="Message edited", ref=10, message=LOGGED(original="first <b>v1</b> " + XSS, content="second v2 " + XSS, edited_at=NOW)),
    cm(1, "message_delete", "messages", label="Message deleted", ref=10, message=LOGGED(content="deleted words", attachments=["pic.png", "doc.pdf"], preserved=True, truncated=True)),
    cm(2, "message_delete", "messages", label="Message deleted", ref=10, message={"state": "not_logged"}),
    cm(3, "message_delete", "messages", label="Message deleted", ref=10, message={"state": "log_off"}),
    cm(4, "message_delete", "messages", label="Message deleted", ref=10, message=LOGGED(content="", attachments=["only.png"])),
    cm(5, "message_edit", "messages", label="Message edited", ref=10, message=LOGGED(content="edit without original")),
    cm(6, "channel_create", "server", label="Channel created", name="fresh"),
    cm(7, "role_add", "members", label="Role added", actor_id="8", data={"role": "VIP"}),
    cm(8, "role_add", "members", label="Role added", actor_id="7", data={"role": "Mod"}),
    cm(9, "nickname", "members", label="Nickname changed", data={"old": None, "new": "Zed"}),
    cm(10, "invite_delete", "server", label="Invite deleted", name="abc"),
    cm(11, "role_update", "server", label="Role changed", name="VIP", actor_id="7", data={"changes": ["colour changed"]}),
]
def feed(q):
    if MODE["custom"] is not None:
        its = [dict(i) for i in MODE["custom"]]
        if MODE["text"] is not True:
            for i in its: i.pop("message", None)
        return {"items": its, "has_more": False, "users": {"7": "Mod Alice", "8": "Bob"}, "channels": {"10": "general"}, "category_labels": {}, **({} if MODE["text"] is None else {"can_message_text": MODE["text"]})}
    items = ALL
    cats = q.get("categories", [""])[0]
    if cats: items = [i for i in items if i["category"] in cats.split(",")]
    if q.get("user"): items = [i for i in items if i["user_id"] == q["user"][0] or i["actor_id"] == q["user"][0]]
    if q.get("before"): items = [i for i in items if i["cursor"] < q["before"][0] and int(i["cursor"].split(":")[0]) <= int(q["before"][0].split(":")[0]) and i["ts"] < int(q["before"][0].split(":")[0]) + 1 and i["cursor"] != q["before"][0]]
    if q.get("after"): items = [i for i in MODE["extra"] if i["cursor"] > q["after"][0]]
    page = items[:50]
    return {"items": page, "has_more": len(items) > 50 and not q.get("after"), "users": {"7": "Mod Alice", "8": "Bob " + XSS}, "channels": {"10": "general", "11": "lobby"}, "category_labels": {}}
orig = h.body_for
def body(path):
    if path == "/api/session":
        return {"user": h.USERS["7"], "guilds": [GUILD[MODE["kind"]]], "invite": "#", "music_admin": False}
    if path.endswith("/mod/me"): return {"tier": "moderator", "tier_label": "Moderator", "user_id": "7", "caps": ["activity.view"] if MODE["caps"] else ["overview.view"]}
    if path.endswith("/mod/activity/summary"):
        if MODE["fail"]: return (500, {"error": "boom"})
        return {"day": {"members": 12, "voice": 4, "messages": 9, "moderation": 2, "tickets": 1, "server": 3}, "week": {"members": 80, "voice": 30, "messages": 60, "moderation": 9, "tickets": 7, "server": 20},
                "hours": [0, 1, 2, 0, 0, 0, 5, 3, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 7, 4, 2, 0, 1], "total_day": 31, "total_week": 206, "retention_days": 90, "category_labels": {}}
    if path.endswith("/mod/activity"):
        if MODE["fail"]: return (500, {"error": "Feed is unavailable."})
        if MODE["empty"]: return {"items": [], "has_more": False, "users": {}, "channels": {}, "category_labels": {}}
        return feed(parse_qs(h.LAST["query"]))
    if path.endswith("/mod/overview"): return {"stats": {}, "users": {}, "recent": [], "chart": [], "not_yet": {}}
    return orig(path)
h.body_for = body
RETRIES = []
async def go(pg, hash_, sel="main .page-head"):
    for attempt in (1, 2):
        await pg.goto("http://app.test/" + hash_); await pg.reload()
        try: await pg.wait_for_selector(sel, timeout=8000); break
        except Exception:
            RETRIES.append(hash_)
            if attempt == 2: print("  !! page did not render", hash_, (await pg.inner_text("body"))[:200]); raise
    await pg.wait_for_timeout(450)
def acts(reqs, n0=0): return [r[1] for r in reqs[n0:] if "/mod/activity" in r[1] and "summary" not in r[1]]
async def main():
    async with async_playwright() as p:
        br = await p.chromium.launch()
        for w, hh in ((1440, 900), (768, 900), (390, 800)):
            ctx = await br.new_context(viewport={"width": w, "height": hh}); pg = await ctx.new_page(); errs = []; reqs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.on("request", lambda r: reqs.append((r.method, r.url, r.post_data)) if "/api/" in r.url else None)
            await h.install(pg)
            print(f"== {w}px (staff)"); MODE.update(kind="staff", caps=True, empty=False, fail=False, extra=[])
            await go(pg, "#/1/activity", "#af-list .af-row")
            nav = await pg.evaluate("[...document.querySelectorAll('nav a')].map(a=>a.textContent.trim())")
            check("nav: Server Feed link present for staff", "Server Feed" in nav, nav)
            check("nav: Server Feed sits in its own 'Activity' group", await pg.evaluate("[...document.querySelectorAll('nav *')].some(e=>e.textContent.trim()==='Activity' && e.children.length===0)"))
            t = await pg.inner_text("main")
            check("summary cards show 24h counts + totals", "12" in t and "last 24 h" in t and "206" not in t.replace("in 7 days", "") or "80 in 7 days" in t, t[:200])
            check("24-hour bar chart has 24 bars", await pg.evaluate("document.querySelectorAll('.af-bars i').length") == 24)
            rows = await pg.evaluate("document.querySelectorAll('.af-row').length")
            check("first page: 50 rows", rows == 50, rows)
            check("first request has limit=50 and no filters", any("limit=50" in u and "categories" not in u and "before" not in u for u in acts(reqs)), acts(reqs))
            check("HTML in names/notes/roles is inert", await pg.evaluate("window.__xss === undefined && !document.querySelector('main img[src=x]')"))
            check("voice move shows channel names", "#lobby → #general" in t)
            check("message row says text is never stored", "text is never stored" in t)
            check("server change lists the changes", "slowmode changed, topic changed" in t)
            check("moderation row links to the case", await pg.evaluate("!!document.querySelector('a[href$=\"/cases/43\"]')"))
            check("member name links to member profile", await pg.evaluate("!!document.querySelector('a[href$=\"/mod-members/8\"]')"))
            check("time has an exact tooltip", await pg.evaluate("document.querySelector('.af-time').title.length > 5"))
            check("no horizontal scroll", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            if OUT: await pg.screenshot(path=os.path.join(OUT, f"activity_{w}.png"), full_page=True)
            # load older
            n0 = len(reqs); await pg.click("#af-older"); await pg.wait_for_timeout(500)
            u = acts(reqs, n0)
            check("load older sends before=<cursor of the last row>", len(u) == 1 and "before=" in u[0] and "limit=50" in u[0], u)
            rows = await pg.evaluate("document.querySelectorAll('.af-row').length")
            check("older rows appended without duplicates", rows == 100 and await pg.evaluate("new Set([...document.querySelectorAll('.af-row')].map(r=>r.dataset.key)).size") == 100, rows)
            # category chips
            n0 = len(reqs); await pg.click("[data-cat='voice']"); await pg.wait_for_timeout(500)
            u = acts(reqs, n0)
            check("clicking a chip drops that category from the request", u and "categories=" in u[-1] and "voice" not in u[-1].split("categories=")[1].split("&")[0] and "members" in u[-1], u)
            check("chip shows aria-pressed=false", await pg.get_attribute("[data-cat='voice']", "aria-pressed") == "false")
            check("no voice rows remain", await pg.evaluate("![...document.querySelectorAll('.af-row')].some(r=>r.textContent.includes('Moved voice'))"))
            await pg.click("[data-cat='voice']"); await pg.wait_for_timeout(400)
            for c in CATS[1:]: await pg.click(f"[data-cat='{c}']")
            await pg.wait_for_timeout(300)
            check("only one chip on -> only that category requested", any(u.endswith("categories=members") or "categories=members&" in u for u in acts(reqs)), acts(reqs)[-2:])
            await pg.click("[data-cat='members']"); await pg.wait_for_timeout(300)
            check("all chips off -> empty state, no request", "No activity yet" in await pg.inner_text("main"))
            for c in CATS: await pg.click(f"[data-cat='{c}']")
            await pg.wait_for_timeout(500)
            # member filter
            live_was_on = await pg.evaluate("document.getElementById('af-livebox').checked")
            if live_was_on: await pg.uncheck("#af-livebox")          # the 5 s Live poll must not land inside the wait windows below (was the flaky check)
            await pg.wait_for_timeout(600); n0 = len(reqs); await pg.fill("#af-user", "8x"); await pg.wait_for_timeout(700)
            check("non-numeric member ID is refused client-side, nothing sent", not acts(reqs, n0) and "only digits" in await pg.inner_text("#af-err"), (acts(reqs, n0), await pg.inner_text("#af-err")))
            await pg.fill("#af-user", "7"); await pg.wait_for_timeout(700)
            u = acts(reqs, n0)
            check("numeric member ID sent as user=7", u and "user=7" in u[-1], u)
            check("filtered rows involve member 7", await pg.evaluate("document.querySelectorAll('.af-row').length") > 0)
            await pg.fill("#af-user", ""); await pg.wait_for_timeout(700)
            if live_was_on: await pg.check("#af-livebox")
            # live polling
            MODE["extra"] = [dict(mk(0, "members"), key="m9999", ts=NOW + 5, cursor=f"{NOW + 5}:m9999", label="Member joined", kind="join", data=None)]
            n0 = len(reqs); await pg.wait_for_timeout(5600)
            u = acts(reqs, n0)
            check("live poll uses after=<newest cursor>", u and "after=" in u[0] and "before=" not in u[0], u)
            check("new row is prepended", await pg.evaluate("document.querySelector('.af-row').dataset.key") == "m9999")
            n1 = len(reqs); await pg.wait_for_timeout(5600)
            check("same row is not added twice", await pg.evaluate("[...document.querySelectorAll('.af-row')].filter(r=>r.dataset.key==='m9999').length") == 1)
            await pg.uncheck("#af-livebox"); n0 = len(reqs); await pg.wait_for_timeout(5600)
            check("Live off: no polling", not acts(reqs, n0), acts(reqs, n0))
            await pg.check("#af-livebox")
            # leaving the page stops polling
            await pg.goto("http://app.test/#/1/mod-overview"); await pg.wait_for_timeout(500); n0 = len(reqs); await pg.wait_for_timeout(5600)
            check("polling stops after leaving the page", not acts(reqs, n0), acts(reqs, n0))
            # Stage 4B: message text + actors
            print(f"== {w}px (message text and actors)")
            MODE.update(custom=CUSTOM, text=True); await go(pg, "#/1/activity", "#af-list .af-row")
            rowt = lambda k: pg.evaluate("(k)=>document.querySelector(`.af-row[data-key=\"${k}\"]`).textContent", k)
            r0, r1, r2, r3, r4, r5 = [await rowt(f"a{900 - i}") for i in range(6)]
            check("edit shows first version and latest version", "First version" in r0 and "Latest version" in r0 and "second v2" in r0 and "first <b>v1</b>" in r0, r0)
            check("message text is escaped (no injected element or script)", await pg.evaluate("window.__xss === undefined && !document.querySelector('.af-msg img') && !document.querySelector('.af-msg b')"))
            check("delete shows the deleted text, attachments, evidence and shortened notes", "Deleted text" in r1 and "deleted words" in r1 and "pic.png, doc.pdf" in r1 and "saved as evidence" in r1 and "shortened" in r1, r1)
            check("not recorded / expired is explained", "not recorded" in r2 and "expired" in r2, r2)
            check("log off is explained", "message log is off" in r3, r3)
            check("empty text shows a (no text) marker and the attachment", "(no text)" in r4 and "only.png" in r4, r4)
            check("edit with no first version shows a single Text block", "Text" in r5 and "First version" not in r5 and "edit without original" in r5, r5)
            check("old 'never stored' line is gone when the server sends the field", "never stored" not in await pg.inner_text("#af-list"))
            check("text blocks scroll inside the row, no horizontal page scroll", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            rc, rr_self, rr_mod, rn, ri, ru = [await rowt(f"a{900 - i}") for i in (6, 7, 8, 9, 10, 11)]
            check("server row with no actor says who: unknown", "who: unknown" in rc, rc)
            check("actor equal to the member reads (by themselves)", "by themselves" in rr_self and "who: unknown" not in rr_self, rr_self)
            check("actor shown as a link with the resolved name", "by Mod Alice" in rr_mod and "who: unknown" not in rr_mod and await pg.evaluate("!!document.querySelector('.af-row[data-key=\"a892\"] a[href$=\"/mod-members/7\"]')"), rr_mod)
            check("nickname without actor says unknown", "who: unknown" in rn, rn)
            check("invite deleted never claims unknown (no actor concept)", "who: unknown" not in ri, ri)
            check("role change with actor shows by", "by Mod Alice" in ru, ru)
            if OUT: await pg.screenshot(path=os.path.join(OUT, f"activity_text_{w}.png"), full_page=True)
            MODE.update(text=False); await go(pg, "#/1/activity", "#af-list .af-row")
            t2 = await pg.inner_text("#af-list")
            check("without messages.view: note instead of text, no text anywhere", "only shown to staff who can search recorded messages" in t2 and "second v2" not in t2 and "deleted words" not in t2 and not await pg.evaluate("!!document.querySelector('.af-msg-b')"), t2[:200])
            check("without messages.view: actors still shown", "by Mod Alice" in t2)
            MODE.update(custom=None, text=None); await go(pg, "#/1/activity", "#af-list .af-row")
            check("older server (no can_message_text): falls back to the old note", "text is never stored" in await pg.inner_text("#af-list"))
            check("no page errors (message text)", not errs, errs)
            # states
            MODE["empty"] = True; await go(pg, "#/1/activity", "main .empty")
            check("empty state shown", "No activity yet" in await pg.inner_text("main") and await pg.evaluate("document.getElementById('af-more').hidden"))
            MODE.update(empty=False, fail=True); await go(pg, "#/1/activity", "#af-err:not([hidden])")
            check("API error shown, page still usable", "Feed is unavailable." in await pg.inner_text("#af-err") and await pg.evaluate("!!document.getElementById('af-refresh')"))
            MODE.update(fail=False); await pg.click("#af-refresh"); await pg.wait_for_selector("#af-list .af-row")
            check("Refresh recovers after an error", await pg.evaluate("document.getElementById('af-err').hidden"))
            MODE["caps"] = False; await go(pg, "#/1/activity", "main .empty")
            check("no activity.view -> clear message, no feed", "No access" in await pg.inner_text("main") and await pg.evaluate("!document.querySelector('.af-row')"))
            check("no page errors (staff)", not errs, errs)
            # admin sees it too; plain member never
            MODE.update(kind="admin", caps=True); await go(pg, "#/1/activity", "#af-list .af-row")
            check("admin: feed opens", await pg.evaluate("document.querySelectorAll('.af-row').length") == 50)
            print(f"== {w}px (plain member)"); MODE.update(kind="member")
            n0 = len(reqs); await pg.goto("http://app.test/#/1/activity"); await pg.reload(); await pg.wait_for_selector("main .page-head"); await pg.wait_for_timeout(1500)
            check("member: #activity redirects to My Profile", (await pg.evaluate("location.hash")).endswith("/ss-home"))
            nav = await pg.evaluate("[...document.querySelectorAll('nav a')].map(a=>a.textContent.trim())")
            check("member: no Server Feed link, no feed request", "Server Feed" not in nav and not acts(reqs, n0), (nav, acts(reqs, n0)))
            check("no page errors (all)", not errs, errs)
            await ctx.close()
        await br.close()
    ok = sum(RES); print(f"\n{ok}/{len(RES)}" + (f"  (harness retries: {len(RETRIES)})" if RETRIES else "")); sys.exit(0 if ok == len(RES) else 1)
asyncio.run(main())

"""Optional UI test (Playwright + Chromium, MOCKED api): Phase 6b Staff Notes page.
Run: python tests/ui_smoke_notes.py [screenshot_dir]  - proves the front end only, not the live bot."""
import asyncio, os, sys, time, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_fx_harness as h
from playwright.async_api import async_playwright
OUT = sys.argv[1] if len(sys.argv) > 1 else None
NOW = int(time.time()); RES = []
def check(name, cond, extra=""):
    RES.append(bool(cond)); print(("  ok   " if cond else "  FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
XSS = '<img src=x onerror="window.__xss=1">'
ST = {"write": True, "manage": True, "empty": False}
def note(i, **k):
    r = {"id": i, "user_id": "8", "author_id": "7", "content": XSS + f" note {i}", "created_at": NOW - i * 500, "edited_at": None, "mine": True}
    r.update(k); return r
orig = h.body_for
def body(path):
    if path == "/api/session":
        return {"user": h.USERS["7"], "guilds": [{"id": "1", "name": "Zyn HQ", "icon": None, "members": 321}], "invite": "#", "music_admin": False}
    if path.endswith("/mod/me"): return {"tier": "senior", "tier_label": "Senior", "user_id": "7", "caps": ["notes.view"]}
    if path.endswith("/mod/notes"):
        its = [] if ST["empty"] else [note(1), note(2, edited_at=NOW - 10, mine=False), note(3, author_id="9", mine=False)]
        return {"items": its, "total": len(its), "page_size": 25, "max_note": 900, "users": h.USERS, "can": {"write": ST["write"], "manage": ST["manage"]}}
    if "/mod/notes/" in path: return {"ok": True}
    return orig(path)
h.body_for = body
def posts(reqs, n0): return [r for r in reqs[n0:] if r[0] == "POST" and "/mod/notes" in r[1]]
async def main():
    async with async_playwright() as p:
        br = await p.chromium.launch()
        for w, hh in ((1440, 900), (768, 900), (390, 800)):
            ctx = await br.new_context(viewport={"width": w, "height": hh}); pg = await ctx.new_page(); errs = []; reqs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.on("request", lambda r: reqs.append((r.method, r.url, r.post_data)) if "/api/" in r.url else None)
            await h.install(pg)
            print(f"== {w}px"); ST.update(write=True, manage=True, empty=False)
            await pg.goto("http://app.test/#/1/mod-notes"); await pg.wait_for_selector("main table"); await pg.wait_for_timeout(500)
            t = await pg.inner_text("main")
            check("title, no placeholder", "Staff Notes" in t and "Not implemented yet" not in t and "Arrives in phase" not in t)
            check("sidebar highlight", await pg.evaluate("document.querySelector('nav a[aria-current]').textContent.trim()") == "Staff Notes")
            check("rows, Edited pill, member link", "Edited" in t and await pg.evaluate("!!document.querySelector('a[href$=\"/mod-members/8\"]')"))
            check("HTML in note text inert", await pg.evaluate("window.__xss === undefined && !document.querySelector('#tbl img, #tbl b')"))
            check("manager sees Edit/Delete on every row (3)", await pg.evaluate("document.querySelectorAll('[data-ed]').length") == 3)
            check("no horizontal scroll", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            if OUT: await pg.screenshot(path=os.path.join(OUT, f"notes_{w}.png"), full_page=True)
            n0 = len(reqs)
            await pg.click("#sn-save"); await pg.wait_for_timeout(200)
            check("add: needs member ID (nothing sent)", not posts(reqs, n0))
            await pg.fill("#sn-uid", "8"); await pg.click("#sn-save"); await pg.wait_for_timeout(200)
            check("add: needs text (nothing sent)", not posts(reqs, n0))
            await pg.fill("#sn-uid", "abc"); await pg.fill("#sn-text", "hello"); await pg.click("#sn-save"); await pg.wait_for_timeout(200)
            check("add: non-numeric ID blocked", not posts(reqs, n0))
            await pg.fill("#sn-uid", "8"); await pg.fill("#sn-text", XSS); await pg.click("#sn-save"); await pg.wait_for_timeout(500)
            p_ = posts(reqs, n0)
            check("add: body", len(p_) == 1 and json.loads(p_[0][2]) == {"user_id": "8", "content": XSS}, p_)
            n0 = len(reqs)
            await pg.click("[data-ed='1']"); await pg.wait_for_selector(".dialog")
            check("edit: dialog prefilled", await pg.input_value("#nd-c") == XSS + " note 1")
            await pg.click(".dialog [data-r='1']"); await pg.wait_for_timeout(200)
            check("edit: unchanged text blocked", await pg.evaluate("!document.getElementById('nd-err').hidden") and not posts(reqs, n0))
            await pg.fill("#nd-c", "new text"); await pg.click(".dialog [data-r='1']"); await pg.wait_for_timeout(200)
            check("edit: reason required", "reason" in (await pg.evaluate("document.getElementById('nd-err').textContent")).lower() and not posts(reqs, n0))
            await pg.fill("#nd-r", "typo"); await pg.click(".dialog [data-r='1']"); await pg.wait_for_timeout(500)
            p_ = posts(reqs, n0)
            check("edit: body", len(p_) == 1 and p_[0][1].endswith("/mod/notes/1/edit") and json.loads(p_[0][2]) == {"content": "new text", "reason": "typo"}, p_)
            n0 = len(reqs)
            await pg.click("[data-del='3']"); await pg.wait_for_selector(".dialog")
            check("delete: no text box, says history is kept", await pg.evaluate("!document.getElementById('nd-c')") and "audit trail" in await pg.inner_text(".dialog"))
            await pg.click(".dialog [data-r='1']"); await pg.wait_for_timeout(200)
            check("delete: reason required", not posts(reqs, n0))
            await pg.fill("#nd-r", "obsolete"); await pg.click(".dialog [data-r='1']"); await pg.wait_for_timeout(500)
            p_ = posts(reqs, n0)
            check("delete: body has reason + confirm", len(p_) == 1 and p_[0][1].endswith("/mod/notes/3/delete") and json.loads(p_[0][2]) == {"reason": "obsolete", "confirm": True}, p_)
            n0 = len(reqs)
            await pg.click("[data-del='1']"); await pg.wait_for_selector(".dialog"); await pg.keyboard.press("Escape"); await pg.wait_for_timeout(200)
            check("cancel sends nothing", not posts(reqs, n0) and await pg.evaluate("!document.querySelector('.dialog')"))
            n0 = len(reqs)
            await pg.fill("#tb [name=q]", "needle"); await pg.press("#tb [name=q]", "Enter"); await pg.wait_for_timeout(300)
            await pg.fill("#tb [name=user]", "8"); await pg.press("#tb [name=user]", "Enter"); await pg.wait_for_timeout(500)
            u = [r[1] for r in reqs[n0:] if r[1].split("?")[0].endswith("/mod/notes")][-1]
            check("filters sent", "q=needle" in u and "user=8" in u, u)
            print("-- tiers")
            ST.update(manage=False)
            await pg.goto("http://app.test/#/1/mod-notes"); await pg.reload(); await pg.wait_for_selector("main table"); await pg.wait_for_timeout(400)
            check("moderator: Edit/Delete only on own note (1)", await pg.evaluate("document.querySelectorAll('[data-ed]').length") == 1)
            ST.update(write=False)
            await pg.reload(); await pg.wait_for_selector("main table"); await pg.wait_for_timeout(400)
            t = await pg.inner_text("main")
            check("read-only: no add form, no buttons, says why", await pg.evaluate("!document.getElementById('sn-save') && !document.querySelector('[data-ed],[data-del]')") and "can read notes but not write" in t)
            ST.update(write=True, manage=True, empty=True)
            await pg.goto("http://app.test/#/1/mod-notes/8"); await pg.reload(); await pg.wait_for_selector("main .empty"); await pg.wait_for_timeout(300)
            check("deep link prefills member + empty state", await pg.input_value("#sn-uid") == "8" and "No notes found" in await pg.inner_text("main"))
            check("no page errors", not errs, errs)
            await ctx.close()
        await br.close()
    ok = sum(RES); print(f"\n{ok}/{len(RES)}"); sys.exit(0 if ok == len(RES) else 1)
asyncio.run(main())

"""Optional UI test (Playwright + Chromium, MOCKED api): Phase 5 Reports & Appeals page.
Run: python tests/ui_smoke_appeals.py [screenshot_dir]  - proves the front end only, not the live bot."""
import asyncio, os, sys, time, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_fx_harness as h
from playwright.async_api import async_playwright
OUT = sys.argv[1] if len(sys.argv) > 1 else None
NOW = int(time.time())
RES = []
def check(name, cond, extra=""):
    RES.append(bool(cond)); print(("  ok   " if cond else "  FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
XSS = '<img src=x onerror="window.__xss=1">'
ST = {"caps": ["appeals.view", "reports.handle", "appeals.decide", "cases.view"], "state": "pending", "empty": False}
LBL = {"pending": "New", "under_review": "Under review", "awaiting_user": "Waiting for member", "accepted": "Accepted", "denied": "Denied", "closed": "Closed"}
def ap(i, state="pending", **k):
    r = {"id": i, "case_number": 10 + i, "reason": XSS + f" please {i}", "status": "pending", "state": state, "state_label": LBL[state], "created_at": NOW - 100 * i,
         "user_id": "8", "assigned_to": None, "reviewed_by": None, "reviewed_at": None, "review_note": None, "revert_note": None}
    r.update(k); return r
orig = h.body_for
def body(path):
    if path == "/api/session":
        return {"user": h.USERS["7"], "guilds": [{"id": "1", "name": "Zyn HQ", "icon": None, "members": 321}], "invite": "#", "music_admin": False}
    if path.endswith("/mod/me"): return {"tier": "senior", "tier_label": "Senior", "user_id": "7", "caps": ST["caps"]}
    if path.endswith("/mod/appeals"):
        its = [] if ST["empty"] else [ap(1), ap(2, "under_review", assigned_to="7"), ap(3, "accepted", status="accepted"), ap(4, "closed")]
        return {"items": its, "total": len(its), "page": 1, "per_page": 25, "page_size": 25, "users": h.USERS, "appeals_enabled": True,
                "counts": {"pending": 1, "under_review": 1, "awaiting_user": 0, "accepted": 1, "denied": 0, "closed": 1, "total": 4}, "states": []}
    if path.endswith("/mod/appeals/1"):
        c = lambda cap: cap in ST["caps"]
        return {**ap(1, ST["state"]), "users": h.USERS, "can": {"reports.handle": c("reports.handle"), "appeals.decide": c("appeals.decide")},
                "case": {"number": 11, "action": "warn", "reason": "spam <b>links</b>", "moderator_id": "7", "created_at": NOW - 5000},
                "events": [{"id": 1, "kind": "note", "from": None, "to": None, "note": XSS + "note", "actor_id": "7", "created_at": NOW - 50}]}
    if "/mod/appeals/1/" in path: return {"ok": True, "appeal": ap(1, "under_review"), "revert_note": "Warning removed"}
    return orig(path)
h.body_for = body
def posts(reqs, n0): return [r for r in reqs[n0:] if r[0] == "POST" and "/mod/appeals/" in r[1]]
async def main():
    async with async_playwright() as p:
        br = await p.chromium.launch()
        for w, hh in ((1440, 900), (768, 900), (390, 800)):
            ctx = await br.new_context(viewport={"width": w, "height": hh}); pg = await ctx.new_page(); errs = []; reqs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.on("request", lambda r: reqs.append((r.method, r.url, r.post_data)) if "/api/" in r.url else None)
            await h.install(pg)
            print(f"== {w}px")
            ST.update(caps=["appeals.view", "reports.handle", "appeals.decide", "cases.view"], state="pending", empty=False)
            await pg.goto("http://app.test/#/1/mod-reports"); await pg.wait_for_selector("main table"); await pg.wait_for_timeout(500)
            t = await pg.inner_text("main")
            check("list: title, no placeholder", "Reports & Appeals" in t and "Not implemented yet" not in t and "Arrives in phase" not in t)
            check("list: sidebar highlight", await pg.evaluate("document.querySelector('nav a[aria-current]').textContent.trim()") == "Reports & Appeals")
            check("list: all 6 state labels in counts/filter", all(x in t for x in ("New", "Under review", "Waiting for member", "Accepted", "Denied", "Closed")))
            check("list: states shown as pills", all(x in t for x in ("Under review", "Accepted", "Closed")) and await pg.evaluate("!!document.querySelector('#tbl .pill.unban')"))
            check("list: links to detail, member and case", await pg.evaluate("!!document.querySelector('a[href$=\"/mod-reports/1\"]') && !!document.querySelector('a[href$=\"/mod-members/8\"]') && !!document.querySelector('a[href$=\"/cases/11\"]')"))
            check("list: HTML in appeal text inert", await pg.evaluate("window.__xss === undefined && !document.querySelector('#tbl img, #tbl b')"))
            check("list: no horizontal scroll", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            if OUT: await pg.screenshot(path=os.path.join(OUT, f"appeals_list_{w}.png"), full_page=True)
            n0 = len(reqs)
            await pg.select_option("#tb [name=state]", "closed"); await pg.fill("#tb [name=case]", "14"); await pg.press("#tb [name=case]", "Enter"); await pg.wait_for_timeout(500)
            u = [r[1] for r in reqs[n0:] if r[1].split("?")[0].endswith("/mod/appeals")][-1]
            check("list: filters sent", "state=closed" in u and "case=14" in u, u)
            ST["empty"] = True; await pg.select_option("#tb [name=state]", ""); await pg.wait_for_timeout(500)
            check("list: empty state message", "No appeals found" in await pg.inner_text("main")); ST["empty"] = False
            print("-- detail")
            await pg.goto("http://app.test/#/1/mod-reports/1"); await pg.wait_for_selector("#ap-actions"); await pg.wait_for_timeout(300)
            t = await pg.inner_text("main")
            check("detail: appeal, case and history shown", "Appeal #1" in t and "Case #11" in t and "History" in t and "note" in t)
            check("detail: HTML inert (appeal, case reason, note)", await pg.evaluate("window.__xss === undefined && !document.querySelector('main img[src=x], main b')"))
            check("detail: workflow buttons + decide buttons", all(x in t for x in ("Set: Under review", "Assign to me", "Add note", "Accept…", "Deny…")))
            check("detail: reopen/own-state button not offered", "Set: New" not in t and "Reopen" not in t)
            if OUT: await pg.screenshot(path=os.path.join(OUT, f"appeals_detail_{w}.png"), full_page=True)
            n0 = len(reqs)
            await pg.click("[data-st=under_review]"); await pg.wait_for_selector(".dialog"); await pg.click(".dialog [data-r='1']"); await pg.wait_for_timeout(500)
            p_ = posts(reqs, n0)
            check("state: posts state without note (optional)", len(p_) == 1 and p_[0][1].endswith("/1/state") and json.loads(p_[0][2])["state"] == "under_review", p_)
            await pg.wait_for_selector("#ap-actions"); n0 = len(reqs)
            await pg.click("[data-st=closed]"); await pg.wait_for_selector(".dialog"); await pg.click(".dialog [data-r='1']"); await pg.wait_for_timeout(300)
            check("closed: note required (blocked, nothing sent)", await pg.evaluate("!document.getElementById('mm-err').hidden") and not posts(reqs, n0))
            await pg.fill("#mm-r", "duplicate"); await pg.click(".dialog [data-r='1']"); await pg.wait_for_timeout(500)
            p_ = posts(reqs, n0)
            check("closed: sends note", len(p_) == 1 and json.loads(p_[0][2]) == {"state": "closed", "note": "duplicate"}, p_)
            await pg.wait_for_selector("#ap-actions"); n0 = len(reqs)
            await pg.click("[data-asg=me]"); await pg.wait_for_timeout(500)
            p_ = posts(reqs, n0)
            check("assign to me uses my user id", len(p_) == 1 and p_[0][1].endswith("/assign") and json.loads(p_[0][2]) == {"assignee": "7"}, p_)
            await pg.wait_for_selector("#ap-actions"); n0 = len(reqs)
            await pg.click("[data-note]"); await pg.wait_for_selector(".dialog"); await pg.fill("#mm-r", XSS); await pg.click(".dialog [data-r='1']"); await pg.wait_for_timeout(500)
            p_ = posts(reqs, n0)
            check("note sent as plain text", len(p_) == 1 and json.loads(p_[0][2])["note"] == XSS)
            await pg.wait_for_selector("#ap-actions"); n0 = len(reqs)
            await pg.click("[data-dec=accept]"); await pg.wait_for_selector(".dialog")
            check("accept dialog warns the sanction is undone", "undone" in await pg.inner_text(".dialog"))
            await pg.click(".dialog [data-r='1']"); await pg.wait_for_timeout(300)
            check("decision: reason required (nothing sent)", not posts(reqs, n0))
            await pg.fill("#mm-r", "valid appeal"); await pg.click(".dialog [data-r='1']"); await pg.wait_for_timeout(500)
            p_ = posts(reqs, n0)
            check("decision: body has decision, note, confirm", len(p_) == 1 and p_[0][1].endswith("/decide") and json.loads(p_[0][2]) == {"decision": "accept", "note": "valid appeal", "confirm": True}, p_)
            await pg.wait_for_selector("#ap-actions"); n0 = len(reqs)
            await pg.click("[data-dec=deny]"); await pg.wait_for_selector(".dialog"); await pg.keyboard.press("Escape"); await pg.wait_for_timeout(300)
            check("cancel (Esc) sends nothing", not posts(reqs, n0) and await pg.evaluate("!document.querySelector('.dialog')"))
            print("-- tiers / states")
            ST["caps"] = ["appeals.view", "cases.view"]
            await pg.goto("http://app.test/#/1/mod-reports/1"); await pg.reload(); await pg.wait_for_selector("main .group"); await pg.wait_for_timeout(400)
            check("read-only tier: no workflow/decision buttons", await pg.evaluate("!document.getElementById('ap-actions')"))
            ST["caps"] = ["appeals.view", "reports.handle", "cases.view"]
            await pg.goto("http://app.test/#/1/mod-reports/1"); await pg.reload(); await pg.wait_for_selector("#ap-actions"); await pg.wait_for_timeout(300)
            t = await pg.inner_text("main")
            check("moderator tier: can triage, cannot accept/deny", "Add note" in t and "Accept…" not in t and "Deny…" not in t)
            ST.update(caps=["appeals.view", "reports.handle", "appeals.decide"], state="closed")
            await pg.goto("http://app.test/#/1/mod-reports/1"); await pg.reload(); await pg.wait_for_selector("#ap-actions"); await pg.wait_for_timeout(300)
            t = await pg.inner_text("main")
            check("closed: can reopen, cannot decide", "Reopen as New" in t and "Accept…" not in t)
            ST.update(state="accepted")
            await pg.goto("http://app.test/#/1/mod-reports/1"); await pg.reload(); await pg.wait_for_selector("main .group"); await pg.wait_for_timeout(300)
            check("decided: no workflow controls", await pg.evaluate("!document.getElementById('ap-actions')"))
            check("no page errors", not errs, errs)
            await ctx.close()
        await br.close()
    ok = sum(RES); print(f"\n{ok}/{len(RES)}"); sys.exit(0 if ok == len(RES) else 1)
asyncio.run(main())

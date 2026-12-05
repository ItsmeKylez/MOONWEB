"""Optional UI test (Playwright + Chromium, MOCKED api): Phase 6a Moderator Logs page.
Run: python tests/ui_smoke_logs.py [screenshot_dir]  - proves the front end only, not the live bot."""
import asyncio, os, sys, time, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_fx_harness as h
from playwright.async_api import async_playwright
OUT = sys.argv[1] if len(sys.argv) > 1 else None
NOW = int(time.time()); RES = []
def check(name, cond, extra=""):
    RES.append(bool(cond)); print(("  ok   " if cond else "  FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
XSS = '<img src=x onerror="window.__xss=1">'
ST = {"empty": False}
ACTIONS = ["ban", "warn", "appeal_decision", "report_handle", "message_delete"]
def ent(i, **k):
    r = {"id": i, "actor_id": "7", "actor_name": "mod", "action": "ban", "target_id": "8", "target_name": "bob", "case_number": 12, "reason": XSS + f" reason {i}",
         "previous_state": None, "new_state": None, "source": "dashboard", "created_at": NOW - i * 300}
    r.update(k); return r
orig = h.body_for
def body(path):
    if path == "/api/session":
        return {"user": h.USERS["7"], "guilds": [{"id": "1", "name": "Zyn HQ", "icon": None, "members": 321}], "invite": "#", "music_admin": False}
    if path.endswith("/mod/me"): return {"tier": "senior", "tier_label": "Senior", "user_id": "7", "caps": ["audit.view"]}
    if path.endswith("/mod/audit"):
        its = [] if ST["empty"] else [ent(1), ent(2, action="appeal_decision", case_number=None, previous_state={"state": "pending"}, new_state={"state": "denied", "x": XSS}),
                                      ent(3, action="warn_remove", target_id=None, reason=None, source="api")]
        return {"items": its, "total": len(its), "page": 1, "page_size": 25, "users": h.USERS, "actions": ACTIONS}
    return orig(path)
h.body_for = body
async def main():
    async with async_playwright() as p:
        br = await p.chromium.launch()
        for w, hh in ((1440, 900), (768, 900), (390, 800)):
            ctx = await br.new_context(viewport={"width": w, "height": hh}); pg = await ctx.new_page(); errs = []; reqs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.on("request", lambda r: reqs.append(r.url) if "/api/" in r.url else None)
            await h.install(pg)
            print(f"== {w}px"); ST["empty"] = False
            await pg.goto("http://app.test/#/1/mod-logs"); await pg.wait_for_selector("main table"); await pg.wait_for_timeout(500)
            t = await pg.inner_text("main")
            check("title, no placeholder", "Moderator Logs" in t and "Not implemented yet" not in t and "Arrives in phase" not in t)
            check("sidebar highlight", await pg.evaluate("document.querySelector('nav a[aria-current]').textContent.trim()") == "Moderator Logs")
            check("says entries can't be edited", "can't be edited or deleted" in t)
            check("known actions get English labels", "ban" in t.lower() and "warning removed" in t.lower() and "appeal_decision" not in t and "warn_remove" not in t)
            check("links to member and case", await pg.evaluate("!!document.querySelector('a[href$=\"/mod-members/8\"]') && !!document.querySelector('a[href$=\"/cases/12\"]')"))
            check("missing reason shown as '(no reason)'", "(no reason)" in t)
            check("non-dashboard source shown", "api" in t)
            check("action filter filled from the API", await pg.evaluate("document.querySelectorAll('#tb [name=action] option').length") == len(ACTIONS) + 1)
            check("before/after is collapsed details with both sides", await pg.evaluate("(() => { const d = document.querySelector('#tbl details'); return !!d && !d.open && d.textContent.includes('Before') && d.textContent.includes('After') && d.textContent.includes('denied'); })()"))
            check("HTML in reason / state is inert", await pg.evaluate("window.__xss === undefined && !document.querySelector('#tbl img, #tbl b')"))
            check("no horizontal page scroll", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            if OUT: await pg.screenshot(path=os.path.join(OUT, f"logs_{w}.png"), full_page=True)
            n0 = len(reqs)
            await pg.fill("#tb [name=q]", "needle"); await pg.press("#tb [name=q]", "Enter"); await pg.wait_for_timeout(300)
            await pg.fill("#tb [name=actor]", "7"); await pg.press("#tb [name=actor]", "Enter"); await pg.wait_for_timeout(300)
            await pg.select_option("#tb [name=action]", "ban"); await pg.wait_for_timeout(300)
            await pg.fill("#tb [name=case]", "12"); await pg.press("#tb [name=case]", "Enter"); await pg.wait_for_timeout(300)
            await pg.fill("#tb [name=fd]", "2026-11-01"); await pg.wait_for_timeout(500)
            u = [r for r in reqs[n0:] if r.split("?")[0].endswith("/mod/audit")][-1]
            check("filters sent (text, actor, action, case, from)", all(x in u for x in ("q=needle", "actor=7", "action=ban", "case=12", "from=")) and "from=&" not in u, u)
            ST["empty"] = True; await pg.fill("#tb [name=q]", "zzz"); await pg.press("#tb [name=q]", "Enter"); await pg.wait_for_timeout(500)
            check("empty state message", "No log entries" in await pg.inner_text("main"))
            check("no page errors", not errs, errs)
            await ctx.close()
        await br.close()
    ok = sum(RES); print(f"\n{ok}/{len(RES)}"); sys.exit(0 if ok == len(RES) else 1)
asyncio.run(main())

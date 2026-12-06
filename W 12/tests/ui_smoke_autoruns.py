"""Optional UI test (Playwright + Chromium, MOCKED api): Automation Run History page (Feature 6, Stage 6D).
Run: python tests/ui_smoke_autoruns.py  - proves the front end only, not the live bot. Server rules are covered by test_automation_live."""
import asyncio, json, os, sys
from urllib.parse import urlparse, parse_qs
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_fx_harness as h
from playwright.async_api import async_playwright
RES = []
def check(name, cond, extra=""):
    RES.append(bool(cond)); print(("  ok   " if cond else "  FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
XSS = '<img src=x onerror="window.__xss=1">'
RULES = [{"id": 1, "name": "Welcome", "enabled": True, "consecutive_failures": 0, "disabled_reason": None},
         {"id": 2, "name": "Broken " + XSS, "enabled": False, "consecutive_failures": 5, "disabled_reason": "Turned itself off after 5 failures in a row. Last problem: the bot can't send messages in #news."},
         {"id": 3, "name": "Flaky", "enabled": True, "consecutive_failures": 2, "disabled_reason": None}]
def mkruns(n):
    out = []
    for i in range(n):
        st = ["ok", "failed", "rate_limited"][i % 3]
        out.append({"id": 1000 - i, "automation_id": [1, 2, 3, 99][i % 4], "user_id": "200" if i % 2 == 0 else "777", "trigger": "member_joined", "status": st,
                    "detail": ("Bad " + XSS) if st == "failed" else "add_role", "created_at": 1700000000 + i})
    return out
ALL = mkruns(60)
MODE = {"caps": [], "fail": None, "bad": False, "empty": False, "calls": []}
GUILD = {"id": "1", "name": "Zyn HQ", "icon": None, "members": 10, "staff_only": True, "tier": "moderator", "self_service": True}
orig = h.body_for
def body(path):
    if path.split("?")[0].endswith("/mod/me"): return {"tier": "moderator", "tier_label": "Moderator", "user_id": "7", "caps": MODE["caps"]}
    if path == "/api/session": return {"user": h.USERS["7"], "guilds": [GUILD], "invite": "#", "music_admin": False}
    if "/mod/automations/runs" in path:
        MODE["calls"].append(path + "?" + h.LAST["query"])
        if MODE["fail"] == "get": return (500, {"error": "History unavailable."})
        if MODE["bad"]: return {}
        q = parse_qs(h.LAST["query"]); page = int(q.get("page", ["1"])[0])
        items = [] if MODE["empty"] else [r for r in ALL if (not q.get("rule") or str(r["automation_id"]) == q["rule"][0]) and (not q.get("status") or r["status"] == q["status"][0])]
        return {"items": items[(page - 1) * 25: page * 25], "total": len(items), "page": page, "page_size": 25, "names": {"200": "Alice " + XSS}, "rules": RULES,
                "counts_24h": {"ok": 4, "failed": 2, "rate_limited": 1}, "auto_disable_after": 5}
    return orig(path)
h.body_for = body
async def go(pg, hash_, sel):
    for attempt in (1, 2):
        await pg.goto("http://app.test/" + hash_); await pg.reload()
        await pg.goto("http://app.test/" + hash_); await pg.reload()
        try: await pg.wait_for_selector(sel, timeout=8000); break
        except Exception:
            if attempt == 2: raise
    await pg.wait_for_timeout(400)
txt = lambda pg, sel: pg.inner_text(sel)
async def main():
    async with async_playwright() as p:
        br = await p.chromium.launch()
        for w, hh in ((1440, 900), (768, 900), (390, 800)):
            ctx = await br.new_context(viewport={"width": w, "height": hh}); pg = await ctx.new_page(); errs = []
            pg.on("pageerror", lambda e: errs.append(str(e))); await h.install(pg)
            print(f"== {w}px")
            MODE.update(caps=["automations.view"], fail=None, bad=False, empty=False, calls=[])
            await go(pg, "#/1/automation-runs", "#ar-table")
            nav = await pg.evaluate("[...document.querySelectorAll('nav a, nav button')].map(x=>x.textContent.trim())")
            check("sidebar lists Run History next to Automations (Automation group)", "Run History" in nav and "Automations" in nav, str(nav)[:200])
            check("first page: 25 rows, 'Page 1 of 3 · 60 runs'", await pg.evaluate("document.querySelectorAll('#ar-table tbody tr').length") == 25 and "Page 1 of 3" in await txt(pg, "#ar-page") and "60 runs" in await txt(pg, "#ar-page"))
            cn = " ".join((await txt(pg, "#ar-counts")).split())
            check("24 h counts shown", all(x in cn for x in ("Done 4", "Failed 2", "Skipped (limit) 1")), cn)
            att = await txt(pg, "#ar-attention")
            check("Needs attention lists the auto-disabled rule with its reason and the failing one with its count; healthy rule is absent",
                  "Turned itself off after 5 failures" in att and "5 failed runs in a row" in att and "2 failed runs in a row" in att and "turns itself off after 5" in att and "Welcome" not in att, att)
            check("rule names, member names, results and a deleted automation are readable", "Flaky" in await txt(pg, "#ar-table") and "a deleted automation" in await txt(pg, "#ar-table") and "Member 777" in await txt(pg, "#ar-table")
                  and "failed" in (await txt(pg, "#ar-table")).lower() and "skipped (limit)" in (await txt(pg, "#ar-table")).lower() and "done" in (await txt(pg, "#ar-table")).lower() and "joined" in (await txt(pg, "#ar-table")).lower())
            check("HTML in rule, member and detail text is inert", await pg.evaluate("window.__xss === undefined && !document.querySelector('main img')"))
            check("no horizontal scroll", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            MODE["calls"].clear(); await pg.click("#ar-next"); await pg.wait_for_selector("#ar-page:has-text('Page 2')")
            check("Next requests page 2; Previous works", "page=2" in MODE["calls"][-1] and not await pg.evaluate("document.getElementById('ar-prev').disabled")); await pg.click("#ar-prev"); await pg.wait_for_selector("#ar-page:has-text('Page 1')")
            await pg.click("#ar-next"); await pg.wait_for_selector("#ar-page:has-text('Page 2')"); await pg.click("#ar-next"); await pg.wait_for_selector("#ar-page:has-text('Page 3')")
            check("last page: Next disabled, 10 rows", await pg.evaluate("document.getElementById('ar-next').disabled") and await pg.evaluate("document.querySelectorAll('#ar-table tbody tr').length") == 10)
            await pg.select_option("#ar-status", "failed"); await pg.wait_for_selector("#ar-page:has-text('Page 1')")
            check("status filter is sent, page resets to 1, only Failed rows", "status=failed" in MODE["calls"][-1] and "page=1" in MODE["calls"][-1]
                  and await pg.evaluate("[...document.querySelectorAll('#ar-table tbody tr td:nth-child(5)')].every(x=>x.textContent.trim().toLowerCase()==='failed')"))
            await pg.select_option("#ar-rule", "2"); await pg.wait_for_selector("#ar-table")
            check("rule filter is sent together with the status", "rule=2" in MODE["calls"][-1] and "status=failed" in MODE["calls"][-1])
            check("filter selections survive the redraw", await pg.evaluate("document.getElementById('ar-rule').value") == "2" and await pg.evaluate("document.getElementById('ar-status').value") == "failed")
            n = len(MODE["calls"]); await pg.click("#ar-refresh"); await pg.wait_for_timeout(500)
            check("Refresh reloads with the same filters", len(MODE["calls"]) == n + 1 and "rule=2" in MODE["calls"][-1])
            MODE["empty"] = True; await pg.select_option("#ar-rule", "3"); await pg.select_option("#ar-status", "ok"); await pg.wait_for_timeout(600); MODE["empty"] = False
            check("a filter with no match shows the empty state", await pg.evaluate("!!document.getElementById('ar-none')") and "Nothing matches" in await txt(pg, "#ar-none"))
            check("write requests: none (read-only page)", len(h.PATCHES) == 0 or all(x[0] == "GET" for x in h.PATCHES))
            MODE["empty"] = True; await go(pg, "#/1/automation-runs", "#ar-none")
            check("no runs at all: friendly empty state, no table", "No automation has run yet" in await txt(pg, "#ar-none") and await pg.evaluate("!document.getElementById('ar-table')"))
            MODE.update(empty=False, caps=["roles.view"], calls=[]); await go(pg, "#/1/automation-runs", ".tablewrap")
            check("without automations.view: 'No access', no run data requested", "No access" in await txt(pg, "main") and MODE["calls"] == [], str(MODE["calls"]))
            MODE.update(caps=["automations.view"], fail="get"); await go(pg, "#/1/automation-runs", ".tablewrap")
            check("API error on load: clear message, no crash", "History unavailable" in await txt(pg, "main"))
            MODE.update(fail=None, bad=True); await go(pg, "#/1/automation-runs", ".tablewrap")
            check("malformed answer: clear message, no crash", "unexpected" in (await txt(pg, "main")).lower()); MODE["bad"] = False
            check("no page errors", not errs, str(errs))
            await ctx.close()
        await br.close()
    print(f"\n{sum(RES)}/{len(RES)}"); sys.exit(0 if all(RES) else 1)
asyncio.run(main())

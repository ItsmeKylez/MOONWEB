"""Optional UI test (Playwright + Chromium, MOCKED api): import of old join history (Member Intelligence page).
Run: python tests/ui_smoke_joinimport.py [screenshot_dir]  - proves the front end only, not the live bot."""
import asyncio, os, sys, time, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_fx_harness as h
from playwright.async_api import async_playwright
OUT = sys.argv[1] if len(sys.argv) > 1 else None
NOW = int(time.time()); RES = []
def check(name, cond, extra=""):
    RES.append(bool(cond)); print(("  ok   " if cond else "  FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
XSS = '<img src=x onerror="window.__xss=1">'
ST = {"cap": True, "importable": 5, "limit": False}
def preview():
    n = ST["importable"]
    items = [{"user_id": str(200 + i), "joined_at": NOW - i * 86400, "code": XSS if i == 0 else f"code{i}", "inviter_id": "300" if i % 2 == 0 else None,
              "confidence": ["likely", "ambiguous", "unknown"][i % 3]} for i in range(n)]
    return {"scanned": 120, "found": n + 2, "importable": n, "skipped_existing": 1, "skipped_duplicate": 1, "by_confidence": {"likely": 2, "ambiguous": 2, "unknown": 1} if n else {"likely": 0, "ambiguous": 0, "unknown": 0},
            "reached_limit": ST["limit"], "oldest": NOW - 5 * 86400, "newest": NOW, "channel": {"id": "10", "name": "general"}, "limit": 5000,
            "sample": items[:50], "sample_size": min(n, 50)}
orig = h.body_for
def body(path):
    if path == "/api/session":
        return {"user": h.USERS["7"], "guilds": [{"id": "1", "name": "Zyn HQ", "icon": None, "members": 321}], "invite": "#", "music_admin": False}
    if path.endswith("/mod/me"): return {"tier": "admin", "tier_label": "Administrator", "user_id": "7", "caps": ["members.view"] + (["members.import"] if ST["cap"] else [])}
    if path.endswith("/mod/members"): return {"total": 0, "page": 1, "page_size": 25, "items": [], "users": {}}
    if path.endswith("/joinimport/preview"): return preview()
    if path.endswith("/joinimport/run"): return {"ok": True, "imported": ST["importable"], "scanned": 120, "by_confidence": {}}
    return orig(path)
h.body_for = body
def posts(reqs, n0, part): return [r for r in reqs[n0:] if r[0] == "POST" and part in r[1]]
async def main():
    async with async_playwright() as p:
        br = await p.chromium.launch()
        for w, hh in ((1440, 900), (768, 900), (390, 800)):
            ctx = await br.new_context(viewport={"width": w, "height": hh}); pg = await ctx.new_page(); errs = []; reqs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.on("request", lambda r: reqs.append((r.method, r.url, r.post_data)) if "/api/" in r.url else None)
            await h.install(pg)
            print(f"== {w}px"); ST.update(cap=True, importable=5, limit=False)
            await pg.goto("http://app.test/#/1/mod-members"); await pg.wait_for_selector("#ji"); await pg.wait_for_timeout(300)
            t = await pg.inner_text("#ji")
            check("panel shown for admin, honest wording (Likely, never Exact)", "Import old join history" in t and "Likely" in t and "never" in t.lower())
            check("channel picker lists the text channels", await pg.evaluate("[...document.querySelectorAll('#ji [name=ji-chan] option')].length") >= 2)
            check("nothing runs on its own (no scan/import request on load)", not posts(reqs, 0, "joinimport"))
            check("no horizontal scroll", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            if OUT: await pg.screenshot(path=os.path.join(OUT, f"joinimport_{w}.png"), full_page=True)
            n0 = len(reqs)
            await pg.click("#ji-scan"); await pg.wait_for_timeout(300)
            check("scan without a channel sends nothing", not posts(reqs, n0, "joinimport"))
            await pg.select_option("#ji [name=ji-chan]", "10"); await pg.click("#ji-scan"); await pg.wait_for_selector("#ji-run")
            p_ = posts(reqs, n0, "/joinimport/preview")
            check("preview body = channel + limit", len(p_) == 1 and json.loads(p_[0][2]) == {"channel_id": "10", "limit": 5000}, p_)
            t = await pg.inner_text("#ji-out")
            check("summary: scanned, found, new, skipped", "120" in t and "#general" in t and "5 new to import" in t and "1 already recorded" in t and "1 duplicates" in t, t[:200])
            check("breakdown by confidence", "2 with a named invite" in t and "2 not conclusive" in t and "1 with no invite named" in t)
            check("table rows + confidence pills", await pg.evaluate("document.querySelectorAll('#ji-out tbody tr').length") == 5 and "Likely" in t and "Ambiguous" in t)
            check("HTML in imported data is inert", await pg.evaluate("window.__xss === undefined && !document.querySelector('#ji-out img')"))
            check("import button labelled with the count", (await pg.inner_text("#ji-run")).strip() == "Import 5 joins")
            check("scan alone wrote nothing", not posts(reqs, n0, "/joinimport/run"))
            check("no horizontal scroll with results", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            if OUT: await pg.screenshot(path=os.path.join(OUT, f"joinimport_result_{w}.png"), full_page=True)
            await pg.click("#ji-out [data-open]"); await pg.wait_for_timeout(300)
            check("member ID opens that profile", pg.url.endswith("/mod-members/200"), pg.url)
            await pg.goto("http://app.test/#/1/mod-members"); await pg.reload(); await pg.wait_for_selector("#ji")
            await pg.select_option("#ji [name=ji-chan]", "10"); await pg.click("#ji-scan"); await pg.wait_for_selector("#ji-run")
            await pg.select_option("#ji [name=ji-limit]", "1000"); await pg.wait_for_timeout(200)
            check("changing channel/scan size clears the preview (must scan again)", await pg.evaluate("!document.getElementById('ji-run') && document.getElementById('ji-out').innerHTML === ''"))
            await pg.click("#ji-scan"); await pg.wait_for_selector("#ji-run")
            check("limit sent", json.loads(posts(reqs, 0, "/joinimport/preview")[-1][2])["limit"] == 1000)
            n0 = len(reqs)
            await pg.click("#ji-run"); await pg.wait_for_selector(".dialog")
            d = await pg.inner_text(".dialog")
            check("confirm dialog explains it (audit, existing records untouched)", "Import 5 joins?" in d and "audit" in d.lower() and "not changed" in d)
            await pg.keyboard.press("Escape"); await pg.wait_for_timeout(300)
            check("cancel sends nothing", not posts(reqs, n0, "/joinimport/run") and await pg.evaluate("!document.querySelector('.dialog')"))
            await pg.click("#ji-run"); await pg.wait_for_selector(".dialog"); await pg.click(".dialog .btn.primary, .dialog [data-r='1']"); await pg.wait_for_timeout(600)
            r_ = posts(reqs, n0, "/joinimport/run")
            check("run body: channel, limit, confirm, confirm_count", len(r_) == 1 and json.loads(r_[0][2]) == {"channel_id": "10", "limit": 1000, "confirm": True, "confirm_count": 5}, r_)
            check("success message, import button gone", "Imported 5 joins" in await pg.inner_text("#ji-out") and await pg.evaluate("!document.getElementById('ji-run')"))
            print("-- other states")
            ST.update(importable=0)
            await pg.reload(); await pg.wait_for_selector("#ji"); await pg.select_option("#ji [name=ji-chan]", "10"); await pg.click("#ji-scan"); await pg.wait_for_selector("#ji-out .rows")
            check("nothing new: says so, no import button", "Nothing new to import" in await pg.inner_text("#ji-out") and await pg.evaluate("!document.getElementById('ji-run')"))
            ST.update(importable=60, limit=True)
            await pg.reload(); await pg.wait_for_selector("#ji"); await pg.select_option("#ji [name=ji-chan]", "10"); await pg.click("#ji-scan"); await pg.wait_for_selector("#ji-run")
            t = await pg.inner_text("#ji-out")
            check("scan limit reached is warned", "Stopped at the scan limit" in t)
            check("sample capped at 50 and says so", await pg.evaluate("document.querySelectorAll('#ji-out tbody tr').length") == 50 and "first 50 of 60" in t)
            ST.update(cap=False, importable=5, limit=False)
            await pg.reload(); await pg.wait_for_selector("main table, main .empty"); await pg.wait_for_timeout(500)
            check("without the capability the panel is absent", await pg.evaluate("!document.getElementById('ji')"))
            check("no page errors", not errs, errs)
            await ctx.close()
        await br.close()
    ok = sum(RES); print(f"\n{ok}/{len(RES)}"); sys.exit(0 if ok == len(RES) else 1)
asyncio.run(main())

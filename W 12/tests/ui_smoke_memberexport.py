"""UI test (Playwright + Chromium, MOCKED api): Member Management 4D-b - "Download CSV" on the Member Intelligence page.
Run: python tests/ui_smoke_memberexport.py   - proves the front end only (mocked answers), not the real server."""
import asyncio, os, sys, time, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_fx_harness as h
from playwright.async_api import async_playwright
NOW = int(time.time()); DAY = 86400; RES = []
def check(name, cond, extra=""):
    RES.append(bool(cond)); print(("  ok   " if cond else "  FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
MODE = {"caps": [], "export": "ok"}
CSV = "﻿user_id,username,display_name,joined_at,account_created,roles,default_avatar,verified\r\n1100000000000000002,carol,carol,2026-12-04T00:00:00Z,2024-01-01T00:00:00Z,,yes,no\r\n"
SEARCH = {"total": 1, "page": 1, "page_size": 25, "filter": "all", "q": "", "users": {}, "items": [
    {"id": "1100000000000000002", "name": "carol", "username": "carol", "avatar": None, "bot": False, "known": True, "in_server": True, "joined_at": NOW - 2 * DAY,
     "created_at": NOW - 900 * DAY, "cases": 0, "last_case_at": None, "active_punishment": False, "left_at": None}]}
orig = h.body_for
def body(path):
    if path == "/api/session": return {"user": h.USERS["7"], "guilds": [{"id": "1", "name": "Zyn HQ", "icon": None, "members": 5, "staff_only": True, "tier": "admin"}], "invite": "#", "music_admin": False}
    if path.endswith("/mod/me"): return {"tier": "admin", "tier_label": "Administrator", "user_id": "7", "caps": MODE["caps"]}
    if path.endswith("/mod/members"): return SEARCH
    return orig(path)
h.body_for = body
async def newpage(br, w, hh):
    ctx = await br.new_context(viewport={"width": w, "height": hh}, accept_downloads=True); pg = await ctx.new_page(); errs, calls = [], []
    pg.on("pageerror", lambda e: errs.append(str(e))); await h.install(pg)
    async def exp(route):
        r = route.request; calls.append((r.method, r.url, r.headers.get("x-requested-with")))
        if MODE["export"] == "fail": return await route.fulfill(status=403, content_type="application/json", body=json.dumps({"error": "You can't export member lists."}))
        hd = {"Content-Disposition": 'attachment; filename="members-x.csv"', "Access-Control-Expose-Headers": "X-Export-Truncated"}
        if MODE["export"] == "trunc": hd["X-Export-Truncated"] = "1"
        await route.fulfill(status=200, content_type="text/csv; charset=utf-8", body=CSV, headers=hd)
    await pg.route("**/api/guilds/1/mod/members/export*", exp)
    return ctx, pg, errs, calls
async def go(pg, sel):
    for attempt in (1, 2):
        await pg.goto("http://app.test/#/1/mod-members"); await pg.reload()
        try: await pg.wait_for_selector(sel, timeout=8000); break
        except Exception:
            if attempt == 2: raise
    await pg.wait_for_timeout(500)
async def main():
    async with async_playwright() as p:
        br = await p.chromium.launch()
        for w, hh in ((1440, 900), (768, 900), (390, 800)):
            print(f"== {w}px")
            MODE.update(caps=["members.export"], export="ok"); ctx, pg, errs, calls = await newpage(br, w, hh)
            await go(pg, "#mi-export")
            hint = lambda: pg.inner_text("#mi-export-hint")
            dis = lambda: pg.evaluate("document.getElementById('mi-export').disabled")
            check("admin sees the button; on 'Everyone' it is disabled and the hint says what to choose", await dis() and "Choose a list" in await hint())
            for f, want in (("no_roles", False), ("unverified", False), ("in_server", False), ("recent", False), ("new_accounts", False), ("no_avatar", False),
                            ("left", True), ("punished", True), ("multiple_cases", True), ("invited_by", True), ("all", True)):
                await pg.select_option("select[name=filter]", f); await pg.wait_for_timeout(120)
                check(f"filter {f}: button {'disabled' if want else 'enabled'}", await dis() == want)
            await pg.select_option("select[name=filter]", "no_roles"); await pg.wait_for_timeout(300)
            check("exportable list: hint explains bots and search text", "bots excluded" in await hint())
            n0 = len(calls)
            async with pg.expect_download() as dl: await pg.click("#mi-export")
            d = await dl.value; txt = open(await d.path(), encoding="utf-8", newline="").read()
            check("download named members-<filter>.csv with the server's CSV", d.suggested_filename == "members-no_roles.csv" and txt == CSV, (d.suggested_filename, txt[:40]))
            await pg.wait_for_timeout(300)
            c = calls[n0:]
            check("ONE GET with filter=no_roles, no search text, and the dashboard header", len(c) == 1 and c[0][0] == "GET" and c[0][1].endswith("/mod/members/export?filter=no_roles") and c[0][2] == "zyn-dashboard", c)
            check("toast says it was downloaded; the button is usable again", "downloaded" in (await pg.inner_text("body")).lower() and not await dis())
            check("no write request was sent by the page", not [x for x in h.PATCHES if "export" in x[1]])
            MODE["export"] = "trunc"; n0 = len(calls)
            async with pg.expect_download() as dl: await pg.click("#mi-export")
            await dl.value; await pg.wait_for_timeout(400)
            check("truncated export: toast says the newest 20,000 were downloaded", "20,000" in await pg.inner_text("body"))
            MODE["export"] = "fail"; n0 = len(calls)
            await pg.click("#mi-export"); await pg.wait_for_timeout(600)
            check("server refusal: its message is shown, nothing downloaded, button usable again", "can't export" in (await pg.inner_text("body")) and not await dis())
            check("no horizontal scroll", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            check("no page errors (admin)", not errs, str(errs)); await ctx.close()
            # no capability
            MODE.update(caps=["members.import"], export="ok"); ctx, pg, errs, calls = await newpage(br, w, hh)
            await go(pg, "#tb")
            check("without members.export: no button, no hint, no export request", await pg.evaluate("!document.getElementById('mi-export') && !document.getElementById('mi-export-hint')") and not calls)
            check("no page errors (no cap)", not errs, str(errs)); await ctx.close()
        await br.close()
    print(f"\n{sum(RES)}/{len(RES)}"); sys.exit(0 if all(RES) else 1)
asyncio.run(main())

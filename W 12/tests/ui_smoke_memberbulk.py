"""UI test (Playwright + Chromium, MOCKED api): Member Management 4E - select members on Member Intelligence, hand the ids to Moderation Actions.
Run: python tests/ui_smoke_memberbulk.py   - proves the front end only (mocked answers), not the real server."""
import asyncio, os, sys, time, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_fx_harness as h
from playwright.async_api import async_playwright
NOW = int(time.time()); DAY = 86400; RES = []
def check(name, cond, extra=""):
    RES.append(bool(cond)); print(("  ok   " if cond else "  FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
MODE = {"caps": [], "bulk": True, "n": 30}
XSS = '<img src=x onerror="window.__xss=1">'
def mk(i, **k):
    d = {"id": str(1100000000000000100 + i), "name": f"user{i}", "username": f"user{i}", "avatar": None, "bot": False, "known": True, "in_server": True, "joined_at": NOW - DAY,
         "created_at": NOW - 900 * DAY, "cases": 0, "last_case_at": None, "active_punishment": False, "left_at": None}; d.update(k); return d
def search():
    items = [mk(i) for i in range(MODE["n"])]
    items[0]["name"] = XSS + "Alice"
    items.append(mk(900, name="robot", bot=True)); items.append(mk(901, name="gone", in_server=False, left_at=NOW - DAY))
    return {"total": len(items), "page": 1, "page_size": 100, "filter": "all", "q": "", "users": {}, "items": items}
G = lambda key, label, group, **k: {"key": key, "label": label, "group": group, "cap": "actions.low", "help": f"Help for {label}.", "reason": "required",
                                    "duration": "none", "params": [], "bulk": True, "member_required": True, "danger": False, "max_duration": 2419200, **k}
ALL = [G("warn", "Warn", "Warnings"), G("kick", "Kick", "Removal", danger=True)]
def catalog():
    return {"actions": ALL, "bulk": MODE["bulk"], "max_targets": 25, "roles": [], "quarantine_role": None, "dm_default": False, "bot_perms": {"kick_members": True}}
orig = h.body_for
def body(path):
    if path == "/api/session": return {"user": h.USERS["7"], "guilds": [{"id": "1", "name": "Zyn HQ", "icon": None, "members": 5, "staff_only": True, "tier": "senior"}], "invite": "#", "music_admin": False}
    if path.endswith("/mod/me"): return {"tier": "senior", "tier_label": "Senior", "user_id": "7", "caps": MODE["caps"]}
    if path.endswith("/mod/members"): return search()
    if path.endswith("/mod/actions"): return catalog()
    return orig(path)
h.body_for = body
async def newpage(br, w, hh):
    ctx = await br.new_context(viewport={"width": w, "height": hh}); pg = await ctx.new_page(); errs = []
    pg.on("pageerror", lambda e: errs.append(str(e))); await h.install(pg); return ctx, pg, errs
async def go(pg, hash_, sel):
    for attempt in (1, 2):
        await pg.goto("http://app.test/" + hash_); await pg.reload()
        try: await pg.wait_for_selector(sel, timeout=8000); break
        except Exception:
            if attempt == 2: raise
    await pg.wait_for_timeout(500)
async def main():
    async with async_playwright() as p:
        br = await p.chromium.launch()
        for w, hh in ((1440, 900), (768, 900), (390, 800)):
            print(f"== {w}px")
            MODE.update(caps=["actions.low", "actions.high"], bulk=True, n=30); ctx, pg, errs = await newpage(br, w, hh)
            await go(pg, "#/1/mod-members", "#mb-toggle")
            vis = lambda sel: pg.evaluate(f"(() => {{ const e = document.querySelector('{sel}'); return !!e && e.getClientRects().length > 0; }})()")
            check("with actions.high: 'Select members' button exists; checkboxes and bar hidden by default", await vis("#mb-toggle") and not await vis(".mb-cb") and not await vis("#mb-bar"))
            check("only people in the server, never bots, get a checkbox", await pg.locator(".mb-cb").count() == 30)
            await pg.click("#mb-toggle"); await pg.wait_for_timeout(150)
            check("select mode on: checkboxes + bar visible, 0 selected, link disabled", await vis(".mb-cb") and await vis("#mb-bar") and await pg.inner_text("#mb-count") == "0" and await pg.get_attribute("#mb-go", "aria-disabled") == "true")
            await pg.locator(".mb-cb").nth(0).check(); await pg.locator(".mb-cb").nth(1).check()
            href = await pg.get_attribute("#mb-go", "href")
            check("2 selected: count and link carry exactly those two ids", await pg.inner_text("#mb-count") == "2" and href == "#/1/mod-actions?ids=1100000000000000100,1100000000000000101", href)
            check("hostile display name stayed text", not await pg.evaluate("window.__xss === 1"))
            await pg.locator(".mb-cb").nth(1).uncheck()
            check("unchecking removes it", await pg.inner_text("#mb-count") == "1")
            await pg.click("#mb-clear")
            check("Clear empties the selection and the boxes", await pg.inner_text("#mb-count") == "0" and await pg.locator(".mb-cb:checked").count() == 0)
            for i in range(26): await pg.locator(".mb-cb").nth(i).click()
            check("cap: 26th tick refused, 25 stay selected, a message is shown", await pg.inner_text("#mb-count") == "25" and not await pg.locator(".mb-cb").nth(25).is_checked() and "At most 25" in await pg.inner_text("body"))
            check("no horizontal scroll", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            posts0 = len(h.PATCHES)
            await pg.click("#mb-clear"); await pg.locator(".mb-cb").nth(2).check(); await pg.locator(".mb-cb").nth(3).check()
            await pg.click("#mb-go"); await pg.wait_for_selector("#ma-chips .ma-chip", timeout=8000); await pg.wait_for_timeout(300)
            chips = await pg.locator("#ma-chips .ma-chip").count()
            txt = await pg.inner_text("#ma-chips")
            check("Moderation Actions opens with the two members pre-filled (names from the page)", chips == 2 and "user2" in txt and "user3" in txt, txt)
            check("nothing was sent by the page (no preview, no execute)", len(h.PATCHES) == posts0 and await pg.locator("#ma-out").is_hidden())
            check("no page errors (bulk)", not errs, str(errs)); await ctx.close()
            # hash hygiene: bad ids dropped, duplicates dropped, cap 25
            ctx, pg, errs = await newpage(br, w, hh)
            ids = ",".join(["abc", "12", "1100000000000000100", "1100000000000000100", "1100000000000000101"] + [str(1100000000000000200 + i) for i in range(40)])
            await go(pg, f"#/1/mod-actions?ids={ids}", "#ma-chips .ma-chip")
            n = await pg.locator("#ma-chips .ma-chip").count()
            check("junk and duplicate ids dropped, at most 25 chips", n == 25, n)
            check("no page errors (hash)", not errs, str(errs)); await ctx.close()
            # staff level that cannot do bulk
            MODE.update(bulk=False); ctx, pg, errs = await newpage(br, w, hh)
            await go(pg, "#/1/mod-actions?ids=1100000000000000100,1100000000000000101", "#maf")
            await pg.wait_for_timeout(500)
            check("no-bulk level: nobody is added, message says one at a time", await pg.locator("#ma-chips .ma-chip").count() == 0 and "one member at a time" in await pg.inner_text("body"))
            await ctx.close()
            # no actions.high
            MODE.update(caps=["actions.low"], bulk=True); ctx, pg, errs = await newpage(br, w, hh)
            await go(pg, "#/1/mod-members", "#tb"); await pg.wait_for_timeout(400)
            check("without actions.high: no toggle, no bar, no checkboxes visible", await pg.evaluate("!document.getElementById('mb-toggle') && !document.getElementById('mb-bar')") and not await vis(".mb-cb"))
            check("no page errors (no cap)", not errs, str(errs)); await ctx.close()
        await br.close()
    print(f"\n{sum(RES)}/{len(RES)}"); sys.exit(0 if all(RES) else 1)
asyncio.run(main())

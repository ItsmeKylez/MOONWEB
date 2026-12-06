"""UI test (Playwright + Chromium, MOCKED api): Member Management 4C - member checklist page `ss-onboarding` + staff card "Members still onboarding".
Run: python tests/ui_smoke_onboardprogress.py   - proves the front end only (mocked answers), not the real server or Discord."""
import asyncio, os, sys, time, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_fx_harness as h
from playwright.async_api import async_playwright
NOW = int(time.time()); RES = []
def check(name, cond, extra=""):
    RES.append(bool(cond)); print(("  ok   " if cond else "  FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
XSS = '<img src=x onerror="window.__xss=1">'
MODE = {"kind": "member", "caps": [], "me": "partial", "prog": "ok", "verif": True, "total": 60}
GUILD = {"member": {"id": "1", "name": "Zyn HQ", "icon": None, "members": 10, "staff_only": True, "member_only": True, "self_service": True},
         "staff": {"id": "1", "name": "Zyn HQ", "icon": None, "members": 10, "staff_only": True, "tier": "admin", "self_service": True}}
STEPS = [{"key": "joined", "label": "Joined the server", "done": True, "detail": None},
         {"key": "join_roles", "label": "Received the welcome roles " + XSS, "done": False, "detail": "Still missing: Newbie " + XSS},
         {"key": "verification", "label": "Verified", "done": False, "detail": "Pass verification to get VIP."},
         {"key": "after_verification", "label": "Roles after verification", "done": False, "detail": "Happens after you verify."}]
def me_view():
    k = MODE["me"]
    if k == "bad": return {"x": 1}
    if k == "fail": return (500, {"error": "Checklist unavailable."})
    if k == "off": return {"configured": False, "steps": STEPS[:1], "done": 1, "total": 1, "complete": True, "joined_at": NOW, "verification_configured": False}
    if k == "complete": return {"configured": True, "steps": [dict(s, done=True, detail=None) for s in STEPS], "done": 4, "total": 4, "complete": True, "joined_at": NOW, "verification_configured": True}
    return {"configured": True, "steps": STEPS, "done": 1, "total": 4, "complete": False, "joined_at": NOW, "verification_configured": True}
def prog_view():
    q = dict(x.split("=") for x in h.LAST["query"].split("&") if "=" in x)
    flt, page = q.get("filter", "incomplete"), int(q.get("page", "1"))
    if MODE["prog"] == "fail": return (500, {"error": "Progress unavailable."})
    if MODE["prog"] == "bad": return {"nope": 1}
    if MODE["prog"] == "off": return {"filter": flt, "page": 1, "page_size": 25, "configured": False, "verification_configured": False, "counts": {"members": 3, "verified": None, "not_verified": None, "not_verified_24h": None, "incomplete": 0}, "total": 0, "items": []}
    total = MODE["total"] if MODE["prog"] != "empty" else 0
    n = max(0, min(25, total - (page - 1) * 25))
    items = [{"id": str(1000 + (page - 1) * 25 + i), "name": f"user{(page - 1) * 25 + i}", "display_name": (XSS if (page, i) == (1, 0) else f"User {(page - 1) * 25 + i}"), "joined_at": NOW - 3600 * (i + 1),
              "missing": [{"key": "verification", "label": "Verified" + (XSS if i == 0 else "")}]} for i in range(n)]
    return {"filter": flt, "page": page, "page_size": 25, "configured": True, "verification_configured": MODE["verif"],
            "counts": {"members": 100, "verified": 40 if MODE["verif"] else None, "not_verified": 60 if MODE["verif"] else None, "not_verified_24h": 7 if MODE["verif"] else None, "incomplete": total}, "total": total, "items": items}
orig = h.body_for
def body(path):
    if path == "/api/session": return {"user": h.USERS["7"], "guilds": [GUILD[MODE["kind"]]], "invite": "#", "music_admin": False}
    if path.endswith("/me/onboarding"): return me_view()
    if path.endswith("/me/profile"): return {"id": "7", "name": "alice", "display_name": "alice", "avatar": None, "joined_at": NOW, "created_at": NOW, "roles": [], "levels": {"enabled": False}, "open_requests": 0, "max_open_requests": 3, "prefs": {"dm_updates": True}}
    if path.endswith("/mod/me"): return {"tier": "admin", "tier_label": "Administrator", "user_id": "7", "caps": MODE["caps"]}
    if path.endswith("/mod/onboarding/progress"): return prog_view()
    if path.endswith("/mod/onboarding"):
        return {"join_roles": [], "verified_add": [], "verified_remove": [], "verification": {"configured": True, "role_id": "27", "role_name": "VIP", "captcha": False, "published": True},
                "limits": {"per_list": 5}, "can": {"manage": "onboarding.manage" in MODE["caps"]}, "picker": [{"id": "20", "name": "Newbie", "problem_add": None, "problem_remove": None}] if "onboarding.manage" in MODE["caps"] else None} | ({} if "onboarding.manage" in MODE["caps"] else {"picker": None})
    return orig(path)
h.body_for = body
async def go(pg, hash_, sel):
    for attempt in (1, 2):
        await pg.goto("http://app.test/" + hash_); await pg.reload()
        try: await pg.wait_for_selector(sel, timeout=8000); break
        except Exception:
            if attempt == 2: print("  !! page did not render", hash_, (await pg.inner_text("body"))[:200]); raise
    await pg.wait_for_timeout(450)
async def newpage(br, w, hh):
    ctx = await br.new_context(viewport={"width": w, "height": hh}); pg = await ctx.new_page(); errs, reqs = [], []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.on("request", lambda r: reqs.append((r.method, r.url)) if "/api/" in r.url else None)
    await h.install(pg); return ctx, pg, errs, reqs
async def main():
    async with async_playwright() as p:
        br = await p.chromium.launch()
        for w, hh in ((1440, 900), (768, 900), (390, 800)):
            print(f"== {w}px member page")
            MODE.update(kind="member", me="partial"); ctx, pg, errs, reqs = await newpage(br, w, hh)
            await go(pg, "#/1/ss-onboarding", ".ss-step")
            nav = await pg.evaluate("[...document.querySelectorAll('nav a')].map(a=>a.textContent.trim())")
            check("member nav lists Getting Started; the page opens (no redirect to My Profile)", "Getting Started" in nav and (await pg.evaluate("location.hash")).endswith("/ss-onboarding"), nav)
            check("summary says 1 of 4 steps done, progressbar 25%", "1 of 4 steps done" in await pg.inner_text("#ssob-title") and await pg.get_attribute(".ss-ob-bar", "aria-valuenow") == "25")
            check("four steps in order with Done / To do", await pg.evaluate("[...document.querySelectorAll('.ss-step')].map(e=>e.dataset.step+':'+e.dataset.done).join()") == "joined:1,join_roles:0,verification:0,after_verification:0")
            check("detail text shown", "Pass verification to get VIP." in await pg.inner_text(".ss-step[data-step=verification]") and "Happens after you verify." in await pg.inner_text("main"))
            check("pills: Done once, To do three times", await pg.evaluate("[...document.querySelectorAll('#ssob-steps .pill')].map(e=>e.textContent.trim()).join()") == "Done,To do,To do,To do")
            check("HTML in labels/details is inert", await pg.evaluate("window.__xss === undefined && !document.querySelector('main img[src=x]')"))
            check("no horizontal scroll", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            n0 = len([r for r in reqs if r[1].endswith("/me/onboarding")])
            await pg.click("#ssob-refresh"); await pg.wait_for_timeout(500)
            check("'Check again' asks the server again", len([r for r in reqs if r[1].endswith("/me/onboarding")]) == n0 + 1)
            check("the page is read-only: no write request was sent", not [r for r in reqs if r[0] != "GET"])
            check("no request names a user id", not [r for r in reqs if "/me/onboarding" in r[1] and "?" in r[1]])
            MODE["me"] = "complete"; await go(pg, "#/1/ss-onboarding", ".ss-step")
            check("complete: 'You're all set', every step Done", "all set" in await pg.inner_text("#ssob-title") and await pg.evaluate("[...document.querySelectorAll('#ssob-steps .pill')].every(e=>e.textContent.trim()==='Done')") and await pg.get_attribute(".ss-ob-bar", "aria-valuenow") == "100")
            MODE["me"] = "off"; await go(pg, "#/1/ss-onboarding", "main .empty")
            check("not configured: explains there is nothing to do", "Nothing to complete" in await pg.inner_text("main") and await pg.evaluate("!document.querySelector('.ss-step')"))
            MODE["me"] = "fail"; await go(pg, "#/1/ss-onboarding", "main .empty")
            check("API error: clear message, no crash", "Checklist unavailable" in await pg.inner_text("main"))
            MODE["me"] = "bad"; await go(pg, "#/1/ss-onboarding", "main .empty")
            check("malformed answer: clear message, no crash", "unexpected" in (await pg.inner_text("main")).lower())
            check("no page errors (member)", not errs, str(errs)); await ctx.close()

            print(f"== {w}px staff card")
            MODE.update(kind="staff", caps=["onboarding.view", "onboarding.manage"], prog="ok", verif=True, total=60); ctx, pg, errs, reqs = await newpage(br, w, hh)
            await go(pg, "#/1/onboarding", "#ob-prog-table")
            st = await pg.inner_text("#ob-prog-stats")
            check("card shows the counts", all(x in st for x in ("100", "40", "60", "7")), st)
            check("first page: 25 rows, 'Page 1 of 3 · 60 members', Previous disabled, Next enabled", await pg.evaluate("document.querySelectorAll('#ob-prog-table tbody tr').length") == 25 and "Page 1 of 3" in await pg.inner_text("#ob-prog-page") and await pg.evaluate("document.getElementById('ob-prog-prev').disabled && !document.getElementById('ob-prog-next').disabled"))
            check("HTML in names / step labels is inert", await pg.evaluate("window.__xss === undefined && !document.querySelector('#ob-progress img')"))
            check("a row shows the open step", "Verified" in await pg.inner_text("#ob-prog-table tbody tr:nth-child(2)"))
            n0 = len(reqs); await pg.click("#ob-prog-next"); await pg.wait_for_timeout(500)
            check("Next asks for page 2 and shows its rows", any("page=2" in r[1] and "filter=incomplete" in r[1] for r in reqs[n0:]) and "Page 2 of 3" in await pg.inner_text("#ob-prog-page") and "user25" in await pg.inner_text("#ob-prog-table"))
            await pg.click("#ob-prog-next"); await pg.wait_for_timeout(400)
            check("last page: 10 rows, Next disabled", await pg.evaluate("document.querySelectorAll('#ob-prog-table tbody tr').length") == 10 and await pg.evaluate("document.getElementById('ob-prog-next').disabled"))
            n0 = len(reqs); await pg.select_option("#ob-prog-filter", "not_verified"); await pg.wait_for_timeout(500)
            check("changing the filter goes back to page 1 with the new filter", any("filter=not_verified" in r[1] and "page=1" in r[1] for r in reqs[n0:]) and "Page 1 of 3" in await pg.inner_text("#ob-prog-page"))
            check("the card sent no write request", not [r for r in reqs if r[0] != "GET"])
            check("no horizontal scroll", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            # save refetches the progress
            n0 = len(reqs); await pg.select_option("select[data-add=join_roles]", "20"); await pg.click("#ob-save"); await pg.wait_for_timeout(700)
            check("after saving the lists the card is refreshed from page 1", any("/mod/onboarding/progress" in r[1] for r in reqs[n0:]) and "Page 1 of" in await pg.inner_text("#ob-prog-page"))
            # no verification role -> filter option disabled
            MODE["verif"] = False; await go(pg, "#/1/onboarding", "#ob-prog-table")
            check("no verification role: 'Not verified yet' disabled, numbers shown as a dash", await pg.evaluate("document.querySelector('#ob-prog-filter option[value=not_verified]').disabled") and "—" in await pg.inner_text("#ob-prog-stats"))
            MODE["verif"] = True; MODE["prog"] = "empty"; await go(pg, "#/1/onboarding", "#ob-prog-none")
            check("empty list: 'Nobody has an open step.'", "Nobody has an open step" in await pg.inner_text("#ob-progress") and await pg.evaluate("document.getElementById('ob-prog-prev').disabled && document.getElementById('ob-prog-next').disabled"))
            MODE["prog"] = "off"; await go(pg, "#/1/onboarding", "#ob-prog-off")
            check("flow not configured: explains nothing to track", "Nothing to track" in await pg.inner_text("#ob-progress"))
            MODE["prog"] = "fail"; await go(pg, "#/1/onboarding", "#ob-prog-err")
            check("card error: shown inside the card, the role lists above still work", "Progress unavailable" in await pg.inner_text("#ob-prog-err") and await pg.evaluate("document.querySelectorAll('.ob-card[data-card]').length") == 3)
            MODE["prog"] = "ok"; await pg.click("#ob-prog-retry"); await pg.wait_for_selector("#ob-prog-table")
            check("Try again recovers", await pg.evaluate("!document.getElementById('ob-prog-err')"))
            MODE["prog"] = "bad"; await go(pg, "#/1/onboarding", "#ob-prog-err")
            check("malformed card answer: clear message", "unexpected" in (await pg.inner_text("#ob-prog-err")).lower())
            # moderator
            MODE.update(prog="ok", caps=["onboarding.view"]); await go(pg, "#/1/onboarding", "#ob-prog-table")
            check("moderator (view only) sees the card and no edit controls", await pg.evaluate("document.querySelectorAll('select[data-add], [data-rm], #ob-save').length") == 0)
            # no capability -> no progress request at all
            n0 = len(reqs); MODE.update(caps=["roles.view"]); await go(pg, "#/1/onboarding", ".tablewrap")
            check("without onboarding.view: No access and no progress request", "No access" in await pg.inner_text("main") and not [r for r in reqs[n0:] if "progress" in r[1]])
            check("no page errors (staff)", not errs, str(errs)); await ctx.close()
        await br.close()
    print(f"\n{sum(RES)}/{len(RES)}"); sys.exit(0 if all(RES) else 1)
asyncio.run(main())

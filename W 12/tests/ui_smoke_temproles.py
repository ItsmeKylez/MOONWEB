"""Optional UI test (Playwright + Chromium, MOCKED api): "Temporary roles" section on the Roles page (Feature 5, Stage 5E-b).
Run: python tests/ui_smoke_temproles.py  - proves the front end only, not the live bot. Server rules are covered by test_temproles_api."""
import asyncio, os, sys, re, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_fx_harness as h
from playwright.async_api import async_playwright
RES = []
def check(name, cond, extra=""):
    RES.append(bool(cond)); print(("  ok   " if cond else "  FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
XSS = '<img src=x onerror="window.__xss=1">'
NOW = int(time.time())
MODE = {"caps": ["roles.view", "actions.high"], "fail": False, "bad": False, "items": []}
def fresh(): return [
    {"id": 7, "user_id": "1100000000000000001", "role_id": "20", "member_name": "Alice " + XSS, "in_server": True, "role_name": "Gamer " + XSS, "expires_at": NOW + 7200, "created_by": "7", "created_at": NOW},
    {"id": 8, "user_id": "1100000000000000002", "role_id": "21", "member_name": None, "in_server": False, "role_name": None, "expires_at": NOW - 30, "created_by": "7", "created_at": NOW - 99}]
GUILD = {"id": "1", "name": "Zyn HQ", "icon": None, "members": 10, "staff_only": True, "tier": "senior", "self_service": True}
ROLES = [{"id": "20", "name": "Gamer", "colour": None, "position": 5, "members": 3, "default": False, "managed": False, "mentionable": False, "hoist": False, "dangerous": [], "tier": None,
          "uses": [], "panels": [], "open_requests": 0, "above_bot": False, "self_assign_blocked": None}]
orig = h.body_for
def body(path):
    if path == "/api/session": return {"user": h.USERS["7"], "guilds": [GUILD], "invite": "#", "music_admin": False}
    if path.endswith("/mod/me"): return {"tier": "senior", "tier_label": "Senior", "user_id": "7", "caps": MODE["caps"]}
    if path.endswith("/mod/roles"): return {"roles": ROLES, "risks": [], "summary": {"roles": 1, "members_known": 3, "members_complete": True, "risks": {"high": 0, "medium": 0, "low": 0}, "generated_at": NOW}}
    m = re.search(r"/mod/temp-roles/(\d+)/cancel$", path)
    if m:
        if MODE["fail"]: return (409, {"error": "Could not cancel."})
        MODE["items"] = [x for x in MODE["items"] if str(x["id"]) != m.group(1)]; return {"ok": True, "id": int(m.group(1))}
    if path.endswith("/mod/temp-roles"):
        if MODE["fail"] == "list": return (500, {"error": "Timers unavailable."})
        if MODE["bad"]: return {}
        return {"items": MODE["items"], "total": len(MODE["items"]), "generated_at": NOW}
    return orig(path)
h.body_for = body
async def go(pg, hash_, sel):
    for attempt in (1, 2):
        await pg.goto("http://app.test/" + hash_); await pg.reload()
        try: await pg.wait_for_selector(sel, timeout=8000); break
        except Exception:
            if attempt == 2: raise
    await pg.wait_for_timeout(400)
posts = lambda n0: [x for x in h.PATCHES[n0:] if x[0] == "POST"]
async def main():
    async with async_playwright() as p:
        br = await p.chromium.launch()
        for w, hh in ((1440, 900), (768, 900), (390, 800)):
            ctx = await br.new_context(viewport={"width": w, "height": hh}); pg = await ctx.new_page(); errs = []
            pg.on("pageerror", lambda e: errs.append(str(e))); await h.install(pg)
            print(f"== {w}px")
            MODE.update(caps=["roles.view", "actions.high"], fail=False, bad=False, items=fresh())
            await go(pg, "#/1/roles", "#rl-temp")
            t = await pg.inner_text("#rl-temp")
            check("section lists both timers", await pg.evaluate("document.querySelectorAll('.rl-trow').length") == 2 and "2 timers" in t, t[:200])
            check("member, role, time shown; deleted role and left member handled", "has Gamer" in t and "a deleted role" in t and "left the server" in t.lower() and "due now" in t, t)
            check("member name links to the member profile", await pg.evaluate("document.querySelector('.rl-trow a').getAttribute('href')") == "#/1/mod-members/1100000000000000001")
            check("HTML in names is inert", await pg.evaluate("window.__xss === undefined && !document.querySelector('#rl-temp img')"))
            check("no horizontal scroll", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            n0 = len(h.PATCHES)
            await pg.click('.rl-tcancel[data-tid="7"]'); await pg.wait_for_selector("[role=alertdialog]")
            check("confirmation first, nothing sent yet", "keeps" in await pg.inner_text("[role=alertdialog]") and not posts(n0))
            await pg.click("[role=alertdialog] [data-r='0']"); await pg.wait_for_timeout(250)
            check("dismissing the dialog sends nothing", not posts(n0) and await pg.evaluate("document.querySelectorAll('.rl-trow').length") == 2)
            await pg.click('.rl-tcancel[data-tid="7"]'); await pg.wait_for_selector("[role=alertdialog]"); await pg.click("[role=alertdialog] [data-r='1']"); await pg.wait_for_timeout(700)
            sent = posts(n0)
            check("confirming sends exactly one POST to the right timer", len(sent) == 1 and sent[0][1].endswith("/mod/temp-roles/7/cancel"), str(sent))
            check("list refreshes: that timer is gone, the other stays", await pg.evaluate("[...document.querySelectorAll('.rl-trow')].map(r=>r.dataset.tid).join(',')") == "8")
            # failure on cancel
            MODE["fail"] = True; n1 = len(h.PATCHES)
            await pg.click('.rl-tcancel[data-tid="8"]'); await pg.wait_for_selector("[role=alertdialog]"); await pg.click("[role=alertdialog] [data-r='1']"); await pg.wait_for_timeout(600)
            check("API error on cancel: row stays, error toast, no crash", await pg.evaluate("document.querySelectorAll('.rl-trow').length") == 1 and "Could not cancel" in await pg.inner_text("body"))
            MODE["fail"] = False
            # empty state
            MODE["items"] = []; await go(pg, "#/1/roles", "#rl-temp")
            check("empty state explains how to create one", "No temporary roles" in await pg.inner_text("#rl-temp") and "Moderation Actions" in await pg.inner_text("#rl-temp"))
            # no actions.high: list visible, no cancel buttons
            MODE.update(caps=["roles.view"], items=fresh()); await go(pg, "#/1/roles", "#rl-temp")
            check("without actions.high: list shown, no Cancel timer buttons", await pg.evaluate("document.querySelectorAll('.rl-trow').length") == 2 and await pg.evaluate("document.querySelectorAll('.rl-tcancel').length") == 0)
            # list endpoint failing / malformed must not break the page
            MODE["fail"] = "list"; await go(pg, "#/1/roles", ".rl-row")
            check("timers failing to load: roles page still works, note shown", await pg.evaluate("!!document.getElementById('rl-temp-err')") and await pg.evaluate("document.querySelectorAll('.rl-row').length") == 1)
            MODE["fail"] = False; MODE["bad"] = True; await go(pg, "#/1/roles", ".rl-row")
            check("malformed answer: roles page still works, note shown", await pg.evaluate("!!document.getElementById('rl-temp-err')") and await pg.evaluate("document.querySelectorAll('.rl-row').length") == 1)
            MODE["bad"] = False
            check("no page errors", not errs, str(errs))
            await ctx.close()
        await br.close()
    print(f"\n{sum(RES)}/{len(RES)}"); sys.exit(0 if all(RES) else 1)
asyncio.run(main())

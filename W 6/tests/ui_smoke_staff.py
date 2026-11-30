"""Optional UI test (Playwright + Chromium, MOCKED api): Phase 6d Staff Activity + Permissions pages.
Run: python tests/ui_smoke_staff.py [screenshot_dir]  - proves the front end only, not the live bot."""
import asyncio, os, sys, time, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_fx_harness as h
from playwright.async_api import async_playwright
OUT = sys.argv[1] if len(sys.argv) > 1 else None
NOW = int(time.time()); RES = []
def check(name, cond, extra=""):
    RES.append(bool(cond)); print(("  ok   " if cond else "  FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
XSS = '<img src=x onerror="window.__xss=1">'
U = {"7": {"id": "7", "name": "alice", "avatar": None}, "8": {"id": "8", "name": XSS, "avatar": None}, "9": {"id": "9", "name": "idle", "avatar": None}}
ST = {"empty": False, "denied": False}
CAPS = [("cases.view", "View cases", "readonly", "readonly", False), ("actions.high", "Kick, ban, softban", "senior", "senior", False),
        ("messages.settings", "Message log settings", "admin", "admin", True), ("notes.write", "Write staff notes", "moderator", "trial", False)]
def staff(days):
    if ST["empty"]:
        return {"days": days, "since": NOW - days * 86400, "totals": {"sanctions": 0, "reversals": 0, "other": 0, "total": 0}, "appeals": {"submitted": 0, "accepted": 0, "denied": 0, "pending_now": 0}, "staff_count": 0, "truncated": False, "automated": None, "moderators": [], "inactive": [], "users": U}
    row = lambda i, **k: {"id": i, "tier": "moderator", "in_staff": True, "sanctions": 5, "reversals": 1, "other": 0, "cases": 6, "by_action": {}, "appeals_accepted": 2, "appeals_denied": 1, "evidence": 3, "notes": 4, "dashboard_actions": 7, "first": NOW - 9999, "last": NOW - 60, **k}
    return {"days": days, "since": NOW - days * 86400, "totals": {"sanctions": 9, "reversals": 2, "other": 1, "total": 12}, "appeals": {"submitted": 4, "accepted": 2, "denied": 1, "pending_now": 1}, "staff_count": 3, "truncated": False,
            "automated": {"sanctions": 3, "reversals": 0, "other": 0, "total": 3}, "moderators": [row("7"), row("8", in_staff=False, tier=None, last=None)], "inactive": [{"id": "9", "tier": "trial"}], "users": U}
def perms():
    return {"tiers": [], "roles": [{"role_id": "20", "tier": "moderator", "name": "Mods"}, {"role_id": "99", "tier": "trial", "name": None}],
            "caps": [{"cap": c, "label": l, "default": d, "min_tier": m, "locked": k} for c, l, d, m, k in CAPS]}
orig = h.body_for
def body(path):
    if path == "/api/session":
        return {"user": h.USERS["7"], "guilds": [{"id": "1", "name": "Zyn HQ", "icon": None, "members": 321}], "invite": "#", "music_admin": False}
    if path.endswith("/meta"):
        m = orig(path); m["roles"] = [{"id": "20", "name": "Mods", "color": None, "managed": False}, {"id": "21", "name": "Helpers", "color": None, "managed": False}, {"id": "22", "name": "BotRole", "color": None, "managed": True}]; return m
    if path.endswith("/mod/me"): return {"tier": "admin", "tier_label": "Administrator", "user_id": "7", "caps": []}
    if path.endswith("/mod/staff"): return staff(30)
    if path.endswith("/mod/permissions"): return perms()
    return orig(path)
h.body_for = body
def puts(reqs, n0): return [r for r in reqs[n0:] if r[0] == "PUT" and r[1].endswith("/mod/permissions")]
async def main():
    async with async_playwright() as p:
        br = await p.chromium.launch()
        for w, hh in ((1440, 900), (768, 900), (390, 800)):
            ctx = await br.new_context(viewport={"width": w, "height": hh}); pg = await ctx.new_page(); errs = []; reqs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.on("request", lambda r: reqs.append((r.method, r.url, r.post_data)) if "/api/" in r.url else None)
            await h.install(pg)
            print(f"== {w}px"); ST.update(empty=False)
            await pg.goto("http://app.test/#/1/mod-staff"); await pg.wait_for_selector("#sa-out table"); await pg.wait_for_timeout(300)
            t = await pg.inner_text("main")
            check("Staff Activity: title, sidebar highlight, no placeholder", "Staff Activity" in t and "Arrives in phase" not in t and await pg.evaluate("document.querySelector('nav a[aria-current]').textContent.trim()") == "Staff Activity")
            check("summary lines", "9 sanctions" in t and "Appeals: 4 submitted, 2 accepted, 1 denied, 1 pending now" in t and "3 people hold a staff role" in t)
            check("two rows, counts shown", await pg.evaluate("document.querySelectorAll('#sa-out tbody tr').length") == 2 and "2 / 1" in t)
            check("tier pill + 'Not in staff roles' pill", "moderator" in t.lower() and "not in staff roles" in t.lower())
            check("inactive staff listed with tier", "idle" in t and "Trial" in t and "Staff with no activity" in t)
            check("automatic bot actions shown separately", "Automatic actions by the bot" in t and "3 sanctions" in t)
            check("HTML in names is inert", await pg.evaluate("window.__xss === undefined && !document.querySelector('#sa-out img[src=x]')"))
            check("no horizontal scroll", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            if OUT: await pg.screenshot(path=os.path.join(OUT, f"staff_{w}.png"), full_page=True)
            n0 = len(reqs)
            await pg.select_option("#sa-days", "90"); await pg.wait_for_timeout(400)
            check("period change reloads with days=90", any("/mod/staff?days=90" in r[1] for r in reqs[n0:]))
            ST.update(empty=True)
            await pg.select_option("#sa-days", "7"); await pg.wait_for_timeout(400)
            t = await pg.inner_text("main")
            check("empty state: no activity + no staff roles hint", "No staff activity" in t and "No staff roles are set up yet" in t)
            ST.update(empty=False)

            await pg.goto("http://app.test/#/1/mod-permissions"); await pg.wait_for_selector("#pm-save"); await pg.wait_for_timeout(300)
            t = await pg.inner_text("main")
            check("Permissions: roles, deleted role flagged, capability list", "Mods" in t and "Deleted role 99" in t and "Kick, ban, softban" in t)
            check("locked capability has no editor", "Administrator only (locked)" in t and await pg.evaluate("!document.querySelector('[data-cap=\"messages.settings\"]')"))
            check("not-default capability is marked", await pg.evaluate("[...document.querySelectorAll('.listrow')].find(r => r.textContent.includes('Write staff notes')).textContent.includes('Not default')"))
            check("save disabled with no changes, says so", await pg.evaluate("document.getElementById('pm-save').disabled") and "No changes" in t)
            check("managed (bot) roles are not offered", await pg.evaluate("![...document.querySelectorAll('#pm-newrole option')].some(o => o.textContent === 'BotRole')") and await pg.evaluate("![...document.querySelectorAll('#pm-newrole option')].some(o => o.textContent === 'Mods')"))
            check("no horizontal scroll", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            if OUT: await pg.screenshot(path=os.path.join(OUT, f"perms_{w}.png"), full_page=True)
            n0 = len(reqs)
            await pg.click("#pm-add"); await pg.wait_for_timeout(200)
            check("add without a role: nothing staged", await pg.evaluate("document.getElementById('pm-save').disabled"))
            await pg.select_option("#pm-newrole", "21"); await pg.select_option("#pm-newtier", "trial"); await pg.click("#pm-add"); await pg.wait_for_timeout(200)
            await pg.select_option("[data-role='20']", "senior")
            await pg.select_option("[data-role='99']", "")                                    # remove the deleted role
            await pg.select_option("[data-cap='actions.high']", "moderator")                   # lowered: opened to lower levels
            t = await pg.inner_text("main")
            check("changes staged and counted (4), nothing sent yet", "4 unsaved changes" in t and not puts(reqs, n0) and not await pg.evaluate("document.getElementById('pm-save').disabled"))
            await pg.click("#pm-reset"); await pg.wait_for_timeout(200)
            check("discard restores everything", "No changes" in await pg.inner_text("main") and await pg.input_value("[data-role='20']") == "moderator" and not await pg.evaluate("!!document.querySelector('[data-role=\"21\"]')"))
            await pg.select_option("#pm-newrole", "21"); await pg.select_option("#pm-newtier", "trial"); await pg.click("#pm-add")
            await pg.select_option("[data-role='20']", "senior"); await pg.select_option("[data-role='99']", ""); await pg.select_option("[data-cap='actions.high']", "moderator")
            await pg.click("#pm-save"); await pg.wait_for_selector(".dialog")
            dtxt = await pg.inner_text(".dialog")
            check("confirm dialog lists changes + warns about lowering + audit", "Helpers: Trial" in dtxt and "removed from staff" in dtxt and "LOWER staff levels" in dtxt and "audit" in dtxt.lower(), dtxt[:300])
            await pg.keyboard.press("Escape"); await pg.wait_for_timeout(200)
            check("cancel sends nothing", not puts(reqs, n0))
            await pg.click("#pm-save"); await pg.wait_for_selector(".dialog"); await pg.click(".dialog .btn.primary, .dialog [data-r='1']"); await pg.wait_for_timeout(600)
            p_ = puts(reqs, n0)
            check("PUT body = only the differences", len(p_) == 1 and json.loads(p_[0][2]) == {"roles": {"21": "trial", "20": "senior", "99": None}, "caps": {"actions.high": "moderator"}}, p_)
            check("reloaded after saving", sum(1 for r in reqs[n0:] if r[0] == "GET" and r[1].endswith("/mod/permissions")) >= 1)
            print("-- no access")
            await pg.goto("http://app.test/#/1/mod-staff"); await pg.wait_for_selector("#sa-out table")
            check("no page errors", not errs, errs)
            await ctx.close()
        await br.close()
    ok = sum(RES); print(f"\n{ok}/{len(RES)}"); sys.exit(0 if ok == len(RES) else 1)
asyncio.run(main())

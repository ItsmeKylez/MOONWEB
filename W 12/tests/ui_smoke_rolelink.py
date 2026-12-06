"""Optional UI test (Playwright + Chromium, MOCKED api): "Change this role" link on the Roles page -> Moderation Actions pre-fill (Feature 5, Stage 5C-link).
Run: python tests/ui_smoke_rolelink.py  - proves the front end only, not the live bot. The server-side checks of role_add / role_remove are covered by test_modexec."""
import asyncio, os, sys, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_fx_harness as h
from playwright.async_api import async_playwright
RES = []
def check(name, cond, extra=""):
    RES.append(bool(cond)); print(("  ok   " if cond else "  FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
XSS = '<img src=x onerror="window.__xss=1">'
MODE = {"caps": ["roles.view", "actions.high"]}
GUILD = {"id": "1", "name": "Zyn HQ", "icon": None, "members": 10, "staff_only": True, "tier": "senior", "self_service": True}
def role(i, name, **kw):
    r = {"id": str(i), "name": name, "colour": None, "position": 5, "members": 3, "default": False, "managed": False, "mentionable": False, "hoist": False, "dangerous": [],
         "tier": None, "uses": [], "panels": [], "open_requests": 0, "above_bot": False, "self_assign_blocked": None}; r.update(kw); return r
ROLES = [role(50, "VIP " + XSS), role(51, "Low"), role(52, "Integration", managed=True), role(53, "AboveBot", above_bot=True), role(1, "@everyone", default=True)]
A = lambda key, label: {"key": key, "label": label, "group": "Roles & nicknames", "cap": "actions.high", "help": "h", "reason": "optional", "duration": "none", "params": ["role"], "bulk": True,
                        "member_required": True, "danger": False, "max_duration": 1}
CAT = {"actions": [dict(A("role_add", "Add a role"), duration="optional"), A("role_remove", "Remove a role")], "bulk": True, "max_targets": 25, "roles": [{"id": "50", "name": "VIP", "position": 5}, {"id": "51", "name": "Low", "position": 2}],
       "quarantine_role": None, "dm_default": False, "bot_perms": {"ban_members": True}}
orig = h.body_for
def body(path):
    if path == "/api/session": return {"user": h.USERS["7"], "guilds": [GUILD], "invite": "#", "music_admin": False}
    if path.endswith("/mod/me"): return {"tier": "senior", "tier_label": "Senior", "user_id": "7", "caps": MODE["caps"]}
    if path.endswith("/mod/roles"):
        return {"roles": ROLES, "risks": [], "summary": {"roles": 4, "members_known": 10, "members_complete": True, "risks": {"high": 0, "medium": 0, "low": 0}, "generated_at": 1770000000}}
    if path.endswith("/mod/actions"): return CAT
    return orig(path)
h.body_for = body
async def go(pg, hash_, sel):
    for attempt in (1, 2):
        await pg.goto("http://app.test/" + hash_); await pg.reload()
        try: await pg.wait_for_selector(sel, timeout=8000); break
        except Exception:
            if attempt == 2: raise
    await pg.wait_for_timeout(400)
async def main():
    async with async_playwright() as p:
        br = await p.chromium.launch()
        for w, hh in ((1440, 900), (768, 900), (390, 800)):
            ctx = await br.new_context(viewport={"width": w, "height": hh}); pg = await ctx.new_page(); errs = []
            pg.on("pageerror", lambda e: errs.append(str(e))); await h.install(pg)
            print(f"== {w}px")
            n_writes = len(h.PATCHES)
            MODE["caps"] = ["roles.view", "actions.high"]
            await go(pg, "#/1/roles", ".rl-row")
            links = await pg.evaluate("[...document.querySelectorAll('.rl-row')].filter(r=>r.querySelector('.rl-change')).map(r=>r.dataset.rid)")
            check("link shown for normal roles only (not @everyone, not integration roles)", links == ["50", "51", "53"], str(links))
            href = await pg.evaluate("document.querySelector('[data-rid=\"51\"] .rl-change').getAttribute('href')")
            check("link goes to Moderation Actions with action+role", href == "#/1/mod-actions?action=role_add&role=51", href)
            check("no horizontal scroll", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            check("HTML in role names is inert", await pg.evaluate("window.__xss === undefined"))
            await pg.click('[data-rid="51"] .rl-change'); await pg.wait_for_selector("#maf"); await pg.wait_for_timeout(400)
            check("opens Moderation Actions", "Moderation Actions" in await pg.inner_text("main"))
            check("action pre-selected: Add a role", await pg.evaluate("document.querySelector('select[name=action]').value") == "role_add")
            check("role pre-selected", await pg.evaluate("document.querySelector('select[name=role]').value") == "51")
            check("no member pre-selected, no preview, nothing sent", "No member selected yet" in await pg.inner_text("#ma-chips") and await pg.evaluate("document.getElementById('ma-out').hidden") and len(h.PATCHES) == n_writes, str(h.PATCHES[n_writes:]))
            check("5E: Add a role offers an optional Duration field (temporary role)", await pg.evaluate("!!document.querySelector('input[name=duration]')") and "Duration (optional)" in await pg.inner_text("#ma-extra"))
            await pg.select_option("select[name=action]", "role_remove"); await pg.wait_for_timeout(150)
            check("5E: Remove a role has no Duration field", await pg.evaluate("!document.querySelector('input[name=duration]')"))
            await pg.select_option("select[name=action]", "role_add"); await pg.wait_for_timeout(100)
            await pg.select_option("select[name=action]", "role_remove"); await pg.wait_for_timeout(100)
            check("staff can still switch to Remove a role", await pg.evaluate("document.querySelector('select[name=role]') !== null"))
            # role_remove link param
            await go(pg, "#/1/mod-actions?action=role_remove&role=50", "#maf")
            check("role_remove + role 50 pre-filled", await pg.evaluate("document.querySelector('select[name=action]').value") == "role_remove" and await pg.evaluate("document.querySelector('select[name=role]').value") == "50")
            # combined with a member preset
            await go(pg, "#/1/mod-actions/1100000000000000001?action=role_add&role=50", "#maf")
            check("member preset path still works together with the role pre-fill", await pg.evaluate("document.querySelector('select[name=role]').value") == "50")
            # unsafe / unknown params
            for bad, label in (("action=ban&role=51", "action outside role_add/role_remove ignored"), ("action=role_add&role=abc", "non-numeric role ignored"), ("action=role_add&role=999", "role the bot can't manage")):
                await go(pg, "#/1/mod-actions?" + bad, "#maf")
                v = await pg.evaluate("[document.querySelector('select[name=action]').value, document.querySelector('select[name=role]') ? document.querySelector('select[name=role]').value : null]")
                if label.startswith("action outside"): check(label, v[0] == "role_add" and v[1] == "50", str(v))      # first action in the mocked catalog, role = first option, not 51-from-url
                elif label.startswith("non-numeric"): check(label, v == ["role_add", "50"], str(v))
                else: check(label + ": first option kept, a message is shown", v == ["role_add", "50"] and await pg.evaluate("document.body.innerText.includes(\"can't manage that role\")"), str(v))
            check("still no write request", len(h.PATCHES) == n_writes, str(h.PATCHES[n_writes:]))
            # capability gating on the Roles page
            MODE["caps"] = ["roles.view"]
            await go(pg, "#/1/roles", ".rl-row")
            check("without actions.high the link is hidden (Members stays)", await pg.evaluate("document.querySelectorAll('.rl-change').length") == 0 and await pg.evaluate("document.querySelectorAll('.rl-members').length") == 4)
            check("no page errors", not errs, str(errs))
            await ctx.close()
        await br.close()
    print(f"\n{sum(RES)}/{len(RES)}"); sys.exit(0 if all(RES) else 1)
asyncio.run(main())

"""Optional UI test (Playwright + Chromium, MOCKED api): Role Management Center page (Feature 5, Stage 5B).
Run: python tests/ui_smoke_roles.py [screenshot_dir]  - proves the front end only, not the live bot or real Discord data."""
import asyncio, os, sys, re
from urllib.parse import parse_qs
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_fx_harness as h
from playwright.async_api import async_playwright
OUT = sys.argv[1] if len(sys.argv) > 1 else None
RES = []
def check(name, cond, extra=""):
    RES.append(bool(cond)); print(("  ok   " if cond else "  FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
XSS = '<img src=x onerror="window.__xss=1">'
MODE = {"caps": ["roles.view"], "fail": False, "complete": True, "norisk": False, "calls": 0, "mcomplete": True, "mfail": False, "mslow": False}
GUILD = {"id": "1", "name": "Zyn HQ", "icon": None, "members": 321, "staff_only": True, "tier": "moderator", "self_service": True}
def role(i, name, pos, members, **kw):
    r = {"id": str(i), "name": name, "colour": None, "position": pos, "members": members, "default": False, "managed": False, "mentionable": False,
         "hoist": False, "dangerous": [], "tier": None, "uses": [], "panels": [], "open_requests": 0, "above_bot": False, "self_assign_blocked": None}
    r.update(kw); return r
ROLES = [
    role(50, "Owner " + XSS, 90, 1, colour="#ff0000", dangerous=["administrator"], tier="admin", self_assign_blocked="Has moderation or admin permissions.", above_bot=True),
    role(51, "Moderator", 80, 4, colour="#00aaff", tier="moderator", dangerous=["kick_members", "ban_members"], hoist=True, self_assign_blocked="Staff or protected role."),
    role(52, "Bot Helper", 70, 2, managed=True, self_assign_blocked="Managed by an integration."),
    role(20, "Gamer", 20, 120, colour="#44cc88", mentionable=True, panels=[{"id": "1", "title": "Games " + XSS}], open_requests=2),
    role(21, "Artist", 19, 0, panels=[{"id": "1", "title": "Games"}]),
    role(60, "Fake Admin", 18, 3, dangerous=["administrator"], panels=[{"id": "2", "title": "Old menu"}], uses=["Autorole (given to every new member)"], self_assign_blocked="Has moderation or admin permissions."),
    role(1, "@everyone", 0, 321, default=True),
]
RISKS = [
    {"severity": "high", "code": "panel_unsafe", "role_id": "60", "role_name": "Fake Admin", "message": "Offered in panel \"Old menu\" but cannot be self-assigned: Has moderation or admin permissions."},
    {"severity": "high", "code": "autorole_dangerous", "role_id": "60", "role_name": "Fake Admin", "message": "Autorole has dangerous permissions " + XSS},
    {"severity": "medium", "code": "request_unsafe", "role_id": "20", "role_name": "Gamer", "message": "2 open role request(s) for a role that cannot be granted now: test."},
    {"severity": "low", "code": "empty_unused", "role_id": "21", "role_name": "Artist", "message": "Role has no members and is not used."},
]
def mem(i, name, **kw):
    m = {"id": str(1100000000000000000 + i), "name": name, "username": name.lower().replace(" ", ""), "bot": False, "joined_at": 1770000000 + i}; m.update(kw); return m
MEMBERS = {"20": [mem(i, f"Player {i:03d}") for i in range(1, 132)], "21": [], "50": [mem(1, "Boss " + XSS, username="boss"), mem(2, "Helper", bot=True)], "51": [mem(3, "Mia")]}
MEMBERS["20"][4]["name"] = "Zed Special"
def members_body(rid):
    if rid not in MEMBERS: return (404, {"error": "Role not found."})
    if MODE["mfail"]: return (500, {"error": "Member list is unavailable."})
    q = parse_qs(h.LAST.get("query") or ""); text = (q.get("q") or [""])[0].lower(); page = int((q.get("page") or ["1"])[0])
    rows = [m for m in MEMBERS[rid] if not text or text in m["name"].lower() or text == m["id"]]
    pages = max(1, -(-len(rows) // 50)); page = min(max(page, 1), pages)
    role = next(r for r in ROLES if r["id"] == rid)
    return {"role": {"id": rid, "name": role["name"]}, "items": rows[(page - 1) * 50: page * 50], "total": len(rows), "page": page, "page_size": 50, "members_complete": MODE["mcomplete"]}
def payload():
    risks = [] if MODE["norisk"] else RISKS
    return {"roles": ROLES, "risks": risks, "summary": {"roles": 6, "members_known": 321, "members_complete": MODE["complete"],
            "risks": {"high": sum(r["severity"] == "high" for r in risks), "medium": sum(r["severity"] == "medium" for r in risks), "low": sum(r["severity"] == "low" for r in risks)}, "generated_at": 1780000000}}
orig = h.body_for
def body(path):
    if path == "/api/session": return {"user": h.USERS["7"], "guilds": [GUILD], "invite": "#", "music_admin": False}
    if path.endswith("/mod/me"): return {"tier": "moderator", "tier_label": "Moderator", "user_id": "7", "caps": MODE["caps"]}
    m = re.search(r"/mod/roles/(\d+)/members$", path)
    if m: MODE["mcalls"] = MODE.get("mcalls", 0) + 1; return members_body(m.group(1))
    if path.endswith("/mod/roles"):
        MODE["calls"] += 1
        return (500, {"error": "Role overview is unavailable."}) if MODE["fail"] else payload()
    if path.endswith("/mod/overview"): return {"stats": {}, "users": {}, "recent": [], "chart": [], "not_yet": {}}
    return orig(path)
h.body_for = body
async def go(pg, hash_, sel="main .page-head"):
    for attempt in (1, 2):
        await pg.goto("http://app.test/" + hash_); await pg.reload()
        try: await pg.wait_for_selector(sel, timeout=8000); break
        except Exception:
            if attempt == 2: print("  !! page did not render", hash_, (await pg.inner_text("body"))[:200]); raise
    await pg.wait_for_timeout(450)
async def main():
    async with async_playwright() as p:
        br = await p.chromium.launch()
        for w, hh in ((1440, 900), (768, 900), (390, 800)):
            ctx = await br.new_context(viewport={"width": w, "height": hh}); pg = await ctx.new_page(); errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            await h.install(pg)
            print(f"== {w}px (moderator with roles.view)")
            MODE.update(caps=["roles.view"], fail=False, complete=True, norisk=False, mcomplete=True, mfail=False)
            n_writes = len(h.PATCHES)
            await go(pg, "#/1/roles", ".rl-row")
            nav = await pg.evaluate("[...document.querySelectorAll('nav h4')].map(x=>x.textContent.trim())")
            links = await pg.evaluate("[...document.querySelectorAll('nav a')].map(a=>a.textContent.trim())")
            check("nav: Roles group and link present", "Roles" in nav and "Roles" in links, str(nav))
            t = await pg.inner_text("main")
            check("summary: role count, members known, risk counts", "6 roles" in t and "321 members known" in t and "2 high, 1 medium, 1 low" in t, t[:300])
            check("risks: all four listed, high first", await pg.evaluate("[...document.querySelectorAll('#rl-risks .rl-risk')].map(x=>x.dataset.sev).join(',')") == "high,high,medium,low")
            check("risks: message text shown", "Offered in panel" in t and "no members and is not used" in t)
            check("roles: all 7 rows incl. @everyone", await pg.evaluate("document.querySelectorAll('.rl-row').length") == 7)
            check("roles: pills (Everyone, Integration, Staff tier, dangerous, Above the bot)", all(x.lower() in t.lower() for x in ["Everyone", "Integration", "Staff: admin", "2 dangerous permissions", "Above the bot"]))
            check("roles: permissions, used-for, panels, requests, hoist, mentionable", all(x in t for x in ["Permissions: administrator", "Used for: Autorole", "In panel: Old menu", "2 open requests", "shown separately", "mentionable"]))
            check("roles: self-assign reason shown", "Can't be self-assigned: Managed by an integration." in t)
            check("colour dot uses the role colour only when valid", await pg.evaluate("[...document.querySelectorAll('.rl-dot')].filter(d=>d.style.background).length") == 3)
            check("HTML in role names, panel titles and messages is inert", await pg.evaluate("window.__xss === undefined && !document.querySelector('main img[src=x]')"))
            check("no horizontal scroll", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            check("read-only: no buttons that change roles", await pg.evaluate("[...document.querySelectorAll('main button')].every(b=>/Refresh|Show all|Members|rl-jump/.test(b.textContent+b.className+b.id) || b.classList.contains('rl-jump') || b.classList.contains('an-open'))"))
            if OUT: await pg.screenshot(path=f"{OUT}/roles_{w}.png", full_page=True)
            # severity filter
            await pg.select_option("#rl-sev", "high")
            check("severity filter: only high risks", await pg.evaluate("document.querySelectorAll('#rl-risks .rl-risk').length") == 2)
            await pg.select_option("#rl-sev", "all")
            # role filters
            counts = {}
            for f, want in (("risky", 3), ("danger", 3), ("panel", 3), ("requests", 1), ("staff", 2), ("managed", 1), ("blocked", 4), ("all", 7)):
                await pg.select_option("#rl-f", f); counts[f] = await pg.evaluate("document.querySelectorAll('.rl-row').length")
            check("filters: risky/danger/panel/requests/staff/managed/blocked/all", counts == {"risky": 3, "danger": 3, "panel": 3, "requests": 1, "staff": 2, "managed": 1, "blocked": 4, "all": 7}, str(counts))
            # search
            await pg.fill("#rl-q", "gam"); await pg.wait_for_timeout(150)
            check("search by name (case-insensitive)", await pg.evaluate("[...document.querySelectorAll('.rl-row b')].map(b=>b.textContent).join('|')") == "Gamer")
            check("search keeps the typed text and the focus", await pg.evaluate("document.getElementById('rl-q').value") == "gam" and await pg.evaluate("document.activeElement.id") == "rl-q")
            await pg.fill("#rl-q", "52"); await pg.wait_for_timeout(150)
            check("search by exact role ID", await pg.evaluate("document.querySelectorAll('.rl-row').length") == 1)
            await pg.fill("#rl-q", "zzzz"); await pg.wait_for_timeout(150)
            check("search with no match: empty state", "No roles match" in await pg.inner_text("main"))
            await pg.fill("#rl-q", ""); await pg.wait_for_timeout(150)
            # jump from a risk to a role
            await pg.click('.rl-jump[data-role="20"]'); await pg.wait_for_timeout(150)
            check("risk link focuses that role", await pg.evaluate("[...document.querySelectorAll('.rl-row')].map(r=>r.dataset.rid).join(',')") == "20" and await pg.evaluate("!!document.getElementById('rl-clear')"))
            await pg.click("#rl-clear"); await pg.wait_for_timeout(150)
            check("Show all roles restores the list", await pg.evaluate("document.querySelectorAll('.rl-row').length") == 7)
            c0 = MODE["calls"]; await pg.click("#rl-refresh"); await pg.wait_for_timeout(500)
            check("Refresh reloads from the server", MODE["calls"] == c0 + 1)
            check("no write requests were sent (read-only page)", len(h.PATCHES) == n_writes, str(h.PATCHES[n_writes:]))
            # ---- members of one role (5C-lite)
            check("members: every role except @everyone has a Members button", await pg.evaluate("document.querySelectorAll('.rl-members').length") == 6 and await pg.evaluate("!document.querySelector('[data-rid=\"1\"] .rl-members')"))
            await pg.click('.rl-members[data-role="20"]'); await pg.wait_for_selector(".rl-mrow"); await pg.wait_for_timeout(200)
            t = await pg.inner_text("main")
            check("members: title, total, 50 rows on page 1, page indicator", "Members with Gamer" in t and "131 members" in t and await pg.evaluate("document.querySelectorAll('.rl-mrow').length") == 50 and "Page 1 of 3" in t, t[:200])
            check("members: link to the member profile, username and ID shown", await pg.evaluate("document.querySelector('.rl-mrow a').getAttribute('href').startsWith('#/1/mod-members/11000000')") and "ID 11000000" in t)
            check("members: Previous disabled on page 1", await pg.evaluate("document.getElementById('rl-prev').disabled") and not await pg.evaluate("document.getElementById('rl-next').disabled"))
            await pg.click("#rl-next"); await pg.wait_for_timeout(300)
            check("members: Next goes to page 2 (50 rows)", "Page 2 of 3" in await pg.inner_text("main") and await pg.evaluate("document.querySelectorAll('.rl-mrow').length") == 50)
            await pg.click("#rl-next"); await pg.wait_for_timeout(300)
            check("members: last page has 31 rows and Next is disabled", await pg.evaluate("document.querySelectorAll('.rl-mrow').length") == 31 and await pg.evaluate("document.getElementById('rl-next').disabled"))
            await pg.fill("#rl-mq", "zed"); await pg.wait_for_timeout(700)
            check("members: search returns to page 1 and filters", await pg.evaluate("document.querySelectorAll('.rl-mrow').length") == 1 and "Zed Special" in await pg.inner_text("main") and "1 member" in await pg.inner_text("main"))
            check("members: search box keeps the text and focus", await pg.evaluate("document.getElementById('rl-mq').value") == "zed" and await pg.evaluate("document.activeElement.id") == "rl-mq")
            await pg.fill("#rl-mq", "nomatchxyz"); await pg.wait_for_timeout(700)
            check("members: no match -> empty state", "No members match" in await pg.inner_text("main"))
            await pg.click("#rl-back"); await pg.wait_for_selector(".rl-row"); await pg.wait_for_timeout(200)
            check("members: Back returns to the roles list", await pg.evaluate("document.querySelectorAll('.rl-row').length") == 7)
            await pg.click('.rl-members[data-role="50"]'); await pg.wait_for_selector(".rl-mrow"); await pg.wait_for_timeout(200)
            check("members: HTML in names is inert, Bot pill shown", await pg.evaluate("window.__xss === undefined && !document.querySelector('main img[src=x]')") and "bot" in (await pg.inner_text("main")).lower())
            check("members: no paging controls when one page", await pg.evaluate("!document.getElementById('rl-prev')"))
            await pg.click("#rl-back"); await pg.wait_for_selector(".rl-row"); await pg.wait_for_timeout(200)
            await pg.click('.rl-members[data-role="21"]'); await pg.wait_for_selector("main .empty, main .tablewrap"); await pg.wait_for_timeout(200)
            check("members: role with nobody -> empty state", "Nobody has this role" in await pg.inner_text("main"))
            await pg.click("#rl-back"); await pg.wait_for_selector(".rl-row")
            MODE["mcomplete"] = False
            await pg.click('.rl-members[data-role="51"]'); await pg.wait_for_selector(".rl-mrow"); await pg.wait_for_timeout(200)
            check("members: incomplete cache note", await pg.evaluate("!!document.getElementById('rl-mpartial')"))
            await pg.click("#rl-back"); await pg.wait_for_selector(".rl-row"); MODE["mcomplete"] = True
            MODE["mfail"] = True
            await pg.click('.rl-members[data-role="51"]'); await pg.wait_for_timeout(600)
            check("members: api error shows a message and a Back button", "Couldn't load members" in await pg.inner_text("main") and "unavailable" in await pg.inner_text("main") and await pg.evaluate("!!document.getElementById('rl-back')"))
            await pg.click("#rl-back"); await pg.wait_for_selector(".rl-row"); MODE["mfail"] = False
            check("members: no horizontal scroll", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            if OUT:
                await pg.click('.rl-members[data-role="20"]'); await pg.wait_for_selector(".rl-mrow"); await pg.wait_for_timeout(300); await pg.screenshot(path=f"{OUT}/roles_members_{w}.png")
                await pg.click("#rl-back"); await pg.wait_for_selector(".rl-row")
            # partial member cache
            MODE["complete"] = False; await go(pg, "#/1/roles", ".rl-row")
            check("partial member cache: note shown", await pg.evaluate("!!document.getElementById('rl-partial')") and "unused roles are not listed" in await pg.inner_text("main"))
            # no risks
            MODE.update(complete=True, norisk=True); await go(pg, "#/1/roles", ".rl-row")
            check("no risks: empty state, role list still shown", "No risks found" in await pg.inner_text("main") and await pg.evaluate("document.querySelectorAll('.rl-row').length") == 7)
            # api error
            MODE.update(norisk=False, fail=True); await go(pg, "#/1/roles")
            check("api error: message shown, no crash", "Couldn't load roles" in await pg.inner_text("main") and "unavailable" in await pg.inner_text("main"))
            # no capability
            MODE.update(fail=False, caps=[]); await go(pg, "#/1/roles")
            check("without roles.view: No access", "No access" in await pg.inner_text("main") and await pg.evaluate("document.querySelectorAll('.rl-row').length") == 0)
            check("no write requests after browsing members either", len(h.PATCHES) == n_writes)
            check("no page errors", not errs, str(errs[:2]))
            await ctx.close()
        await br.close()
    ok = sum(RES); print(f"\n{ok} passed, {len(RES) - ok} failed"); sys.exit(0 if ok == len(RES) else 1)
asyncio.run(main())

"""Optional UI test (Playwright + Chromium, MOCKED api): Self-Service Panel (Feature 1).
Run: python tests/ui_smoke_selfservice.py [screenshot_dir]  - proves the front end only, not the live bot."""
import asyncio, os, sys, time, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_fx_harness as h
from playwright.async_api import async_playwright
OUT = sys.argv[1] if len(sys.argv) > 1 else None
NOW = int(time.time()); RES = []
def check(name, cond, extra=""):
    RES.append(bool(cond)); print(("  ok   " if cond else "  FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
XSS = '<img src=x onerror="window.__xss=1">'
MODE = {"kind": "member", "caps": True, "empty": False}
GUILD = {"member": {"id": "1", "name": "Zyn HQ", "icon": None, "members": 321, "staff_only": True, "member_only": True, "self_service": True},
         "staff": {"id": "1", "name": "Zyn HQ", "icon": None, "members": 321, "staff_only": True, "tier": "moderator", "self_service": True}}
def req(i, status="pending", **k):
    r = {"id": i, "kind": "other", "role_id": None, "role_name": None, "subject": XSS + f" req {i}", "details": "details " + XSS, "status": status,
         "created_at": NOW - i * 900, "updated_at": NOW, "handled_at": None, "response": None}
    r.update(k); return r
orig = h.body_for
def body(path):
    if path == "/api/session":
        return {"user": h.USERS["7"], "guilds": [GUILD[MODE["kind"]]], "invite": "#", "music_admin": False}
    if path.endswith("/me/profile"):
        return {"id": "7", "name": "alice", "display_name": XSS, "avatar": None, "joined_at": NOW - 86400 * 30, "created_at": NOW - 86400 * 900,
                "roles": [{"id": "12", "name": "VIP"}, {"id": "13", "name": XSS}], "levels": {"enabled": True, "xp": 1234, "level": 5, "rank": 3},
                "open_requests": 1, "max_open_requests": 3, "prefs": {"dm_updates": True}}
    if path.endswith("/me/roles"):
        if MODE["empty"]: return {"menus": []}
        return {"menus": [{"id": 1, "title": "Pick " + XSS, "description": "d", "max_roles": 2, "options": [
            {"role_id": "12", "name": "VIP", "label": "VIP", "emoji": None, "description": "shiny", "has": True},
            {"role_id": "19", "name": "Gamer", "label": "Gamer", "emoji": "🎮", "description": None, "has": False}]}]}
    if path.endswith("/me/requestable-roles"): return {"roles": [{"id": "20", "name": "Artist"}, {"id": "21", "name": "Writer"}]}
    if path.endswith("/me/requests"): return {"requests": [] if MODE["empty"] else [req(1), req(2, "completed", response="Welcome " + XSS, handled_at=NOW), req(3, "rejected", response="no")], "max_open": 3}
    if path.endswith("/me/history"):
        return {"cases": [] if MODE["empty"] else [{"number": 4, "action": "ban", "label": "Ban", "reason": XSS, "duration": None, "created_at": NOW, "can_appeal": True},
                                                     {"number": 3, "action": "warn", "label": "Warning", "reason": "r", "duration": None, "created_at": NOW, "can_appeal": False}],
                "warnings": [{"reason": "w", "created_at": NOW, "active": True}, {"reason": "old", "created_at": NOW - 9, "active": False}],
                "appeals": [{"id": 9, "case_number": 3, "status": "denied", "created_at": NOW, "reviewed_at": NOW, "review_note": "No " + XSS}], "appeals_enabled": True}
    if path.endswith("/me/prefs"): return {"dm_updates": True}
    if path.endswith("/mod/me"): return {"tier": "moderator", "tier_label": "Moderator", "user_id": "7", "caps": ["requests.handle"] if MODE["caps"] else ["overview.view"]}
    if path.endswith("/mod/requests"):
        its = [] if MODE["empty"] else [dict(req(5), user_id="8", handled_by=None), dict(req(6, kind="role", role_id="20", role_name="Artist", subject="Role request: Artist", details=None), user_id="8", handled_by=None),
                                         dict(req(7, "approved"), user_id="8", handled_by="7")]
        return {"requests": its, "total": len(its), "page": 1, "page_size": 25, "counts": {"pending": 2, "approved": 1, "rejected": 0, "completed": 0, "cancelled": 0}, "users": h.USERS}
    if "/me/" in path or "/mod/requests/" in path: return {"ok": True, "status": "completed", "dm_sent": True}
    if path.endswith("/mod/overview"): return {"stats": {}, "users": {}, "recent": [], "chart": [], "not_yet": {}}
    return orig(path)
h.body_for = body
def posts(reqs, n0): return [r for r in reqs[n0:] if r[0] != "GET"]
RETRIES = []
async def go(pg, hash_, sel="main .page-head"):
    for attempt in (1, 2):
        await pg.goto("http://app.test/" + hash_); await pg.reload()
        try: await pg.wait_for_selector(sel, timeout=8000); break
        except Exception:
            RETRIES.append(hash_)       # reported at the end: a retry means the mocked harness hiccuped (login shell instead of the page)
            if attempt == 2: print("  !! page did not render", hash_, (await pg.inner_text("body"))[:200]); raise
    await pg.wait_for_timeout(350)
async def main():
    async with async_playwright() as p:
        br = await p.chromium.launch()
        for w, hh in ((1440, 900), (768, 900), (390, 800)):
            ctx = await br.new_context(viewport={"width": w, "height": hh}); pg = await ctx.new_page(); errs = []; reqs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.on("request", lambda r: reqs.append((r.method, r.url, r.post_data)) if "/api/" in r.url else None)
            await h.install(pg)
            print(f"== {w}px (plain member)"); MODE.update(kind="member", caps=True, empty=False)
            await pg.goto("http://app.test/#/"); await pg.wait_for_selector(".srv"); 
            check("picker: member server listed as member, opens Self-Service", "member" in await pg.inner_text(".srv") and (await pg.get_attribute(".srv", "href")).endswith("/ss-home"))
            await go(pg, "#/1/ss-home")
            nav = await pg.evaluate("[...document.querySelectorAll('nav a')].map(a=>a.textContent.trim())")
            check("nav: only the 6 member pages", nav == ["My Profile", "Getting Started", "My Roles", "My Requests", "My Record", "Preferences"], nav)
            t = await pg.inner_text("main")
            check("profile shows level/xp/rank + open requests", "1,234" in t and "#3" in t and "1 / 3" in t)
            check("HTML in names/roles inert", await pg.evaluate("window.__xss === undefined && !document.querySelector('main img[src=x]')"))
            check("no horizontal scroll", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            if OUT: await pg.screenshot(path=os.path.join(OUT, f"ss_home_{w}.png"), full_page=True)
            for bad in ("overview", "mod-overview", "antinuke", "cases", "ss-queue", "nonsense"):
                await pg.goto(f"http://app.test/#/1/{bad}"); await pg.reload(); await pg.wait_for_selector("main .page-head"); await pg.wait_for_timeout(250)
                check(f"member opening #{bad} lands on My Profile", (await pg.evaluate("location.hash")).endswith("/ss-home"))
            await go(pg, "#/1/ss-roles")
            rt = await pg.inner_text("main"); nb = await pg.evaluate("document.querySelectorAll('[data-role]').length")
            check("roles: group, 'You have it', Remove + Get buttons", nb == 2 and "you have it" in rt.lower() and "at most 2" in rt, (nb, rt[:300]))
            n0 = len(reqs); await pg.click("[data-role='19']"); await pg.wait_for_timeout(400)
            p_ = posts(reqs, n0)
            check("roles: add body", len(p_) >= 1 and p_[0][1].endswith("/me/roles") and json.loads(p_[0][2]) == {"role_id": "19", "add": True}, p_)
            n0 = len(reqs); await pg.click("[data-role='12']"); await pg.wait_for_timeout(400)
            p_ = posts(reqs, n0); check("roles: remove body", len(p_) >= 1 and json.loads(p_[0][2]) == {"role_id": "12", "add": False}, p_)
            MODE["empty"] = True; await go(pg, "#/1/ss-roles", "main .empty")
            check("roles: empty state explains /rolemenu", "/rolemenu" in await pg.inner_text("main")); MODE["empty"] = False
            await go(pg, "#/1/ss-requests", "#rq-send")
            t = await pg.inner_text("main")
            check("requests: form, list, statuses", "Pending" in t and "Completed" in t and "Rejected" in t and "Staff:" in t and "1 of 3 open" in t)
            check("requests: HTML inert", await pg.evaluate("window.__xss === undefined && !document.querySelector('main img[src=x]')"))
            n0 = len(reqs); await pg.select_option("#rq-kind", "other"); await pg.click("#rq-send"); await pg.wait_for_timeout(200)
            check("requests: other needs subject (nothing sent)", not posts(reqs, n0) and not await pg.evaluate("document.getElementById('rq-err').hidden"))
            await pg.fill("#rq-subject", "Idea"); await pg.fill("#rq-details", "short"); await pg.click("#rq-send"); await pg.wait_for_timeout(200)
            check("requests: short details blocked", not posts(reqs, n0))
            await pg.fill("#rq-details", "Please add a music channel"); await pg.click("#rq-send"); await pg.wait_for_timeout(500)
            p_ = posts(reqs, n0); check("requests: other body", len(p_) >= 1 and json.loads(p_[0][2]) == {"kind": "other", "subject": "Idea", "details": "Please add a music channel"}, p_)
            await go(pg, "#/1/ss-requests", "#rq-send"); n0 = len(reqs)
            await pg.select_option("#rq-kind", "role"); await pg.select_option("#rq-role", "21"); await pg.click("#rq-send"); await pg.wait_for_timeout(500)
            p_ = posts(reqs, n0); check("requests: role body (no subject needed)", len(p_) >= 1 and json.loads(p_[0][2]) == {"kind": "role", "subject": "", "details": "", "role_id": "21"}, p_)
            n0 = len(reqs); await pg.click("[data-cancel='1']"); await pg.wait_for_selector(".dialog"); await pg.keyboard.press("Escape"); await pg.wait_for_timeout(200)
            check("requests: cancel dialog dismissed sends nothing", not posts(reqs, n0))
            await pg.click("[data-cancel='1']"); await pg.wait_for_selector(".dialog"); await pg.click(".dialog [data-r='1']"); await pg.wait_for_timeout(400)
            p_ = posts(reqs, n0); check("requests: cancel request sent to own id", len(p_) >= 1 and p_[0][1].endswith("/me/requests/1/cancel"), p_)
            check("requests: only pending has a Cancel button", await pg.evaluate("document.querySelectorAll('[data-cancel]').length") == 1)
            if OUT: await pg.screenshot(path=os.path.join(OUT, f"ss_requests_{w}.png"), full_page=True)
            await go(pg, "#/1/ss-history", "main table")
            check("history: sanctions tab, no moderator column, Appeal only where allowed", await pg.evaluate("document.querySelectorAll('[data-appeal]').length") == 1 and "Moderator" not in await pg.inner_text("main"))
            check("history: HTML inert", await pg.evaluate("window.__xss === undefined"))
            n0 = len(reqs); await pg.click("[data-appeal='4']"); await pg.wait_for_selector(".dialog")
            await pg.click(".dialog [data-r='1']"); check("appeal: empty blocked", not await pg.evaluate("document.getElementById('ss-err').hidden") and not posts(reqs, n0))
            await pg.fill("#ss-t", "tiny"); await pg.click(".dialog [data-r='1']"); check("appeal: too short blocked", not posts(reqs, n0))
            await pg.fill("#ss-t", "I understand the rule and ask for review."); await pg.click(".dialog [data-r='1']"); await pg.wait_for_timeout(500)
            p_ = posts(reqs, n0); check("appeal: body", len(p_) >= 1 and p_[0][1].endswith("/me/appeals") and json.loads(p_[0][2]) == {"case_number": 4, "reason": "I understand the rule and ask for review."}, p_)
            await pg.click("[data-tab='warnings']"); await pg.wait_for_selector("main table"); await pg.wait_for_timeout(300)
            check("history: warnings tab Active/Expired", "Active" in await pg.inner_text("main") and "Expired" in await pg.inner_text("main"))
            await pg.click("[data-tab='appeals']"); await pg.wait_for_timeout(400)
            check("history: appeals tab shows status + staff answer", "Denied" in await pg.inner_text("main") and await pg.evaluate("window.__xss === undefined"))
            MODE["empty"] = True; await go(pg, "#/1/ss-history", "main .empty"); check("history: empty state", "Nothing on your record" in await pg.inner_text("main")); MODE["empty"] = False
            if OUT: await pg.screenshot(path=os.path.join(OUT, f"ss_history_{w}.png"), full_page=True)
            await go(pg, "#/1/ss-prefs", "#pf-dm"); n0 = len(reqs)
            await pg.locator("#pf-dm").evaluate("e => e.click()"); await pg.wait_for_timeout(400)
            p_ = posts(reqs, n0); check("prefs: toggle sends PUT {dm_updates:false}", len(p_) >= 1 and p_[0][0] == "PUT" and json.loads(p_[0][2]) == {"dm_updates": False}, p_)
            n0 = len(reqs); await pg.click("#pf-reset"); await pg.wait_for_selector(".dialog"); await pg.click(".dialog [data-r='1']"); await pg.wait_for_timeout(400)
            p_ = posts(reqs, n0); check("prefs: reset sends DELETE", len(p_) >= 1 and p_[0][0] == "DELETE" and p_[0][1].endswith("/me/prefs"), p_)
            check("no page errors (member)", not errs, errs)
            await ctx.close()          # fresh browser context: Chromium would otherwise reuse the cached member /api/session
            ctx = await br.new_context(viewport={"width": w, "height": hh}); pg = await ctx.new_page(); errs = []; reqs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.on("request", lambda r: reqs.append((r.method, r.url, r.post_data)) if "/api/" in r.url else None)
            await h.install(pg)
            print(f"== {w}px (staff)"); MODE.update(kind="staff", caps=True, empty=False)
            await go(pg, "#/1/ss-queue", "main table")
            nav = await pg.evaluate("[...document.querySelectorAll('nav a')].map(a=>a.textContent.trim())")
            check("staff nav has Self-Service pages + Request Queue + moderation", "Request Queue" in nav and "My Roles" in nav and "Moderation Overview" in nav and "Overview" not in nav, nav)
            t = await pg.inner_text("main")
            check("queue: pending first, counts, role request shows role", "Role: Artist" in t and "Pending: 2" in t and "Mark completed" in t)
            check("queue: HTML inert", await pg.evaluate("window.__xss === undefined && !document.querySelector('main img[src=x]')"))
            check("queue: member link", await pg.evaluate("!!document.querySelector('a[href$=\"/mod-members/8\"]')"))
            if OUT: await pg.screenshot(path=os.path.join(OUT, f"ss_queue_{w}.png"), full_page=True)
            n0 = len(reqs); await pg.click("[data-act='rejected'][data-id='5']"); await pg.wait_for_selector(".dialog")
            await pg.click(".dialog [data-r='1']"); check("queue: reject needs a reason", not posts(reqs, n0))
            await pg.fill("#ss-t", "Not right now"); await pg.click(".dialog [data-r='1']"); await pg.wait_for_timeout(500)
            p_ = posts(reqs, n0); check("queue: reject body", len(p_) >= 1 and p_[0][1].endswith("/mod/requests/5/handle") and json.loads(p_[0][2]) == {"decision": "rejected", "response": "Not right now"}, p_)
            n0 = len(reqs); await pg.click("[data-act='approved'][data-id='6']"); await pg.wait_for_selector(".dialog")
            check("queue: role approval warns the role is given now", "receive the role" in await pg.inner_text(".dialog"))
            await pg.click(".dialog [data-r='1']"); await pg.wait_for_timeout(500)
            p_ = posts(reqs, n0); check("queue: approve with empty note allowed", len(p_) >= 1 and json.loads(p_[0][2]) == {"decision": "approved", "response": ""}, p_)
            n0 = len(reqs); await pg.click("[data-act='approved'][data-id='5']"); await pg.wait_for_selector(".dialog"); await pg.keyboard.press("Escape"); await pg.wait_for_timeout(200)
            check("queue: cancelled dialog sends nothing", not posts(reqs, n0))
            n0 = len(reqs); await pg.select_option("#q-status", "completed"); await pg.wait_for_timeout(400)
            check("queue: status filter sent", any("status=completed" in r[1] for r in reqs[n0:]))
            MODE["caps"] = False; await go(pg, "#/1/ss-queue", "main .empty")
            check("queue: no capability -> clear message, no buttons", "can't answer" in await pg.inner_text("main") and await pg.evaluate("!document.querySelector('[data-act]')"))
            check("staff: no horizontal scroll", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            check("no page errors (staff)", not errs, errs)
            await ctx.close()
        await br.close()
    ok = sum(RES); print(f"\n{ok}/{len(RES)}" + (f"  (harness retries: {len(RETRIES)})" if RETRIES else "")); sys.exit(0 if ok == len(RES) else 1)
asyncio.run(main())

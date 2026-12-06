"""Optional UI test (Playwright + Chromium, MOCKED api): Phase 3b Cases v2 detail/list/export, Warnings v2, escalation panel, staff access.
Run: python tests/ui_smoke_cases_v2.py [screenshot_dir]  - proves the front end only, not the live bot."""
import asyncio, os, sys, time, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_fx_harness as h
from playwright.async_api import async_playwright
OUT = sys.argv[1] if len(sys.argv) > 1 else None
NOW = int(time.time()); DAY = 86400
RES = []
def check(name, cond, extra=""):
    RES.append(bool(cond)); print(("  ok   " if cond else "  FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
XSS = '<img src=x onerror="window.__xss=1">'
ST = {"staff": False, "caps": None, "voided": False, "can_edit_esc": True, "missing": False, "esc": None, "fail_esc": False}
ALL = ["cases.view", "cases.edit", "cases.void", "cases.export", "warnings.remove", "escalation.manage", "actions.low"]
def esc_state():
    if ST["esc"] is None:
        ST["esc"] = {"enabled": True, "rules": [{"threshold": 3, "action": "timeout", "duration": 3600, "description": "Timeout for 1 hour", "duration_text": "1h"}],
                     "limits": {"max_rules": 5, "max_threshold": 20, "max_timeout_days": 28, "actions": ["timeout", "kick", "ban"], "max_expiry_days": 365},
                     "expiry": {"days": 30, "notify": True, "pending": 2}}
    return {**ST["esc"], "can_edit": ST["can_edit_esc"]}
def case_row(n, **k):
    r = {"number": n, "action": "ban", "user_id": "8", "moderator_id": "7", "reason": XSS + "spam", "created_at": NOW - n * 3600, "status": "active", "quick_action": None,
         "permanent": True, "voided": False, "duration": None, "ends_at": None, "source": "dashboard", "target_name": "bob", "moderator_name": "alice"}
    r.update(k); return r
def detail():
    c = case_row(5, voided=ST["voided"], edited_at=NOW - 60, void_reason="dup" if ST["voided"] else None, voided_by="7" if ST["voided"] else None, voided_at=NOW - 30 if ST["voided"] else None)
    return {"case": c, "related": [{"number": 2, "action": "warn", "reason": "older " + XSS, "created_at": NOW - DAY, "status": None, "moderator_id": "7", "moderator_name": "alice", "voided_at": None, "user_id": "8"}],
            "notes": [{"id": 1, "author_id": "7", "author_name": "alice", "content": "<script>window.__xss=2</script>note", "created_at": NOW - 10}],
            "audit": [{"id": 1, "actor_id": "7", "action": "edit", "old_value": "old", "new_value": XSS, "created_at": NOW - 60}],
            "appeal": {"id": 1, "status": "pending", "created_at": NOW - 100, "reviewed_by": None, "reviewed_at": None, "review_note": None},
            "evidence": None if ST["staff"] else [{"id": 9, "filename": "shot<1>.png", "content_type": "image/png", "size": 2048, "note": None, "added_by": "7", "added_at": NOW - 90}],
            "users": h.USERS, "can": {k: (k in (ST["caps"] or ALL)) for k in ("cases.edit", "cases.void", "cases.export", "actions.low")},
            "max_note": 1000, "max_reason": 500, "max_void_reason": 500}
orig = h.body_for
def body(path):
    if path == "/api/session":
        g = {"id": "1", "name": "Zyn HQ", "icon": None, "members": 321}
        if ST["staff"]: g.update(staff_only=True, tier="moderator")
        return {"user": h.USERS["7"], "guilds": [g], "invite": "#", "music_admin": False}
    if path.endswith("/mod/me"): return {"tier": "admin", "tier_label": "Admin", "caps": ST["caps"] if ST["caps"] is not None else ALL}
    if path.endswith("/mod/cases"):
        return {"total": 2, "page": 1, "page_size": 25, "items": [case_row(5), case_row(4, action="warn", voided=True, status=None)], "users": h.USERS, "actions": ["ban", "warn"],
                "statuses": ["active"], "moderators": ["7"], "unknown_moderators": False, "unknown_label": "Unknown / unavailable"}
    if "/mod/cases/" in path and "/evidence/" not in path:
        return {} if ST["missing"] else detail()
    if path.endswith("/mod/warnings"):
        return {"total": 2, "page": 1, "page_size": 25, "active_total": 1, "users": h.USERS,
                "items": [{"id": 11, "user_id": "8", "moderator_id": "7", "reason": XSS, "created_at": NOW - DAY, "expired_at": None, "expires_at": NOW + 29 * DAY},
                          {"id": 10, "user_id": "8", "moderator_id": "7", "reason": "old", "created_at": NOW - 40 * DAY, "expired_at": NOW - 10 * DAY, "expires_at": None}]}
    if path.endswith("/mod/escalation"): return esc_state()
    return orig(path)
h.body_for = body
async def main():
    async with async_playwright() as p:
        br = await p.chromium.launch()
        for w, hh in ((1440, 900), (768, 900), (390, 800)):
            ctx = await br.new_context(viewport={"width": w, "height": hh}); pg = await ctx.new_page(); errs = []; reqs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.on("request", lambda r: reqs.append((r.method, r.url, r.post_data)) if "/api/" in r.url else None)
            await h.install(pg)
            print(f"== {w}px")
            ST.update(staff=False, caps=None, voided=False, can_edit_esc=True, missing=False, esc=None)
            # ---- cases list
            await pg.goto("http://app.test/#/1/cases"); await pg.wait_for_selector("main table"); await pg.wait_for_timeout(500)
            check("list uses the staff-capable /mod/cases", any(u.split("?")[0].endswith("/mod/cases") for _, u, _ in reqs) and not any(u.split("?")[0].endswith("/1/cases") for _, u, _ in reqs))
            check("case number is a link to the detail page", await pg.evaluate("document.querySelector('main table a[href$=\"/cases/5\"]') !== null"))
            check("voided case flagged in list", "Voided" in await pg.inner_text("main table"))
            check("reason HTML escaped in list", await pg.evaluate("window.__xss === undefined && !document.querySelector('main img[src=x]')"))
            check("export buttons visible with cases.export", await pg.evaluate("!document.getElementById('exp').hidden"))
            async with pg.expect_download() as dl:
                await pg.click("[data-export=csv]")
            d = await dl.value
            check("CSV export downloads a file", d.suggested_filename == "cases-1.csv", d.suggested_filename)
            ex = [u for _, u, _ in reqs if "/mod/cases/export" in u]
            check("export request carries format + state", ex and "format=csv" in ex[-1] and "state=all" in ex[-1], str(ex))
            check("no horizontal page scroll (list)", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            # ---- detail
            await pg.click("main table a[href$='/cases/5']"); await pg.wait_for_selector("#case-actions"); await pg.wait_for_timeout(400)
            t = await pg.inner_text("main")
            check("detail route + title", "cases/5" in pg.url and "Case #5" in t)
            check("sidebar still highlights Cases", await pg.evaluate("document.querySelector('nav a[aria-current]').textContent.trim()") == "Cases")
            check("summary: reason, edited, appeal, member", "spam" in t and "edited" in t and "Pending" in t and "bob" in t)
            check("related, notes, evidence, history sections", all(x in t for x in ("Other cases for this member", "#2", "Staff notes on this case", "shot<1>.png", "Change history", "Reason edited")))
            check("HTML/script in reason, note, audit, filename is inert", await pg.evaluate("window.__xss === undefined && !document.querySelector('main img[src=x]') && !document.querySelector('main script')") and "<script>" in t)
            check("evidence link is a download to the evidence route", await pg.evaluate("document.querySelector('a[download]').getAttribute('href').endsWith('/mod/cases/5/evidence/9')"))
            btns = await pg.evaluate("[...document.querySelectorAll('#case-actions .btn')].map(b=>b.textContent.trim())")
            check("buttons: edit, void, take action", btns == ["Edit reason", "Void case", "Take action on this member"], str(btns))
            check("no horizontal page scroll (detail)", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            if OUT: await pg.screenshot(path=os.path.join(OUT, f"case_detail_{w}.png"), full_page=True)
            # edit reason: dialog needs text; posts to edit route
            n0 = len(reqs)
            await pg.click("[data-do=edit]"); await pg.wait_for_selector(".dialog"); await pg.fill("#dlg-r", "better reason"); await pg.click("[data-r='1']"); await pg.wait_for_timeout(500)
            post = [r for r in reqs[n0:] if r[0] == "POST"]
            check("edit posts reason to /edit", post and post[0][1].endswith("/mod/cases/5/edit") and json.loads(post[0][2]) == {"reason": "better reason"}, str(post))
            n0 = len(reqs)
            await pg.click("[data-do=void]"); await pg.wait_for_selector(".dialog"); await pg.click("[data-r='0']"); await pg.wait_for_timeout(200)
            check("cancelling the void dialog sends nothing", not [r for r in reqs[n0:] if r[0] == "POST"])
            await pg.click("[data-do=void]"); await pg.wait_for_selector(".dialog"); await pg.fill("#dlg-r", "duplicate"); await pg.click("[data-r='1']"); await pg.wait_for_timeout(400)
            check("void posts to /void", any(r[0] == "POST" and r[1].endswith("/mod/cases/5/void") for r in reqs[n0:]))
            n0 = len(reqs)
            await pg.fill("#case-note", "a new note"); await pg.click("#case-note-add"); await pg.wait_for_timeout(400)
            post = [r for r in reqs[n0:] if r[0] == "POST"]
            check("note posts content", post and post[0][1].endswith("/mod/cases/5/notes") and json.loads(post[0][2]) == {"content": "a new note"}, str(post))
            # voided state -> restore button, no edit/void
            ST["voided"] = True
            await pg.reload(); await pg.wait_for_selector("#case-actions"); await pg.wait_for_timeout(300)
            btns = await pg.evaluate("[...document.querySelectorAll('#case-actions .btn')].map(b=>b.textContent.trim())")
            check("voided: restore shown, edit/void hidden", "Restore case" in btns and "Edit reason" not in btns and "Void case" not in btns, str(btns))
            check("voided: states the punishment was not undone", "not undone" in await pg.inner_text("main"))
            ST["voided"] = False
            # missing case
            ST["missing"] = True
            await pg.goto("http://app.test/#/1/cases/999"); await pg.wait_for_timeout(500)
            check("unknown case shows an honest message", "Can't show this case" in await pg.inner_text("main") or "Case #999" in await pg.inner_text("main"))
            ST["missing"] = False
            # read-only tier: no buttons
            ST["caps"] = ["cases.view"]
            await pg.goto("http://app.test/#/1/cases/5"); await pg.wait_for_selector("main h1"); await pg.wait_for_timeout(500)
            check("read-only tier: no edit/void/note/take-action controls", await pg.evaluate("!document.querySelector('[data-do]') && !document.getElementById('case-note') && !document.querySelector('#case-actions')"))
            await pg.goto("http://app.test/#/1/cases"); await pg.wait_for_selector("main table"); await pg.wait_for_timeout(400)
            check("no cases.export: export buttons stay hidden", await pg.evaluate("document.getElementById('exp').hidden"))
            ST["caps"] = None
            # ---- warnings
            await pg.goto("http://app.test/#/1/warns"); await pg.wait_for_selector("main table"); await pg.wait_for_timeout(600)
            t = await pg.inner_text("main")
            check("warnings: expiry column + expired pill", "Expires" in t and "Expired" in t)
            check("warnings: reason HTML inert", await pg.evaluate("window.__xss === undefined && !document.querySelector('main img[src=x]')"))
            check("warnings use /mod/warnings", any(u.split("?")[0].endswith("/mod/warnings") for _, u, _ in reqs))
            check("escalation panel rendered", "Automatic escalation" in t and "3" in t and "Timeout for 1 hour" in t and "Warning expiry" in t and "30 day" in t)
            check("link to Moderation Actions", await pg.evaluate("!!document.querySelector('a[href$=\"/mod-actions\"]')"))
            n0 = len(reqs)
            await pg.select_option("select[name=state]", "expired"); await pg.wait_for_timeout(400)
            check("state filter sent", "state=expired" in [u for _, u, _ in reqs[n0:] if "/mod/warnings" in u][-1])
            # remove requires a reason
            n0 = len(reqs)
            await pg.click("[data-w='11']"); await pg.wait_for_selector(".dialog"); await pg.fill("#dlg-r", "mistake"); await pg.click("[data-r='1']"); await pg.wait_for_timeout(400)
            dl_ = [r for r in reqs[n0:] if r[0] == "DELETE"]
            check("remove sends DELETE with reason", dl_ and dl_[0][1].endswith("/mod/warnings/11") and json.loads(dl_[0][2]) == {"reason": "mistake"}, str(dl_))
            # escalation ops
            n0 = len(reqs)
            await pg.fill("#esc-th", "5"); await pg.select_option("#esc-act", "kick"); await pg.click("#esc-add"); await pg.wait_for_timeout(400)
            put = [r for r in reqs[n0:] if r[0] == "PUT"]
            check("add rule PUT", put and json.loads(put[0][2]) == {"op": "add_rule", "threshold": 5, "action": "kick", "duration": None}, str(put))
            n0 = len(reqs)
            await pg.fill("#exp-days", "14"); await pg.click("#exp-save"); await pg.wait_for_timeout(400)
            put = [r for r in reqs[n0:] if r[0] == "PUT"]
            check("expiry PUT", put and json.loads(put[0][2]) == {"op": "expiry", "days": 14, "notify": True}, str(put))
            n0 = len(reqs)
            await pg.click("[data-rm='3']"); await pg.wait_for_timeout(400)
            check("remove rule PUT", any(r[0] == "PUT" and json.loads(r[2]) == {"op": "remove_rule", "threshold": 3} for r in reqs[n0:]))
            n0 = len(reqs)
            await pg.evaluate("document.getElementById('esc-on').click()"); await pg.wait_for_timeout(400)
            check("toggle enable PUT", any(r[0] == "PUT" and json.loads(r[2]).get("op") == "enable" for r in reqs[n0:]))
            check("no horizontal page scroll (warnings)", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            if OUT: await pg.screenshot(path=os.path.join(OUT, f"warnings_{w}.png"), full_page=True)
            ST["can_edit_esc"] = False; ST["caps"] = ["cases.view"]
            await pg.reload(); await pg.wait_for_selector("main table"); await pg.wait_for_timeout(600)
            check("non-admin: settings read-only, no remove buttons", await pg.evaluate("!document.getElementById('esc-add') && !document.querySelector('[data-w]') && !document.querySelector('[data-rm]')") and "Only admins" in await pg.inner_text("main"))
            ST["can_edit_esc"] = True; ST["caps"] = None
            # ---- staff-only session
            ST["staff"] = True
            ctx2 = await br.new_context(viewport={"width": w, "height": hh}); p2 = await ctx2.new_page(); e2 = []; r2 = []
            p2.on("pageerror", lambda e: e2.append(str(e))); p2.on("request", lambda r: r2.append(r.url) if "/api/" in r.url else None)
            await h.install(p2)
            await p2.goto("http://app.test/#/1/cases"); await p2.wait_for_selector("main table"); await p2.wait_for_timeout(600)
            check("staff: Cases opens (no redirect)", "/cases" in p2.url and "mod-overview" not in p2.url)
            if w < 900:
                b = await p2.query_selector("[aria-controls=side]"); await b.click(); await p2.wait_for_timeout(300)
            links = await p2.evaluate("[...document.querySelectorAll('nav a')].map(x=>x.textContent.trim())")
            check("staff sidebar shows Cases + Warnings + Moderation pages", "Cases" in links and "Warnings" in links and "Member Intelligence" in links, str(links))
            check("staff: Moderation group (+ Self-Service from Feature 1)", await p2.evaluate("[...document.querySelectorAll('nav h4')].map(x=>x.textContent.trim())") == ["Self-Service", "Activity", "Announcements", "Roles", "Members", "Automation", "Moderation"])
            check("staff: no admin-only API calls", not any(u.endswith("/api/guilds/1/meta") or u.endswith("/api/guilds/1/overview") or u.split("?")[0].endswith("/1/cases") or u.split("?")[0].endswith("/1/warns") for u in r2), str(r2))
            check("staff: no revoke / undo buttons in list", await p2.evaluate("!document.querySelector('[data-revoke]')"))
            await p2.goto("http://app.test/#/1/cases/5"); await p2.wait_for_selector("main h1"); await p2.wait_for_timeout(500)
            check("staff: detail works, evidence hidden message", "Hidden at your staff level" in await p2.inner_text("main"))
            await p2.goto("http://app.test/#/1/warns"); await p2.wait_for_selector("main table"); await p2.wait_for_timeout(500)
            check("staff: warnings page works", "Automatic escalation" in await p2.inner_text("main"))
            await p2.goto("http://app.test/#/1/levels"); await p2.wait_for_timeout(500)
            check("staff: other admin pages still redirect", "mod-overview" in p2.url)
            ST["staff"] = False
            check(f"no JS errors ({w}px)", not errs and not e2, str(errs + e2))
            await ctx.close(); await ctx2.close()
        await br.close()
    ok = sum(RES); print(f"\n{ok}/{len(RES)} ok"); sys.exit(0 if ok == len(RES) else 1)
asyncio.run(main())

"""Optional UI test (Playwright + Chromium, MOCKED api): Phase 4 Message Manager page.
Run: python tests/ui_smoke_messages.py [screenshot_dir]  - proves the front end only, not the live bot."""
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
ALL = ["messages.view", "messages.delete", "messages.preserve", "messages.settings", "cases.view"]
ST = {"staff": False, "caps": None, "enabled": True, "empty": False, "plan_skip": 0, "result": None}
def msg(i, **k):
    r = {"id": i, "message_id": str(900 + i), "channel_id": "77", "user_id": "8", "author_name": "bob", "content": XSS + f"hello {i}", "original": None, "attachments": [],
         "created_at": NOW - i * 600, "edited_at": None, "deleted_at": None, "deleted_by": None, "preserved": False, "preserved_by": None, "preserved_at": None, "case_number": None, "reason": None}
    r.update(k); return r
def items():
    return [msg(1), msg(2, edited_at=NOW - 60, original="the <b>first</b> version", content="edited text"),
            msg(3, deleted_at=NOW - 30, deleted_by="7"), msg(4, deleted_at=NOW - 20),
            msg(5, preserved=True, preserved_by="7", case_number=12, reason="why", attachments=[{"name": "evil<1>.png", "size": 10}])]
orig = h.body_for
def body(path):
    if path == "/api/session":
        g = {"id": "1", "name": "Zyn HQ", "icon": None, "members": 321}
        if ST["staff"]: g.update(staff_only=True, tier="moderator")
        return {"user": h.USERS["7"], "guilds": [g], "invite": "#", "music_admin": False}
    if path.endswith("/mod/me"): return {"tier": "admin", "tier_label": "Admin", "caps": ST["caps"] if ST["caps"] is not None else ALL}
    if path.endswith("/mod/messages"):
        its = [] if ST["empty"] else items()
        return {"items": its, "total": len(its), "page": 1, "pages": 1, "page_size": 25, "users": h.USERS, "channels": {"77": "general"},
                "settings": {"enabled": ST["enabled"], "retention_days": 14, "updated_by": None, "updated_at": None},
                "stats": {"total": len(its), "oldest": NOW - DAY if its else None, "preserved": 1, "deleted": 2}}
    if path.endswith("/mod/messages/preview"):
        n = 3
        return {"count": n, "deletable": n - ST["plan_skip"], "truncated": False, "limit": 200, "skipped": [{"message_id": "1", "reason": "The bot lacks Manage Messages in #locked."}] * ST["plan_skip"],
                "skipped_count": ST["plan_skip"], "channels": [{"id": "77", "name": "general", "count": n, "problem": None}], "by_user": {"8": n}, "users": h.USERS, "sample": []}
    if path.endswith("/mod/messages/delete"): return ST["result"] or {"code": "ok", "message": "3 deleted. The text of the deleted messages was saved as evidence.", "deleted": 3}
    if path.endswith("/mod/messages/preserve"): return {"ok": True, "preserved": 2, "message": "2 messages saved as evidence."}
    if path.endswith("/mod/messages/release"): return {"ok": True, "released": 1, "message": "1 message released; normal retention applies again."}
    if path.endswith("/mod/messages/settings"): return {"ok": True, "settings": {"enabled": True, "retention_days": 30}}
    if path.endswith("/mod/messages/clear"): return {"ok": True, "removed": 5}
    return orig(path)
h.body_for = body
def posts(reqs, n0, suffix): return [r for r in reqs[n0:] if r[0] in ("POST", "PUT") and r[1].endswith(suffix)]
async def main():
    async with async_playwright() as p:
        br = await p.chromium.launch()
        for w, hh in ((1440, 900), (768, 900), (390, 800)):
            ctx = await br.new_context(viewport={"width": w, "height": hh}); pg = await ctx.new_page(); errs = []; reqs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.on("request", lambda r: reqs.append((r.method, r.url, r.post_data)) if "/api/" in r.url else None)
            await h.install(pg)
            print(f"== {w}px")
            ST.update(staff=False, caps=None, enabled=True, empty=False, plan_skip=0, result=None)
            await pg.goto("http://app.test/#/1/mod-messages"); await pg.wait_for_selector("main table"); await pg.wait_for_timeout(500)
            t = await pg.inner_text("main")
            check("page title + sidebar highlight", "Message Manager" in t and await pg.evaluate("document.querySelector('nav a[aria-current]').textContent.trim()") == "Message Manager")
            check("no 'not implemented' placeholder any more", "Not implemented yet" not in t and "Arrives in phase" not in t)
            check("settings panel: On, retention, stats", "Message log" in t and "Recording messages" in t and "14" in t and "saved as evidence" in t)
            check("rows: edited / deleted by staff / deleted / evidence+case link", all(x in t for x in ("Edited", "Deleted by staff", "Evidence", "case #12")) and await pg.evaluate("!!document.querySelector('a[href$=\"/cases/12\"]')"))
            check("original version of an edit available", "Original version" in t)
            check("attachments: names only + 'not stored' note", "evil<1>.png" in t and "not stored" in t)
            check("channel name shown", "#general" in t)
            check("HTML in message/original/attachment is inert", await pg.evaluate("window.__xss === undefined && !document.querySelector('main img[src=x]') && !document.querySelector('#tbl b, #tbl img')"))
            check("member name links to the profile", await pg.evaluate("!!document.querySelector('a[href$=\"/mod-members/8\"]')"))
            check("no horizontal page scroll", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            if OUT: await pg.screenshot(path=os.path.join(OUT, f"messages_{w}.png"), full_page=True)
            # bar state
            check("bar: delete/preserve disabled until something is selected", await pg.evaluate("document.getElementById('mm-del').disabled && document.getElementById('mm-pres').disabled"))
            # filters
            n0 = len(reqs)
            await pg.fill("#tb [name=q]", "needle"); await pg.press("#tb [name=q]", "Enter"); await pg.wait_for_timeout(400)
            await pg.select_option("#tb [name=state]", "deleted"); await pg.wait_for_timeout(300)
            await pg.fill("#tb [name=fd]", "2026-11-01"); await pg.wait_for_timeout(300)
            u = [r[1] for r in reqs[n0:] if r[1].split("?")[0].endswith("/mod/messages")][-1]
            check("filters are sent (text, state, from as unix seconds)", "q=needle" in u and "state=deleted" in u and "from=" in u and "from=&" not in u, u)
            await pg.fill("#tb [name=q]", ""); await pg.press("#tb [name=q]", "Enter"); await pg.select_option("#tb [name=state]", "all"); await pg.fill("#tb [name=fd]", ""); await pg.wait_for_timeout(500)
            # select + delete flow
            await pg.click("#mm-all"); await pg.wait_for_timeout(100)
            check("select page enables the actions and counts", await pg.evaluate("!document.getElementById('mm-del').disabled") and "5 selected" in await pg.inner_text("#mm-sel"))
            n0 = len(reqs)
            await pg.click("#mm-del"); await pg.wait_for_selector(".dialog"); await pg.wait_for_timeout(200)
            pre = posts(reqs, n0, "/mod/messages/preview")
            check("delete first asks for a preview (only not-yet-deleted ids)", pre and sorted(json.loads(pre[0][2])["ids"]) == ["901", "902", "905"], str(pre))
            dt = await pg.inner_text(".dialog")
            check("dialog explains: count, evidence saved first, members", "3 of 3" in dt and "saved as evidence first" in dt and "bob" in dt)
            await pg.click("[data-r='1']"); await pg.wait_for_timeout(200)
            check("confirm without a reason is blocked inline, nothing sent", await pg.is_visible("#mm-err") and not posts(reqs, n0, "/mod/messages/delete"))
            await pg.click("[data-r='0']"); await pg.wait_for_timeout(200)
            check("cancel sends nothing", not posts(reqs, n0, "/mod/messages/delete"))
            await pg.click("#mm-del"); await pg.wait_for_selector(".dialog"); await pg.fill("#mm-r", "spam run"); await pg.fill("#mm-c", "abc"); await pg.click("[data-r='1']"); await pg.wait_for_timeout(150)
            check("non-numeric case number rejected inline", "number" in await pg.inner_text("#mm-err") and not posts(reqs, n0, "/mod/messages/delete"))
            await pg.fill("#mm-c", "12"); await pg.click("[data-r='1']"); await pg.wait_for_timeout(500)
            d = posts(reqs, n0, "/mod/messages/delete")
            b = json.loads(d[0][2]) if d else {}
            check("delete posts ids + reason + case + confirm + confirm_count", d and b.get("reason") == "spam run" and b.get("case_number") == 12 and b.get("confirm") is True and b.get("confirm_count") == 3 and sorted(b.get("ids", [])) == ["901", "902", "905"], str(b))
            check("success toast + list reloaded", "3 deleted" in await pg.inner_text("#toasts"))
            # skipped messages are listed
            ST["plan_skip"] = 1; ST["result"] = {"code": "partial", "message": "2 deleted, 1 skipped. The text of the deleted messages was saved as evidence.", "deleted": 2}
            await pg.click("#mm-all"); await pg.click("#mm-del"); await pg.wait_for_selector(".dialog")
            check("dialog lists messages the bot can't delete, with the reason", "can't be deleted" in await pg.inner_text(".dialog") and "Manage Messages" in await pg.inner_text(".dialog"))
            await pg.fill("#mm-r", "x"); await pg.click("[data-r='1']"); await pg.wait_for_timeout(500)
            check("partial result is shown as an error-styled toast with counts", await pg.evaluate("!!document.querySelector('#toasts .toast.err')") and "1 skipped" in await pg.inner_text("#toasts"))
            ST["plan_skip"] = 0; ST["result"] = None
            # preserve
            await pg.reload(); await pg.wait_for_selector("main table"); await pg.wait_for_timeout(400)
            n0 = len(reqs)
            await pg.click("[data-sel='901']"); await pg.click("#mm-pres"); await pg.wait_for_selector(".dialog")
            await pg.fill("#mm-r", "for the case"); await pg.fill("#mm-c", "7"); await pg.click("[data-r='1']"); await pg.wait_for_timeout(500)
            d = posts(reqs, n0, "/mod/messages/preserve"); b = json.loads(d[0][2]) if d else {}
            check("preserve posts ids + note + case (reason optional)", d and b == {"ids": ["901"], "reason": "for the case", "case_number": 7}, str(b))
            # release
            n0 = len(reqs)
            await pg.click("[data-rel='905']"); await pg.wait_for_selector(".dialog"); await pg.fill("#mm-r", "case closed"); await pg.click("[data-r='1']"); await pg.wait_for_timeout(500)
            d = posts(reqs, n0, "/mod/messages/release"); b = json.loads(d[0][2]) if d else {}
            check("release posts id + reason", d and b == {"ids": ["905"], "reason": "case closed"}, str(b))
            # purge
            n0 = len(reqs)
            await pg.click("#mm-purge"); await pg.wait_for_timeout(300)
            check("purge without any filter is refused client-side", not posts(reqs, n0, "/mod/messages/preview") and "at least one filter" in await pg.inner_text("#toasts"))
            await pg.fill("#tb [name=user]", "8"); await pg.press("#tb [name=user]", "Enter"); await pg.wait_for_timeout(400)
            await pg.click("#mm-purge"); await pg.wait_for_selector(".dialog"); await pg.fill("#mm-r", "purge bob"); await pg.click("[data-r='1']"); await pg.wait_for_timeout(500)
            pv = posts(reqs, n0, "/mod/messages/preview"); d = posts(reqs, n0, "/mod/messages/delete")
            fb = json.loads(d[0][2]) if d else {}
            check("purge previews then deletes by filter with confirm_count", pv and json.loads(pv[0][2])["filter"]["user"] == "8" and d and fb["filter"]["user"] == "8" and fb["confirm_count"] == 3 and "ids" not in fb, str(fb))
            await pg.fill("#tb [name=user]", ""); await pg.press("#tb [name=user]", "Enter"); await pg.wait_for_timeout(300)
            # settings (admin)
            n0 = len(reqs)
            await pg.fill("#mm-days", "30"); await pg.click("#mm-save"); await pg.wait_for_timeout(400)
            d = posts(reqs, n0, "/mod/messages/settings")
            check("retention save sends PUT retention_days", d and d[0][0] == "PUT" and json.loads(d[0][2]) == {"retention_days": 30})
            await pg.click("#mm-clear"); await pg.wait_for_selector(".dialog"); await pg.click("[data-r='0']"); await pg.wait_for_timeout(200)
            check("erase log: cancel sends nothing", not posts(reqs, n0, "/mod/messages/clear"))
            await pg.click("#mm-clear"); await pg.wait_for_selector(".dialog"); await pg.click("[data-r='1']"); await pg.wait_for_timeout(400)
            d = posts(reqs, n0, "/mod/messages/clear")
            check("erase log sends confirm:true", d and json.loads(d[0][2]) == {"confirm": True})
            # off state: enabling asks first
            ST["enabled"] = False
            await pg.reload(); await pg.wait_for_selector("main table"); await pg.wait_for_timeout(400)
            check("off state says nothing is recorded", "Nothing is stored while this is off" in await pg.inner_text("main"))
            n0 = len(reqs)
            await pg.evaluate("document.getElementById('mm-on').click()"); await pg.wait_for_selector(".dialog"); await pg.click("[data-r='0']"); await pg.wait_for_timeout(300)
            check("enabling: cancel keeps it off and sends nothing", not posts(reqs, n0, "/mod/messages/settings") and not await pg.evaluate("document.getElementById('mm-on').checked"))
            await pg.evaluate("document.getElementById('mm-on').click()"); await pg.wait_for_selector(".dialog"); await pg.click("[data-r='1']"); await pg.wait_for_timeout(400)
            d = posts(reqs, n0, "/mod/messages/settings")
            check("enabling confirmed sends enabled:true", d and json.loads(d[0][2]) == {"enabled": True})
            ST["enabled"] = True
            # empty
            ST["empty"] = True; ST["enabled"] = False
            await pg.reload(); await pg.wait_for_selector("main .empty"); await pg.wait_for_timeout(300)
            check("empty state is honest about the opt-in", "No messages found" in await pg.inner_text("main") and "if it is off, nothing is recorded" in await pg.inner_text("main"))
            ST["empty"] = False; ST["enabled"] = True
            # tiers
            ST["caps"] = ["messages.view"]
            await pg.reload(); await pg.wait_for_selector("main table"); await pg.wait_for_timeout(400)
            check("view-only tier: no delete / preserve / purge / settings / release controls", await pg.evaluate("!document.getElementById('mm-del') && !document.getElementById('mm-pres') && !document.getElementById('mm-purge') && !document.getElementById('mm-on') && !document.getElementById('mm-save') && !document.querySelector('[data-rel]')"))
            check("view-only tier says only an admin can change settings", "only an administrator can change these settings" in await pg.inner_text("main"))
            ST["caps"] = ["messages.view", "messages.preserve"]
            await pg.reload(); await pg.wait_for_selector("main table"); await pg.wait_for_timeout(400)
            check("preserve-only tier: preserve but no delete", await pg.evaluate("!!document.getElementById('mm-pres') && !document.getElementById('mm-del')"))
            ST["caps"] = None
            # staff-only session (no /meta): channel filter falls back to an ID box
            ST["staff"] = True
            await pg.goto("http://app.test/#/1/mod-messages"); await pg.reload(); await pg.wait_for_selector("main table"); await pg.wait_for_timeout(500)
            check("staff-only session: page works, channel filter is an ID box", await pg.evaluate("!!document.querySelector('#tb input[name=channel]') && !document.querySelector('#tb select[name=channel]')"))
            ST["staff"] = False
            # deep link from a profile pre-fills the member filter
            n0 = len(reqs)
            await pg.goto("http://app.test/#/1/mod-messages/8"); await pg.reload(); await pg.wait_for_selector("main table"); await pg.wait_for_timeout(600)
            check("deep link /mod-messages/<id> filters by that member", any("user=8" in r[1] for r in reqs[n0:] if r[1].split("?")[0].endswith("/mod/messages")))
            check(f"no JS errors at {w}px", not errs, str(errs))
            await ctx.close()
        await br.close()
    ok = sum(RES); print(f"{ok}/{len(RES)} ok"); sys.exit(0 if ok == len(RES) else 1)
asyncio.run(main())

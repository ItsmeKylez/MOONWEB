"""Optional UI smoke test for the Cases page (needs Playwright + Chromium).

Serves web/static with a MOCKED /api (no bot, no Discord) and drives the real
app.js: filters, pagination, status badges, buttons only for active
punishments, confirmation + reason, double-submit guard, error refresh.

Run:  python tests/ui_smoke_cases.py [screenshot_dir]
This proves the front end, NOT the live bot or Discord.
"""
import asyncio, json, os, sys, time, http.server, threading, functools
from urllib.parse import urlparse, parse_qs
from playwright.async_api import async_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC = os.path.join(ROOT, "web", "static")
OUT = sys.argv[1] if len(sys.argv) > 1 else None
NOW = int(time.time())
BIG = "1234567890123456789"

def case(n, action, uid, mod, reason, status=None, **k):
    r = dict(number=n, action=action, user_id=uid, moderator_id=mod, reason=reason, duration=None,
             created_at=NOW - n * 3600, source="bot", status=status, ends_at=None, resolved_at=None,
             resolved_by_case=None, target_name=None, moderator_name=None, channel_id=None,
             channel_name=None, quick_action=None, permanent=False, voided=False)
    r.update(k)
    return r

ITEMS = [
    case(9, "voice_disconnect", "45", None, "disruptive", source="audit", channel_name="General"),
    case(8, "timeout", "44", "7", "too loud", "active", duration=3600, ends_at=NOW + 3000, quick_action="untimeout"),
    case(7, "ban", BIG, "7", "scam links", "active", permanent=True, quick_action="unban"),
    case(6, "kick", "43", None, "being rude", source="audit"),
    case(5, "tempban", "42", "8", "raid", "expired", duration=600, ends_at=NOW - 100),
    case(4, "unban", "41", "7", "appeal", source="dashboard"),
    case(3, "ban", "41", "8", "old", "reverted", permanent=True, resolved_by_case=4, resolved_at=NOW - 500),
    case(2, "timeout", "40", "8", "x", "ended", duration=60, ends_at=NOW - 9000),
]
USERS = {"7": {"id": "7", "name": "alice", "avatar": None}, "8": {"id": "8", "name": "bob", "avatar": None},
         "45": {"id": "45", "name": "vc user", "avatar": None}, "44": {"id": "44", "name": "loud", "avatar": None},
         BIG: {"id": BIG, "name": "bigid", "avatar": None}, "43": {"id": "43", "name": "rude", "avatar": None},
         "42": {"id": "42", "name": "raider", "avatar": None}, "41": {"id": "41", "name": "appealer", "avatar": None},
         "40": {"id": "40", "name": "tmp", "avatar": None}}
CALLS, REVOKES = [], []
state = {"mode": "ok"}

def cases_payload(q):
    items = [dict(i) for i in ITEMS]
    if q.get("action"): items = [i for i in items if i["action"] == q["action"][0]]
    if q.get("status"): items = [i for i in items if i["status"] == q["status"][0]]
    if q.get("moderator") == ["unknown"]: items = [i for i in items if i["moderator_id"] is None]
    elif q.get("moderator"): items = [i for i in items if i["moderator_id"] == q["moderator"][0]]
    if q.get("q"): items = [i for i in items if q["q"][0].lower() in (i["reason"] or "").lower()]
    size = int(os.environ.get("PAGE_SIZE", "25")); page = int(q.get("page", ["1"])[0])
    return {"total": len(items), "page": page, "page_size": size, "items": items[(page-1)*size:page*size],
            "users": USERS, "actions": [], "statuses": [], "moderators": ["7", "8"],
            "unknown_moderators": True, "unknown_label": "Unknown / unavailable"}

async def main():
    async with async_playwright() as pw:
        br = await pw.chromium.launch()
        results = []
        def check(name, cond):
            results.append(bool(cond)); print("  ok  " if cond else "  FAIL", name)

        for width in (1440, 390):
            ctx = await br.new_context(viewport={"width": width, "height": 900}, device_scale_factor=1)
            page = await ctx.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            async def handle(route):
                req = route.request; u = urlparse(req.url); path = u.path; q = parse_qs(u.query)
                if path.startswith("/api/"):
                    CALLS.append((req.method, path, u.query))
                    body = {"error": "x"}; status = 200
                    if path == "/api/session":
                        body = {"user": {"id": "7", "name": "alice", "avatar": None},
                                "guilds": [{"id": "1", "name": "G", "icon": None, "members": 3}], "invite": "#"}
                    elif path.endswith("/meta"):
                        body = {"guild": {"id": "1", "name": "G", "icon": None, "members": 3}, "roles": [], "channels": [],
                                "categories": [], "log_categories": [], "priorities": [], "schema": {"sections": {}, "nav": []}}
                    elif path.endswith("/cases"):
                        body = cases_payload(q)
                    elif "/revoke" in path:
                        await asyncio.sleep(0.25)
                        REVOKES.append(json.loads(req.post_data or "{}"))
                        if state["mode"] == "conflict":
                            body, status = {"ok": False, "error": "That punishment is no longer active (reverted)."}, 409
                        else:
                            body = {"ok": True, "case_number": 10, "message": "ok"}
                    else:
                        body = {}
                    await route.fulfill(status=status, content_type="application/json", body=json.dumps(body))
                else:
                    await route.continue_()
            # serve static through a local server (index.html + app.js + style.css)
            await page.route("**/*", handle)
            handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=STATIC)
            handler.log_message = lambda *a, **k: None
            srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{srv.server_address[1]}"
            async def static(route):
                u = urlparse(route.request.url)
                if u.path.startswith("/api/"): return await handle(route)
                path = "/index.html" if u.path == "/" else u.path.replace("/static/", "/")
                if u.hostname in ("fonts.googleapis.com", "fonts.gstatic.com"): return await route.abort()
                f = os.path.join(STATIC, path.lstrip("/"))
                if os.path.isfile(f):
                    ct = {"js": "text/javascript", "css": "text/css", "html": "text/html"}.get(f.rsplit(".", 1)[-1], "text/plain")
                    return await route.fulfill(status=200, content_type=ct, body=open(f, "rb").read())
                await route.fulfill(status=404, body="")
            await page.unroute("**/*"); await page.route("**/*", static)

            print(f"viewport {width}px")
            await page.goto("http://app.test/#/1/cases"); 
            await page.wait_for_selector("table", timeout=8000)
            await page.wait_for_timeout(500)
            text = await page.inner_text("main, body")
            btn_unban = await page.locator("[data-revoke]").count()
            check("renders 8 case rows", await page.locator("tbody tr").count() == 8)
            check("exactly 2 quick-action buttons (active ban + active timeout)", btn_unban == 2)
            check("button labels: Unban + Remove timeout", await page.locator("button:text-is('Unban')").count() == 1 and await page.locator("button:text-is('Remove timeout')").count() == 1)
            counts = [await page.locator(f"tbody tr:has-text('#{n}') [data-revoke]").count() for n in (9, 6, 5, 4, 3, 2)]
            check("no button on kick / expired / reverted / ended / unban / voice rows", not any(counts))
            check("kick row says it can't be undone (no fake Unkick)", await page.locator("tbody tr:has-text('#6') :text('Can')").count() >= 1 and "Unkick" not in text)
            check("unknown moderator printed, not invented", text.count("Unknown / unavailable") >= 2)
            check("64-bit id resolves to the name (no rounding)", "bigid" in text)
            check("status labels shown", all(w in text for w in ("Active", "Expired", "Reverted", "Ended")))
            check("voice channel shown for the disconnect", "General" in text)
            check("source shown (audit log / dashboard)", "audit log" in text and "dashboard" in text)
            ov = await page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
            check("no horizontal page overflow", ov <= 1)
            if OUT: await page.screenshot(path=os.path.join(OUT, f"cases_{width}.png"), full_page=True)

            # filters hit the API with the right params
            CALLS.clear()
            await page.select_option("select[name=action]", "kick"); await page.wait_for_timeout(300)
            check("action filter sent + re-render", any("action=kick" in c[2] for c in CALLS) and await page.locator("tbody tr").count() == 1)
            await page.click("[data-clear]"); await page.wait_for_timeout(300)
            await page.select_option("select[name=moderator]", "unknown"); await page.wait_for_timeout(300)
            check("moderator=unknown filter", any("moderator=unknown" in c[2] for c in CALLS) and await page.locator("tbody tr").count() == 2)
            await page.click("[data-clear]"); await page.wait_for_timeout(300)
            await page.fill("input[name=from]", "2026-11-01"); await page.press("input[name=from]", "Enter"); await page.wait_for_timeout(300)
            check("date range + tz offset sent", any("from=2026-11-01" in c[2] and "tz=" in c[2] for c in CALLS))
            await page.click("[data-clear]"); await page.wait_for_timeout(300)
            await page.click("tbody tr:has-text('#7') [data-member]"); await page.wait_for_timeout(300)
            check("clicking a member sets the member filter", await page.input_value("input[name=member]") == BIG)
            await page.click("[data-clear]"); await page.wait_for_timeout(300)

            # cancel -> nothing sent
            REVOKES.clear()
            await page.click("tbody tr:has-text('#7') [data-revoke]")
            check("confirmation dialog opens with optional reason", await page.locator(".dialog textarea").count() == 1 and "Reason (optional)" in await page.inner_text(".dialog"))
            await page.click(".dialog [data-r='0']"); await page.wait_for_timeout(200)
            check("cancel sends nothing", not REVOKES)
            # confirm with reason + double click
            await page.click("tbody tr:has-text('#7') [data-revoke]")
            await page.fill(".dialog textarea", "  second chance ")
            await page.click(".dialog [data-r='1']")
            await page.wait_for_timeout(60)
            await page.evaluate("document.querySelector('tbody tr [data-revoke]') && document.querySelector('[data-revoke=\"7\"]') && document.querySelector('[data-revoke=\"7\"]').click()")
            await page.wait_for_timeout(700)
            check("exactly one POST with the trimmed reason", len(REVOKES) == 1 and REVOKES[0] == {"reason": "second chance"})
            check("POST goes to the case revoke route", any(c[0] == "POST" and c[1] == "/api/guilds/1/cases/7/revoke" for c in CALLS))
            check("success toast + list refreshed", "Unbanned" in await page.inner_text("#toasts") and any(c[0] == "GET" for c in CALLS[-3:]))
            # conflict path
            state["mode"] = "conflict"; REVOKES.clear()
            await page.click("tbody tr:has-text('#8') [data-revoke]")
            await page.click(".dialog [data-r='1']"); await page.wait_for_timeout(700)
            check("409 shows the server's message", "no longer active" in await page.inner_text("#toasts"))
            state["mode"] = "ok"
            # Escape closes dialog
            await page.click("tbody tr:has-text('#8') [data-revoke]")
            await page.keyboard.press("Escape"); await page.wait_for_timeout(150)
            check("Escape closes the dialog without sending", await page.locator(".dialog").count() == 0 and not REVOKES[1:])
            check("no JavaScript errors", not errors)
            if errors: print(errors)
            srv.shutdown(); await ctx.close()
        await br.close()
        print(f"\n{sum(results)} ok, {len(results) - sum(results)} failed")
        sys.exit(0 if all(results) else 1)

asyncio.run(main())

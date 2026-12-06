"""Optional UI test (Playwright + Chromium, MOCKED api): Moderation Actions page (phase 3a).
Run: python tests/ui_smoke_actions.py [screenshot_dir]  - proves the front end only, not the live bot."""
import asyncio, json, os, sys, time
from urllib.parse import urlparse, parse_qs
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_fx_harness as h
from playwright.async_api import async_playwright
OUT = sys.argv[1] if len(sys.argv) > 1 else None
RES = []
def check(name, cond, extra=""):
    RES.append(bool(cond)); print(("  ok   " if cond else "  FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
XSS = '<img src=x onerror="window.__xss=1">'
G = lambda key, label, group, **k: {"key": key, "label": label, "group": group, "cap": "actions.low", "help": f"Help for {label}.", "reason": "required",
                                    "duration": "none", "params": [], "bulk": True, "member_required": True, "danger": False, "max_duration": 2419200, **k}
ALL = [G("warn", "Warn", "Warnings"), G("unwarn", "Remove a warning", "Warnings", reason="optional", params=["warn_id"], bulk=False),
       G("timeout", "Timeout", "Timeouts", duration="required"), G("untimeout", "Remove timeout", "Timeouts", reason="optional"),
       G("kick", "Kick", "Removal", danger=True), G("ban", "Ban", "Removal", params=["delete_hours"], danger=True),
       G("tempban", "Temporary ban", "Removal", duration="required", params=["delete_hours"], danger=True),
       G("role_add", "Add a role", "Roles & nicknames", reason="optional", params=["role"]), G("nickname", "Change nickname", "Roles & nicknames", reason="optional", params=["nickname"], bulk=False),
       G("quarantine", "Quarantine", "Quarantine", duration="optional")]
LOW = [a for a in ALL if a["key"] in ("warn", "timeout", "nickname")]
ST = {"cat": "full", "forbid": False, "stale": False, "reqs": []}
def catalog():
    if ST["cat"] == "low": return {"actions": LOW, "bulk": False, "max_targets": 25, "roles": [], "quarantine_role": None, "dm_default": False, "bot_perms": {"ban_members": True}}
    return {"actions": ALL, "bulk": True, "max_targets": 25, "roles": [{"id": "50", "name": "VIP <b>", "position": 5}, {"id": "51", "name": "Low", "position": 2}],
            "quarantine_role": {"id": "14", "name": "Quarantine"}, "dm_default": True, "bot_perms": {"ban_members": False, "kick_members": True}}
MEMBERS = [{"id": "1100000000000000001", "name": XSS + "Alice", "in_server": True}, {"id": "1100000000000000002", "name": "bob", "in_server": True},
           {"id": "1100000000000000099", "name": "higher", "in_server": True}]
def plan_for(body):
    if not (body.get("reason") or "").strip() and next(a for a in ALL if a["key"] == body["action"])["reason"] == "required":
        return {"ok": False, "error": "A reason is required for this action (at least 3 characters).", "targets": []}
    ts = [{"user_id": t, "name": next((m["name"] for m in MEMBERS if m["id"] == t), t), "ok": t != "1100000000000000099", "code": "ok" if t != "1100000000000000099" else "hierarchy",
           "problem": None if t != "1100000000000000099" else "That member's highest role is equal to or above yours.", "summary": f"Do {body['action']}"} for t in body["targets"]]
    el = sum(t["ok"] for t in ts)
    return {"ok": True, "error": None, "label": next(a for a in ALL if a["key"] == body["action"])["label"], "targets": ts, "eligible": el, "skipped": len(ts) - el,
            "danger": next(a for a in ALL if a["key"] == body["action"])["danger"], "bulk": len(ts) > 1}
orig = h.body_for
def session(): return {"user": h.USERS["7"], "guilds": [{"id": "1", "name": "Zyn HQ", "icon": None, "members": 321, "staff_only": False}], "invite": "#", "music_admin": False}
async def route(r):
    u = urlparse(r.request.url); p = u.path
    if p == "/api/session": return await r.fulfill(status=200, content_type="application/json", body=json.dumps(session()))
    if not p.startswith("/api/guilds/1/mod/") : return await r.fallback()
    def js(obj, status=200): return r.fulfill(status=status, content_type="application/json", body=json.dumps(obj))
    if p.endswith("/mod/actions") and r.request.method == "GET":
        return await (js({"error": "Your staff level doesn't allow this."}, 403) if ST["forbid"] else js(catalog()))
    if p.endswith("/mod/members"):
        q = (parse_qs(u.query).get("q") or [""])[0].lower()
        return await js({"total": 3, "page": 1, "page_size": 25, "items": [m for m in MEMBERS if q in m["name"].lower() or q == m["id"]], "users": {}})
    if p.endswith("/mod/actions/context"):
        uid = parse_qs(u.query)["user"][0]
        return await js({"member": {"id": uid, "name": "Preset Pat"}, "in_server": True, "warnings": [{"id": 7, "reason": "first <b>warn</b>", "created_at": int(time.time())}, {"id": 9, "reason": "second", "created_at": int(time.time())}]})
    if p.endswith("/mod/actions/preview"):
        body = json.loads(r.request.post_data); ST["reqs"].append(("preview", body)); return await js(plan_for(body))
    if p.endswith("/mod/actions/execute"):
        body = json.loads(r.request.post_data); ST["reqs"].append(("execute", body))
        if ST["stale"]: return await js({"ok": False, "code": "stale", "error": "The list changed since the preview (1 member(s) can be actioned now). Preview again.", "results": [], "summary": {}}, 409)
        pl = plan_for(body); res = []
        for t in pl["targets"]:
            res.append({**t, "applied": t["ok"], "message": f"Done. Case #12." if t["ok"] else t["problem"], "case_number": 12 if t["ok"] else None, "warnings": ["Automatic escalation: Timeout (case #13)."] if t["ok"] and body["action"] == "warn" else []})
        return await js({"ok": True, "code": "ok", "error": None, "results": res, "summary": {"applied": pl["eligible"], "failed": 0, "skipped": pl["skipped"]}})
    return await r.fallback()
async def main():
    async with async_playwright() as p:
        br = await p.chromium.launch()
        for w, hh in ((1440, 900), (768, 900), (390, 800)):
            ctx = await br.new_context(viewport={"width": w, "height": hh}); pg = await ctx.new_page(); errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            await h.install(pg); await pg.route("**/*", route)
            print(f"== {w}px")
            ST.update(cat="full", forbid=False, stale=False, reqs=[])
            await pg.goto("http://app.test/#/1/mod-actions"); await pg.wait_for_selector("#maf"); await pg.wait_for_timeout(500)
            t = await pg.inner_text("main")
            check("page renders (not the old placeholder)", "Moderation Actions" in t and "Not implemented yet" not in t and "Preview" in t)
            groups = await pg.evaluate("[...document.querySelectorAll('select[name=action] optgroup')].map(o=>o.label)")
            check("actions grouped", groups == ["Warnings", "Timeouts", "Removal", "Roles & nicknames", "Quarantine"], str(groups))
            check("missing bot permission is shown up front", "ban members" in (await pg.inner_text(".ma-banner")).lower())
            check("DM box starts from the server setting", await pg.is_checked("input[name=dm]"))
            check("sidebar highlights Moderation Actions", await pg.evaluate("document.querySelector('nav a[aria-current]').textContent.trim()") == "Moderation Actions")
            await pg.select_option("select[name=action]", "timeout"); check("timeout: duration field", await pg.locator("input[name=duration]").count() == 1)
            await pg.select_option("select[name=action]", "ban"); check("ban: delete-messages select", await pg.locator("select[name=delete_hours]").count() == 1 and await pg.locator("input[name=duration]").count() == 0)
            await pg.select_option("select[name=action]", "role_add"); check("role action: role select, names escaped", await pg.locator("select[name=role] option").count() == 2 and "VIP <b>" in await pg.inner_text("select[name=role]"))
            await pg.select_option("select[name=action]", "quarantine"); check("quarantine: optional duration", "(optional)" in await pg.inner_text("#ma-extra"))
            await pg.select_option("select[name=action]", "timeout")
            await pg.click("#ma-prev"); await pg.wait_for_timeout(300)
            check("preview with nobody selected is refused with a toast", "at least one member" in (await pg.inner_text("#toasts")).lower() and not ST["reqs"])
            await pg.fill("#ma-q", "a"); await pg.wait_for_timeout(500); check("1 character does not search", await pg.is_hidden("#ma-pick"))
            await pg.fill("#ma-q", "ali"); await pg.wait_for_selector("#ma-pick [data-add]")
            check("search results escaped (no injected element)", await pg.evaluate("window.__xss === undefined && !document.querySelector('#ma-pick img[src=x]')") and "<img" in await pg.inner_text("#ma-pick"))
            await pg.click("#ma-pick [data-add]"); await pg.fill("#ma-q", "bob"); await pg.wait_for_selector("#ma-pick [data-add]"); await pg.click("#ma-pick [data-add]")
            await pg.fill("#ma-q", "higher"); await pg.wait_for_selector("#ma-pick [data-add]"); await pg.click("#ma-pick [data-add]")
            check("three chips", await pg.locator(".ma-chip").count() == 3)
            await pg.fill("#ma-q", "11000000000000000444"); await pg.keyboard.press("Enter"); await pg.wait_for_timeout(200)
            check("pasting a user ID + Enter adds a chip", await pg.locator(".ma-chip").count() == 4)
            await pg.click(".ma-chip:last-child [data-rm]"); check("× removes a chip", await pg.locator(".ma-chip").count() == 3)
            await pg.click("#ma-prev"); await pg.wait_for_selector("#ma-out:not([hidden])")
            check("missing duration/reason is reported inline, nothing run", "reason is required" in (await pg.inner_text("#ma-out")).lower() and await pg.locator("#ma-run").count() == 0)
            await pg.fill("input[name=duration]", "2h"); await pg.fill("textarea[name=reason]", "spamming links"); await pg.click("#ma-prev"); await pg.wait_for_selector("#ma-run")
            t = await pg.inner_text("#ma-out")
            check("preview lists every member with verdict + reason for skips", "WILL APPLY" in t.upper() and "WILL SKIP" in t.upper() and "equal to or above yours" in t and "2 will apply" in t and "Nothing has happened yet" in t)
            check("preview sent the exact form data (ids as strings, params, reason, dm)", ST["reqs"][-1][1] == {"action": "timeout", "targets": ["1100000000000000001", "1100000000000000002", "1100000000000000099"], "params": {"duration": "2h"}, "reason": "spamming links", "dm": True}, str(ST["reqs"][-1]))
            check("run button names the action and the count", "2 members" in await pg.inner_text("#ma-run"))
            await pg.fill("textarea[name=reason]", "changed my mind"); await pg.wait_for_timeout(100)
            check("editing the form invalidates the preview (no run button)", await pg.locator("#ma-run").count() == 0 and await pg.is_hidden("#ma-out"))
            await pg.click("#ma-prev"); await pg.wait_for_selector("#ma-run"); await pg.click("#ma-run"); await pg.wait_for_selector("[role=alertdialog]")
            check("confirmation dialog before anything runs", "2 members" in await pg.inner_text("[role=alertdialog] h3") and not [r for r in ST["reqs"] if r[0] == "execute"])
            await pg.click("[role=alertdialog] [data-r='0']"); await pg.wait_for_timeout(200)
            check("cancel -> nothing executed", not [r for r in ST["reqs"] if r[0] == "execute"])
            await pg.click("#ma-run"); await pg.wait_for_selector("[role=alertdialog]"); await pg.click("[role=alertdialog] [data-r='1']"); await pg.wait_for_selector("#ma-out h3:has-text('Result')")
            ex = [r for r in ST["reqs"] if r[0] == "execute"]
            check("execute sent once, with confirm:true and confirm_count = members that will apply", len(ex) == 1 and ex[0][1]["confirm"] is True and ex[0][1]["confirm_count"] == 2, str(ex))
            t = await pg.inner_text("#ma-out")
            check("result table: applied, skipped, case number, summary", "APPLIED" in t.upper() and "SKIPPED" in t.upper() and "Case #12" in t and "2 applied · 0 failed · 1 skipped" in t)
            check("no run button after executing (can't double-submit)", await pg.locator("#ma-run").count() == 0)
            check(f"{w}px: no horizontal page scroll", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), await pg.evaluate("[document.documentElement.scrollWidth, innerWidth, [...document.querySelectorAll('main *')].filter(e=>e.getBoundingClientRect().right>innerWidth+1).slice(0,4).map(e=>e.tagName+'.'+e.className)].join(' ')"))
            if OUT: await pg.screenshot(path=os.path.join(OUT, f"ma_result_{w}.png"), full_page=True)
            # warn: escalation notes shown
            await pg.select_option("select[name=action]", "warn"); await pg.fill("textarea[name=reason]", "rude to staff"); await pg.click("#ma-prev"); await pg.wait_for_selector("#ma-run"); await pg.click("#ma-run")
            await pg.wait_for_selector("[role=alertdialog]"); await pg.click("[role=alertdialog] [data-r='1']"); await pg.wait_for_selector("#ma-out h3:has-text('Result')")
            check("server warnings (escalation) shown under the result", "Automatic escalation" in await pg.inner_text("#ma-out"))
            # single-member action
            await pg.select_option("select[name=action]", "unwarn"); await pg.wait_for_timeout(200)
            check("single-member action trims the list to 1", await pg.locator(".ma-chip").count() == 1)
            await pg.wait_for_timeout(300)
            check("unwarn: warnings loaded from context, text escaped", await pg.locator("#ma-warns option").count() == 2 and "<b>" in await pg.inner_text("#ma-warns") and await pg.evaluate("!document.querySelector('#ma-warns b')"))
            await pg.fill("#ma-q", "bob"); await pg.wait_for_selector("#ma-pick [data-add]"); await pg.click("#ma-pick [data-add]")
            check("a second member is refused for a one-member action", await pg.locator(".ma-chip").count() == 1 and "one member" in (await pg.inner_text("#toasts")).lower())
            # destructive action uses the danger style
            await pg.select_option("select[name=action]", "kick"); await pg.fill("textarea[name=reason]", "trolling"); await pg.click("#ma-prev"); await pg.wait_for_selector("#ma-run")
            check("destructive action: danger-styled run button", "solid-danger" in (await pg.get_attribute("#ma-run", "class")))
            ST["stale"] = True; await pg.click("#ma-run"); await pg.wait_for_selector("[role=alertdialog]"); await pg.click("[role=alertdialog] [data-r='1']"); await pg.wait_for_selector("#ma-out h3:has-text('Not executed')")
            check("server refuses a stale preview: nothing-was-done panel with the reason", "Preview again" in await pg.inner_text("#ma-out")); ST["stale"] = False
            # deep link from the member profile
            ST["reqs"] = []; await pg.goto("http://app.test/#/1/mod-actions/1100000000000000001"); await pg.wait_for_selector("#maf"); await pg.wait_for_selector(".ma-chip")
            check("deep link preselects the member", "Preset Pat" in await pg.inner_text("#ma-chips"))
            # tier without bulk / high actions
            ST["cat"] = "low"; await pg.goto("http://app.test/#/1/mod-actions"); await pg.reload(); await pg.wait_for_selector("#maf")
            keys = await pg.evaluate("[...document.querySelectorAll('select[name=action] option')].map(o=>o.value)")
            check("lower tier: only its actions are offered", keys == ["warn", "timeout", "nickname"], str(keys))
            await pg.fill("#ma-q", "ali"); await pg.wait_for_selector("#ma-pick [data-add]"); await pg.click("#ma-pick [data-add]"); await pg.fill("#ma-q", "bob"); await pg.wait_for_selector("#ma-pick [data-add]"); await pg.click("#ma-pick [data-add]")
            check("lower tier: no bulk (second member refused)", await pg.locator(".ma-chip").count() == 1 and "one member" in (await pg.inner_text("#toasts")).lower())
            ST["cat"] = "full"; ST["forbid"] = True; await pg.reload(); await pg.wait_for_selector("main h1")
            check("no permission at all: honest empty state, no form", "Not available at your staff level" in await pg.inner_text("main") and await pg.locator("#maf").count() == 0)
            check(f"{w}px: no JS errors", not errs, str(errs[:2]))
            await ctx.close()
        await br.close()
    print(f"\n{sum(RES)}/{len(RES)} ok"); sys.exit(0 if all(RES) else 1)
asyncio.run(main())

"""Optional UI test (Playwright + Chromium, MOCKED api): Moderation Actions page (phase 3a).
Run: python tests/ui_smoke_actions.py [screenshot_dir]  - proves the front end only, not the live bot or Discord."""
import asyncio, os, sys, time, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_fx_harness as h
from playwright.async_api import async_playwright
OUT = sys.argv[1] if len(sys.argv) > 1 else None
RES = []
def check(name, cond, extra=""):
    RES.append(bool(cond)); print(("  ok   " if cond else "  FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
XSS = '<img src=x onerror="window.__xss=1">'
LOW = ["warn", "timeout", "untimeout", "nickname_set", "nickname_reset", "voice_disconnect", "voice_mute", "voice_unmute", "voice_move"]
HIGH = ["kick", "ban", "tempban", "softban", "unban", "quarantine", "unquarantine", "role_add", "role_remove", "strip"]
DUR = {"timeout": "required", "tempban": "required", "quarantine": "optional"}
RSN = {"warn", "kick", "ban", "tempban", "softban", "quarantine", "strip"}
PARAM = {"nickname_set": "nickname", "voice_move": "channel", "role_add": "role", "role_remove": "role", "ban": "delete_hours", "tempban": "delete_hours"}
CASE = {"warn", "timeout", "kick", "ban", "tempban", "softban", "quarantine", "strip", "voice_disconnect"}
ST = {"tier": "senior", "dm": True, "qrole": True, "single_blocked": False}
def info():
    acts = []
    for cap, names in (("actions.low", LOW), ("actions.high", HIGH)):
        for n in names:
            ok = ST["tier"] == "senior" or cap == "actions.low" and ST["tier"] == "trial"
            acts.append({"action": n, "label": n.replace("_", " ").capitalize(), "cap": cap, "danger": n in ("kick", "ban", "tempban", "softban", "strip"), "help": f"Help for {n}",
                         "needs_user_id": n in ("ban", "tempban", "unban"), "dm": n in CASE or n in ("untimeout", "unban"), "duration": DUR.get(n, "none"), "reason_required": n in RSN, "param": PARAM.get(n), "allowed": ok})
    if ST["tier"] == "readonly":
        for a in acts: a["allowed"] = False
    return {"tier": ST["tier"], "max_bulk": 25, "actions": acts, "bulk_allowed": ST["tier"] == "senior", "dm_server_setting": ST["dm"],
            "quarantine_role": {"id": "70", "name": "Quarantine"} if ST["qrole"] else None,
            "roles": [{"id": "10", "name": "Member"}, {"id": "20", "name": XSS + "Mod"}], "voice_channels": [{"id": "300", "name": "Voice A"}]}
FOUND = {"total": 2, "page": 1, "page_size": 25, "items": [
    {"id": "101", "name": XSS + "Eve", "in_server": True, "avatar": None}, {"id": "102", "name": "carol", "in_server": False, "avatar": None}]}
def preview(path_body):
    b = json.loads(path_body) if path_body else {}
    t = []
    for i, uid in enumerate(b.get("targets", [])):
        ok = uid != "999"
        t.append({"user_id": uid, "name": XSS + "n" + uid if uid == "101" else f"user{uid}", "in_server": True, "ok": ok, "code": "ok" if ok else "hierarchy",
                  "message": "Will be applied." if ok else XSS + "That member's highest role is equal to or above yours."})
    ap = sum(x["ok"] for x in t)
    return {"action": b.get("action"), "label": b.get("action", "").replace("_", " ").capitalize(), "danger": b.get("action") in ("kick", "ban", "tempban", "softban", "strip"),
            "bulk": len(t) > 1, "targets": t, "will_apply": ap, "will_skip": len(t) - ap, "duration": "10m" if b.get("duration") else None,
            "dm": {"server_setting": ST["dm"], "requested": b.get("notify"), "note": "Members are DM'd only when “DM members when punished” is on in Settings; this switch can only turn the message off."}}
def execute(path_body):
    p = preview(path_body)
    return {"action": p["action"], "label": p["label"], "ok_count": p["will_apply"], "failed_count": p["will_skip"],
            "results": [{"user_id": x["user_id"], "name": x["name"], "ok": x["ok"], "code": x["code"], "message": "Done." if x["ok"] else XSS + "Blocked.", "case_number": 41 + i if x["ok"] else None,
                         **({"extra": {"escalation": {"status": "applied", "text": "Timeout 1h"}}} if x["ok"] and p["action"] == "warn" else {})} for i, x in enumerate(p["targets"])]}
orig = h.body_for
POST = {"data": None}
def body(path):
    if path.endswith("/mod/actions"): return info()
    if "/mod/members" in path: return FOUND
    if path.endswith("/mod/actions/preview"): return preview(POST["data"])
    if path.endswith("/mod/actions/execute"): return execute(POST["data"])
    return orig(path)
h.body_for = body
async def main():
    async with async_playwright() as p:
        br = await p.chromium.launch()
        for w, hh in ((1440, 900), (768, 900), (390, 800)):
            ctx = await br.new_context(viewport={"width": w, "height": hh}); pg = await ctx.new_page(); errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            async def cap(route_req):
                if route_req.method == "POST": POST["data"] = route_req.post_data
            pg.on("request", cap)
            await h.install(pg); h.PATCHES.clear()
            print(f"== {w}px")
            ST.update(tier="senior", dm=True, qrole=True)
            await pg.goto("http://app.test/#/1/mod-actions"); await pg.wait_for_selector("#ma-action"); await pg.wait_for_timeout(500)
            t = await pg.inner_text("main")
            check("page renders with 3 numbered steps", "Choose the action" in t and "Choose who" in t and "Details" in t)
            check("no placeholder any more", "Not implemented yet" not in t)
            n = await pg.evaluate("document.querySelectorAll('#ma-action option').length")
            check("19 actions in two groups", n == 19 and await pg.evaluate("[...document.querySelectorAll('#ma-action optgroup')].map(g=>g.label).join()") == "Everyday actions,High-impact actions")
            check("sidebar highlights Moderation Actions", await pg.evaluate("document.querySelector('nav a[aria-current]').textContent.trim()") == "Moderation Actions")
            check("help text for the action", "Help for warn" in await pg.inner_text("#ma-help"))
            check("warn: reason required, no duration", "(required)" in await pg.inner_text("#ma-details") and not await pg.query_selector("#ma-duration"))
            for act, sel in (("timeout", "#ma-duration"), ("ban", "#ma-del"), ("role_add", "#ma-role"), ("voice_move", "#ma-channel"), ("nickname_set", "#ma-nick"), ("quarantine", "#ma-duration")):
                await pg.select_option("#ma-action", act)
                check(f"{act}: shows its extra field {sel}", await pg.query_selector(sel) is not None)
            await pg.select_option("#ma-action", "quarantine")
            check("quarantine: role named", "Quarantine" in await pg.inner_text("#ma-details") and "No quarantine role" not in await pg.inner_text("#ma-details"))
            await pg.select_option("#ma-action", "voice_mute")
            check("action without case/DM hides the DM switch", await pg.query_selector("#ma-notify") is None)
            await pg.select_option("#ma-action", "warn")
            check("DM text reflects server setting (on)", "decides" in await pg.inner_text("#ma-details"))
            # targets
            await pg.click("#ma-review"); await pg.wait_for_timeout(200)
            check("review with nobody chosen says so, no request", "Choose at least one member" in await pg.inner_text("#ma-msg") and not h.PATCHES)
            await pg.fill("#ma-find", "ev"); await pg.wait_for_selector("[data-pick]"); await pg.wait_for_timeout(100)
            check("search results listed; HTML in names inert", await pg.evaluate("window.__xss === undefined && !document.querySelector('main img[src=x]')"))
            await pg.click("[data-pick='101']")
            await pg.fill("#ma-ids", "102, 999\n abc"); await pg.dispatch_event("#ma-ids", "change"); await pg.wait_for_timeout(200)
            chips = await pg.evaluate("[...document.querySelectorAll('.ma-chip')].map(c=>c.textContent.replace('×','').trim())")
            check("chips: picked + pasted IDs, invalid ID rejected", len(chips) == 3 and "102" in chips and "999" in chips, str(chips))
            await pg.click("[data-rm='1']")
            check("chip removable", await pg.evaluate("document.querySelectorAll('.ma-chip').length") == 2)
            await pg.fill("#ma-ids", "102"); await pg.dispatch_event("#ma-ids", "change")
            await pg.fill("#ma-reason", "spam in #general")
            await pg.click("#ma-review"); await pg.wait_for_selector("#ma-apply")
            sent = json.loads(POST["data"])
            check("preview request payload", sent["action"] == "warn" and sent["targets"] == ["101", "999", "102"] or sent["targets"] == ["101", "102", "999"] or set(sent["targets"]) == {"101", "999", "102"} and sent["reason"] == "spam in #general" and sent["notify"] is True, str(sent))
            pt = await pg.inner_text("#ma-preview"); ptl = pt.lower()
            check("preview lists will-apply + skipped with reason", "will apply" in ptl and "skipped" in ptl and "equal to or above yours" in pt and "2" in pt)
            check("preview: HTML from server inert", await pg.evaluate("window.__xss === undefined && !document.querySelector('#ma-preview img[src=x]')"))
            check("preview shows DM note", "DM members when punished" in pt)
            check("apply button says how many", "apply to 2 members" in await pg.inner_text("#ma-apply"))
            check("nothing executed yet", not any(m == "POST" and p_.endswith("/execute") for m, p_, _ in h.PATCHES))
            await pg.fill("#ma-reason", "changed"); await pg.wait_for_timeout(100)
            check("editing a field hides the stale preview", await pg.evaluate("document.getElementById('ma-preview').hidden"))
            await pg.click("#ma-review"); await pg.wait_for_selector("#ma-apply")
            await pg.click("#ma-apply"); await pg.wait_for_selector(".modal .dialog")
            check("several members -> confirmation dialog", "Warn" in await pg.inner_text(".modal h3") and "several members" in await pg.inner_text(".modal"))
            await pg.keyboard.press("Escape"); await pg.wait_for_timeout(150)
            check("Escape cancels, nothing executed", await pg.query_selector(".modal") is None and not any(p_.endswith("/execute") for m, p_, _ in h.PATCHES))
            await pg.click("#ma-apply"); await pg.wait_for_selector(".modal .dialog"); await pg.click(".modal [data-r='1']"); await pg.wait_for_selector("#ma-again")
            ex = [json.loads(d) for m, p_, d in h.PATCHES if p_.endswith("/execute")][-1]
            check("execute payload: confirm=true + confirm_count", ex["confirm"] is True and ex["confirm_count"] == 3 and ex["action"] == "warn", str(ex))
            rt = await pg.inner_text("#ma-result"); rtl = rt.lower()
            check("result: counts, case numbers, escalation, failure pill", "2" in rt and "done" in rt and "Case #41" in rt and "Timeout 1h" in rt and "blocked by role hierarchy" in rtl)
            check("result: server HTML inert", await pg.evaluate("window.__xss === undefined && !document.querySelector('#ma-result img[src=x]')"))
            await pg.wait_for_timeout(900)
            check("no horizontal page scroll (result)", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            if OUT: await pg.screenshot(path=os.path.join(OUT, f"ma_result_{w}.png"), full_page=True)
            await pg.click("#ma-again"); await pg.wait_for_timeout(100)
            check("'Do another action' clears targets and result", "Nobody chosen" in await pg.inner_text("#ma-chosen") and await pg.evaluate("document.getElementById('ma-result').hidden"))
            # single target, dangerous action
            await pg.select_option("#ma-action", "ban"); await pg.fill("#ma-ids", "101"); await pg.dispatch_event("#ma-ids", "change")
            await pg.fill("#ma-reason", "raiding"); await pg.fill("#ma-del", "24")
            await pg.click("#ma-review"); await pg.wait_for_selector("#ma-apply")
            check("danger action uses the danger button", await pg.evaluate("document.getElementById('ma-apply').classList.contains('solid-danger')"))
            check("ban payload has delete_hours", json.loads(POST["data"])["delete_hours"] == 24)
            await pg.click("#ma-apply"); await pg.wait_for_selector(".modal .dialog")
            check("danger single -> confirmation dialog", "Ban" in await pg.inner_text(".modal h3"))
            await pg.click(".modal [data-r='0']"); await pg.wait_for_timeout(100)
            n0 = len([1 for m, p_, d in h.PATCHES if p_.endswith("/execute")])
            check("Cancel button: not executed", await pg.query_selector(".modal") is None and n0 == 1)
            # single non-danger: no dialog
            await pg.select_option("#ma-action", "voice_mute"); await pg.fill("#ma-ids", "101"); await pg.dispatch_event("#ma-ids", "change")
            await pg.click("#ma-review"); await pg.wait_for_selector("#ma-apply"); await pg.click("#ma-apply"); await pg.wait_for_selector("#ma-again")
            check("single everyday action applies without a dialog", await pg.query_selector(".modal") is None and "done" in (await pg.inner_text("#ma-result")).lower())
            # all blocked
            await pg.click("#ma-again"); await pg.select_option("#ma-action", "voice_mute"); await pg.fill("#ma-ids", "999"); await pg.dispatch_event("#ma-ids", "change")
            await pg.click("#ma-review"); await pg.wait_for_selector("#ma-apply")
            check("all targets blocked -> apply disabled", await pg.evaluate("document.getElementById('ma-apply').disabled"))
            # settings variants
            ST.update(dm=False, qrole=False)
            await pg.reload(); await pg.wait_for_selector("#ma-action"); await pg.wait_for_timeout(300)
            await pg.select_option("#ma-action", "quarantine")
            check("no quarantine role -> warning shown", "No quarantine role is configured" in await pg.inner_text("#ma-details"))
            await pg.select_option("#ma-action", "warn")
            check("DM text reflects server setting (off)", "no DM is sent" in await pg.inner_text("#ma-details"))
            # preselected member via hash
            await pg.goto("http://app.test/#/1/mod-actions/1100000000000000001"); await pg.wait_for_selector("#ma-action"); await pg.wait_for_timeout(300)
            check("member preselected from the URL", "1100000000000000001" in await pg.inner_text("#ma-chosen"))
            # staff levels
            ST["tier"] = "trial"
            await pg.goto("http://app.test/#/1/mod-actions/5"); await pg.wait_for_selector("#ma-action"); await pg.wait_for_timeout(300)
            dis = await pg.evaluate("[...document.querySelectorAll('#ma-action option')].filter(o=>o.disabled).length")
            check("trial: high-impact options disabled and labelled", dis == 10 and "higher staff level" in await pg.inner_text("#ma-action"))
            check("trial: first option usable (warn)", await pg.evaluate("document.getElementById('ma-action').value") == "warn")
            ST["tier"] = "readonly"
            await pg.goto("http://app.test/#/1/mod-actions/6"); await pg.wait_for_selector("main h1"); await pg.wait_for_timeout(400)
            check("readonly: honest empty state, no form", "can't run actions" in (await pg.inner_text("main")).lower() and await pg.query_selector("#ma-action") is None)
            check("no JS errors", not errs, str(errs))
            if OUT:
                ST["tier"] = "senior"; await pg.goto("http://app.test/#/1/mod-actions/7"); await pg.wait_for_selector("#ma-action"); await pg.screenshot(path=os.path.join(OUT, f"ma_form_{w}.png"), full_page=True)
            await ctx.close()
        await br.close()
    ok = sum(RES); print(f"\n{ok}/{len(RES)} ok"); return ok != len(RES)
if __name__ == "__main__":
    sys.exit(1 if asyncio.run(main()) else 0)

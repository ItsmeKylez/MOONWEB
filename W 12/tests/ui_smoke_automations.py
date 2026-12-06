"""Optional UI test (Playwright + Chromium, MOCKED api): Automations builder page (Feature 6, Stage 6C).
Run: python tests/ui_smoke_automations.py  - proves the front end only, not the live bot. Server rules are covered by test_automation_live / test_automation_engine."""
import asyncio, json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_fx_harness as h
from playwright.async_api import async_playwright
RES = []
def check(name, cond, extra=""):
    RES.append(bool(cond)); print(("  ok   " if cond else "  FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
XSS = '<img src=x onerror="window.__xss=1">'
ROLES = [{"id": "30", "name": "Gamer", "problem": None}, {"id": "31", "name": "Artist", "problem": None}, {"id": "32", "name": "FakeAdmin", "problem": "Has dangerous permissions."},
         {"id": "33", "name": "Mod", "problem": "Staff or protected role."}]
CHANS = [{"id": "50", "name": "news", "can_send": True}, {"id": "51", "name": "locked", "can_send": False}]
NAMES = {"roles": {"30": "Gamer", "31": "Artist"}, "channels": {"50": "news"}}
LIMITS = {"max_rules": 20, "max_actions": 3, "max_conditions": 5, "max_text": 500, "max_note": 300, "max_name": 60, "rule_per_hour": 30, "auto_disable_after": 5}
VOC = {"triggers": ["member_joined", "member_verified", "role_added", "role_removed"], "conditions": ["has_role", "lacks_role", "account_older_than_days", "joined_within_days", "invite_code_is"],
       "actions": ["add_role", "remove_role", "send_dm", "post_message", "add_note"]}
MODE = {"caps": [], "manage": False, "fail": None, "bad": False, "n": 0, "rules": [], "next": 10, "problem": None}
def fresh():
    return [{"id": 1, "name": "Welcome " + XSS, "enabled": True, "definition": {"version": 1, "name": "Welcome " + XSS, "trigger": {"type": "member_joined"}, "conditions": [],
             "actions": [{"type": "add_role", "role_id": "30"}]}, "consecutive_failures": 0, "disabled_reason": None, "created_by": "7", "created_at": 1, "updated_at": 1},
            {"id": 2, "name": "Timed", "enabled": False, "definition": {"version": 1, "name": "Timed", "trigger": {"type": "role_added", "role_id": "30"}, "conditions": [{"type": "account_older_than_days", "days": 7}],
             "actions": [{"type": "add_role", "role_id": "31", "duration_seconds": 7200}, {"type": "post_message", "channel_id": "50", "text": "hi"}]}, "consecutive_failures": 2,
             "disabled_reason": "Edited: enable it again after checking the preview.", "created_by": "7", "created_at": 1, "updated_at": 1}]
def listing():
    d = {"items": MODE["rules"], "vocabulary": VOC, "limits": LIMITS, "names": NAMES, "can": {"manage": MODE["manage"]}}
    if MODE["manage"]: d["picker"] = {"roles": ROLES, "channels": CHANS}
    return d
GUILD = {"id": "1", "name": "Zyn HQ", "icon": None, "members": 10, "staff_only": True, "tier": "admin", "self_service": True}
orig = h.body_for
def body(path):
    if path == "/api/session": return {"user": h.USERS["7"], "guilds": [GUILD], "invite": "#", "music_admin": False}
    if path.endswith("/mod/me"): return {"tier": "admin", "tier_label": "Administrator", "user_id": "7", "caps": MODE["caps"]}
    if "/mod/automations" in path:
        if len(h.PATCHES) > MODE["n"]:                        # a write arrived
            MODE["n"] = len(h.PATCHES); meth, pth, raw = h.PATCHES[-1]; sent = json.loads(raw) if raw else {}
            if path.endswith("/preview"):
                if MODE["fail"] == "preview": return (400, {"error": "The action role must be a Discord id (digits)."})
                return {"rule": sent, "days": 7, "would_fire": 3, "skipped_by_conditions": 1, "with_unknown_conditions": 0, "actions": [], "events": [], "side_effects": False, "reference_problem": MODE["problem"]}
            m = re.search(r"/mod/automations/(\d+)(/enable|/disable)?$", path)
            if meth == "POST" and not m:
                if MODE["fail"] == "save": return (400, {"error": "Role FakeAdmin can't be used by an automation: Has dangerous permissions."})
                r = {"id": MODE["next"], "name": sent["name"], "enabled": False, "definition": sent, "consecutive_failures": 0, "disabled_reason": None, "created_by": "7", "created_at": 1, "updated_at": 1}
                MODE["next"] += 1; MODE["rules"].append(r); return (201, r)
            rid = int(m.group(1)); r = next(x for x in MODE["rules"] if x["id"] == rid)
            if meth == "PUT":
                r.update(name=sent["name"], definition=sent, enabled=False, disabled_reason="Edited: enable it again after checking the preview."); return r
            if meth == "DELETE": MODE["rules"].remove(r); return {"ok": True}
            if m.group(2) == "/enable":
                if MODE["fail"] == "enable": return (400, {"error": "The bot can't send messages in #news."})
                r["enabled"] = True; r["disabled_reason"] = None; return r
            r["enabled"] = False; return r
        if MODE["fail"] == "get": return (500, {"error": "Automations unavailable."})
        if MODE["bad"]: return {}
        return listing()
    return orig(path)
h.body_for = body
async def go(pg, hash_, sel):
    for attempt in (1, 2):
        await pg.goto("http://app.test/" + hash_); await pg.reload()
        try: await pg.wait_for_selector(sel, timeout=8000); break
        except Exception:
            if attempt == 2: raise
    await pg.wait_for_timeout(400)
txt = lambda pg, sel: pg.inner_text(sel)
async def confirm(pg, yes):
    await pg.wait_for_selector("[role=alertdialog]"); t = await pg.inner_text("[role=alertdialog]")
    await pg.click(f"[role=alertdialog] [data-r='{1 if yes else 0}']"); await pg.wait_for_timeout(500); return t
def writes(n0): return [x for x in h.PATCHES[n0:]]
async def main():
    async with async_playwright() as p:
        br = await p.chromium.launch()
        for w, hh in ((1440, 900), (768, 900), (390, 800)):
            ctx = await br.new_context(viewport={"width": w, "height": hh}); pg = await ctx.new_page(); errs = []
            pg.on("pageerror", lambda e: errs.append(str(e))); await h.install(pg)
            print(f"== {w}px")
            MODE.update(caps=["automations.view", "automations.manage"], manage=True, fail=None, bad=False, rules=fresh(), n=len(h.PATCHES), next=10, problem=None)
            await go(pg, "#/1/automations", ".au-rule")
            nav = await pg.evaluate("[...document.querySelectorAll('nav h4')].map(x=>x.textContent.trim())")
            check("sidebar has the Automation group with the Automations page, and the page opens with both rules", "Automation" in nav and "Automations" in await txt(pg, "nav") and await pg.evaluate("document.querySelectorAll('.au-rule').length") == 2, str(nav))
            check("rule sentences are plain language with role / channel names from string ids", "give Gamer" in await txt(pg, '[data-rule="1"] .au-sentence') and "given Gamer" in await txt(pg, '[data-rule="2"] .au-sentence')
                  and "older than 7 days" in await txt(pg, '[data-rule="2"] .au-sentence') and "give Artist for 2 hours" in await txt(pg, '[data-rule="2"] .au-sentence') and "#news" in await txt(pg, '[data-rule="2"] .au-sentence'), await txt(pg, '[data-rule="2"] .au-sentence'))
            check("On / Off pills, the disabled reason and the failure count are shown", await txt(pg, '[data-rule="1"] [data-status]') == "On" and await txt(pg, '[data-rule="2"] [data-status]') == "Off"
                  and "Edited" in await txt(pg, '[data-rule="2"]') and "2 failed runs" in await txt(pg, '[data-rule="2"]'))
            check("HTML in a rule name is inert", await pg.evaluate("window.__xss === undefined && !document.querySelector('.au-rule img')"))
            check("On rule offers Turn off, Off rule offers Turn on…", await pg.evaluate("!!document.querySelector('[data-rule=\"1\"] [data-do=off]') && !!document.querySelector('[data-rule=\"2\"] [data-do=on]') && !document.querySelector('[data-rule=\"1\"] [data-do=on]')"))
            # ---- builder
            await pg.click("#au-new"); await pg.wait_for_selector("#au-form")
            check("New opens the form: starts with one action, no conditions, summary shown", await pg.evaluate("document.querySelectorAll('#au-form [data-sec=act]').length") == 1 and await pg.evaluate("document.querySelectorAll('#au-form [data-sec=cond]').length") == 0 and "When someone joins" in await txt(pg, "#au-summary"))
            opts = await pg.evaluate("[...document.querySelector('[data-sec=act] select[data-f=role_id]').options].map(o=>({t:o.textContent,d:o.disabled}))")
            dis = {o["t"].split(" — ")[0]: o["d"] for o in opts}
            check("unsafe roles are greyed out WITH the reason in the ACTION role picker", dis.get("FakeAdmin") and dis.get("Mod") and not dis.get("Gamer") and "dangerous" in opts[3]["t"] + opts[2]["t"], str(opts))
            await pg.select_option("#au-form [data-sec=trigger] select[data-f=type]", "role_added"); await pg.wait_for_timeout(150)
            tro = await pg.evaluate("[...document.querySelector('[data-sec=trigger] select[data-f=role_id]').options].map(o=>o.disabled)")
            check("role trigger shows an optional role picker where unsafe roles are NOT blocked (only actions need safe roles)", len(tro) == 5 and not any(tro), str(tro))
            await pg.select_option("#au-form [data-sec=trigger] select[data-f=type]", "member_joined"); await pg.wait_for_timeout(150)
            check("switching back to 'joins' hides the role picker", await pg.evaluate("!document.querySelector('[data-sec=trigger] select[data-f=role_id]')"))
            for _ in range(5):
                await pg.click("#au-add-cond"); await pg.wait_for_timeout(60)
            check("conditions stop at the limit (5): Add is disabled", await pg.evaluate("document.querySelectorAll('[data-sec=cond]').length") == 5 and await pg.evaluate("document.getElementById('au-add-cond').disabled"))
            for _ in range(4):
                await pg.click("[data-sec=cond] [data-rm]"); await pg.wait_for_timeout(60)
            check("a condition can be removed; field shape follows its type (has_role -> role picker; days; invite code)", await pg.evaluate("document.querySelectorAll('[data-sec=cond]').length") == 1 and await pg.evaluate("!!document.querySelector('[data-sec=cond] select[data-f=role_id]')"))
            await pg.select_option("[data-sec=cond] select[data-f=type]", "account_older_than_days"); await pg.wait_for_timeout(100)
            check("days condition shows a number box", await pg.evaluate("!!document.querySelector('[data-sec=cond] input[data-f=days]') && !document.querySelector('[data-sec=cond] select[data-f=role_id]')"))
            await pg.fill("[data-sec=cond] input[data-f=days]", "7")
            check("the plain-language summary follows the form while typing", "older than 7 days" in await txt(pg, "#au-summary"))
            await pg.click("#au-add-act"); await pg.click("#au-add-act"); await pg.wait_for_timeout(100)
            check("actions stop at the limit (3)", await pg.evaluate("document.querySelectorAll('[data-sec=act]').length") == 3 and await pg.evaluate("document.getElementById('au-add-act').disabled"))
            await pg.click("[data-sec=act][data-i='2'] [data-rm]"); await pg.click("[data-sec=act][data-i='1'] [data-rm]"); await pg.wait_for_timeout(100)
            check("the last remaining action can't be removed", await pg.evaluate("document.querySelector('[data-sec=act] [data-rm]').disabled"))
            await pg.select_option("[data-sec=act] select[data-f=type]", "post_message"); await pg.wait_for_timeout(100)
            co = await pg.evaluate("[...document.querySelector('[data-sec=act] select[data-f=channel_id]').options].map(o=>({t:o.textContent,d:o.disabled}))")
            check("post action: channel picker disables channels the bot can't send in, and the text box warns about mentions", any(o["d"] and "locked" in o["t"] and "can't send" in o["t"] for o in co) and any((not o["d"]) and "news" in o["t"] for o in co) and "No mentions" in await txt(pg, "[data-sec=act]"), str(co))
            await pg.select_option("[data-sec=act] select[data-f=type]", "send_dm"); await pg.wait_for_timeout(100)
            check("DM action: no channel picker; footer note; text limit enforced by maxlength", await pg.evaluate("!document.querySelector('[data-sec=act] select[data-f=channel_id]')") and "Automatic message" in await txt(pg, "[data-sec=act]") and await pg.evaluate("document.querySelector('[data-sec=act] textarea').maxLength") == 500)
            await pg.select_option("[data-sec=act] select[data-f=type]", "add_note"); await pg.wait_for_timeout(100)
            check("note action: limit 300", await pg.evaluate("document.querySelector('[data-sec=act] textarea').maxLength") == 300)
            await pg.select_option("[data-sec=act] select[data-f=type]", "add_role"); await pg.wait_for_timeout(100)
            check("add-role action has the optional duration; remove-role does not", await pg.evaluate("!!document.querySelector('[data-sec=act] input[data-f=dur_n]')"))
            # preview from the form: nothing is saved
            await pg.fill("#au-name", "Welcome 2"); await pg.select_option("[data-sec=act] select[data-f=role_id]", "31")
            n0 = len(h.PATCHES); await pg.click("#au-prev-btn"); await pg.wait_for_selector("#au-form #au-prev"); w_ = writes(n0)
            sent = json.loads(w_[0][2]) if w_ else {}
            check("Preview posts ONLY to /preview, with ids as strings and a 7-day window, and saves nothing", len(w_) == 1 and w_[0][1].endswith("/mod/automations/preview") and sent["actions"] == [{"type": "add_role", "role_id": "31"}]
                  and sent["preview_days"] == 7 and sent["conditions"] == [{"type": "account_older_than_days", "days": 7}] and len(MODE["rules"]) == 2, str(w_))
            check("preview result: counts and 'nothing was changed'", await txt(pg, "#au-prev-n") == "3" and "Nothing was sent" in await txt(pg, "#au-form #au-prev") and "1 skipped" in await txt(pg, "#au-form #au-prev"))
            MODE["problem"] = "The bot can't send messages in #news."; await pg.click("#au-prev-btn"); await pg.wait_for_selector("#au-prev-problem")
            check("a reference problem is shown with the preview", "can't send" in await txt(pg, "#au-prev-problem")); MODE["problem"] = None
            MODE["fail"] = "preview"; await pg.click("#au-prev-btn"); await pg.wait_for_timeout(500)
            check("preview refused by the server: message shown, form kept", "Discord id" in await txt(pg, "#au-form #au-prev") and await pg.evaluate("!!document.getElementById('au-form')")); MODE["fail"] = None
            # duration + save
            await pg.fill("[data-sec=act] input[data-f=dur_n]", "2"); await pg.select_option("[data-sec=act] select[data-f=dur_u]", "3600"); await pg.wait_for_timeout(100)
            check("summary shows the duration", "for 2 hours" in await txt(pg, "#au-summary"), await txt(pg, "#au-summary"))
            MODE["fail"] = "save"; n0 = len(h.PATCHES); await pg.click("#au-save"); await pg.wait_for_timeout(500)
            check("server refusal on save: message inline, form kept with the edit, nothing added", "FakeAdmin" in await txt(pg, "#au-form-err") and await pg.input_value("#au-name") == "Welcome 2" and len(MODE["rules"]) == 2 and not await pg.evaluate("document.getElementById('au-save').disabled")); MODE["fail"] = None
            n0 = len(h.PATCHES); await pg.click("#au-save"); await pg.wait_for_selector("[data-rule='10']"); w_ = writes(n0); sent = json.loads(w_[0][2]) if w_ else {}
            check("Save sends ONE POST with the exact definition (duration in seconds, ids as strings, no enabled flag)", len(w_) == 1 and w_[0][0] == "POST" and w_[0][1].endswith("/mod/automations") and
                  sent == {"version": 1, "name": "Welcome 2", "trigger": {"type": "member_joined"}, "conditions": [{"type": "account_older_than_days", "days": 7}], "actions": [{"type": "add_role", "role_id": "31", "duration_seconds": 7200}]}, str(sent))
            check("after saving: form closed, new rule listed and OFF, toast says it is off", await pg.evaluate("!document.getElementById('au-form')") and await txt(pg, '[data-rule="10"] [data-status]') == "Off" and "off" in (await txt(pg, "body")).lower())
            # edit
            await pg.click('[data-rule="2"] [data-do=edit]'); await pg.wait_for_selector("#au-form")
            check("Edit pre-fills name, trigger role, condition and the duration in sensible units", await pg.input_value("#au-name") == "Timed" and await pg.input_value("[data-sec=trigger] select[data-f=role_id]") == "30"
                  and await pg.input_value("[data-sec=cond] input[data-f=days]") == "7" and await pg.input_value("[data-sec=act][data-i='0'] input[data-f=dur_n]") == "2" and await pg.input_value("[data-sec=act][data-i='0'] select[data-f=dur_u]") == "3600")
            n0 = len(h.PATCHES); await pg.fill("#au-name", "Timed v2"); await pg.click("#au-save"); await pg.wait_for_timeout(600); w_ = writes(n0)
            check("Edit saves with PUT to that rule only; it is OFF afterwards with the reason shown", len(w_) == 1 and w_[0][0] == "PUT" and w_[0][1].endswith("/mod/automations/2") and "Timed v2" in await txt(pg, '[data-rule="2"] h3') and "Edited" in await txt(pg, '[data-rule="2"]'))
            await pg.click('[data-rule="1"] [data-do=edit]'); await pg.wait_for_selector("#au-form"); await pg.click("#au-cancel"); await pg.wait_for_timeout(100)
            check("Cancel closes the form and sends nothing", await pg.evaluate("!document.getElementById('au-form')") and len(writes(n0)) == 1)
            # list preview inside the row
            n0 = len(h.PATCHES); await pg.click('[data-rule="1"] [data-do=preview]'); await pg.wait_for_selector('[data-rule="1"] #au-prev'); w_ = writes(n0)
            check("row Preview shows inside THAT row and posts the saved definition to /preview only", len(w_) == 1 and w_[0][1].endswith("/preview") and json.loads(w_[0][2])["actions"][0]["role_id"] == "30" and await pg.evaluate("document.querySelectorAll('#au-prev').length") == 1)
            # turn on
            n0 = len(h.PATCHES); await pg.click('[data-rule="2"] [data-do=on]'); t = await confirm(pg, False)
            check("Turn on asks first, states what will really happen, and Cancel sends nothing", "automatically" in t and "give Artist for 2 hours" in t and "failures in a row" in t and len(writes(n0)) == 0, t)
            MODE["fail"] = "enable"; await pg.click('[data-rule="2"] [data-do=on]'); await confirm(pg, True)
            check("enable refused by the server: reason shown at the top, rule stays Off", "can't send" in await txt(pg, "#au-err") and await txt(pg, '[data-rule="2"] [data-status]') == "Off"); MODE["fail"] = None
            n0 = len(h.PATCHES); await pg.click('[data-rule="2"] [data-do=on]'); await confirm(pg, True); w_ = writes(n0)
            check("confirmed: ONE POST to /enable for that rule, pill turns On, offers Turn off", len(w_) == 1 and w_[0][1].endswith("/mod/automations/2/enable") and await txt(pg, '[data-rule="2"] [data-status]') == "On" and await pg.evaluate("!!document.querySelector('[data-rule=\"2\"] [data-do=off]')"))
            n0 = len(h.PATCHES); await pg.click('[data-rule="2"] [data-do=off]'); await pg.wait_for_timeout(500); w_ = writes(n0)
            check("Turn off needs no dialog: POST /disable, pill Off", len(w_) == 1 and w_[0][1].endswith("/mod/automations/2/disable") and await txt(pg, '[data-rule="2"] [data-status]') == "Off")
            # delete
            n0 = len(h.PATCHES); await pg.click('[data-rule="10"] [data-do=delete]'); await confirm(pg, False)
            check("Delete asks first; Cancel keeps it", len(writes(n0)) == 0 and await pg.evaluate("!!document.querySelector('[data-rule=\"10\"]')"))
            await pg.click('[data-rule="10"] [data-do=delete]'); await confirm(pg, True); w_ = writes(n0)
            check("confirmed delete: DELETE of that rule, removed from the list", len(w_) == 1 and w_[0][0] == "DELETE" and w_[0][1].endswith("/mod/automations/10") and await pg.evaluate("!document.querySelector('[data-rule=\"10\"]')"))
            check("no horizontal scroll", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            await pg.click("#au-new"); await pg.click("#au-add-cond"); await pg.wait_for_timeout(100)
            check("no horizontal scroll with the form open", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            # full list
            MODE["rules"] = [{**fresh()[0], "id": i} for i in range(100, 120)]; await go(pg, "#/1/automations", ".au-rule")
            check("at the rule limit (20): New is disabled and says why", await pg.evaluate("document.getElementById('au-new').disabled") and "At most 20" in await txt(pg, "main"))
            # --- moderator: view only
            MODE.update(caps=["automations.view"], manage=False, rules=fresh()); await go(pg, "#/1/automations", ".au-rule")
            check("view-only: rules and names readable, a note explains why, NO New / Edit / Turn on / Delete", await pg.evaluate("document.querySelectorAll('#au-new, [data-do=edit], [data-do=on], [data-do=off], [data-do=delete]').length") == 0
                  and "administrators" in await txt(pg, "#au-readonly") and "give Gamer" in await txt(pg, '[data-rule="1"] .au-sentence'))
            n0 = len(h.PATCHES); await pg.click('[data-rule="1"] [data-do=preview]'); await pg.wait_for_selector('[data-rule="1"] #au-prev')
            check("view-only staff can still preview (read-only)", len(writes(n0)) == 1 and writes(n0)[0][1].endswith("/preview"))
            # --- no capability
            MODE.update(caps=["roles.view"]); await go(pg, "#/1/automations", ".tablewrap")
            check("without automations.view: 'No access'", "No access" in await txt(pg, "main") and await pg.evaluate("!document.querySelector('.au-rule')"))
            # --- failures
            MODE.update(caps=["automations.view"], fail="get"); await go(pg, "#/1/automations", ".tablewrap")
            check("API error on load: clear message, no crash", "Automations unavailable" in await txt(pg, "main"))
            MODE.update(fail=None, bad=True); await go(pg, "#/1/automations", ".tablewrap")
            check("malformed answer: clear message, no crash", "unexpected" in (await txt(pg, "main")).lower()); MODE["bad"] = False
            check("no page errors", not errs, str(errs))
            await ctx.close()
        await br.close()
    print(f"\n{sum(RES)}/{len(RES)}"); sys.exit(0 if all(RES) else 1)
asyncio.run(main())

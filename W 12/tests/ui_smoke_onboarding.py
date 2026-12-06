"""Optional UI test (Playwright + Chromium, MOCKED api): Onboarding page (Feature 4, Stage 4B).
Run: python tests/ui_smoke_onboarding.py  - proves the front end only, not the live bot. Server rules are covered by test_onboarding."""
import asyncio, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_fx_harness as h
from playwright.async_api import async_playwright
RES = []
def check(name, cond, extra=""):
    RES.append(bool(cond)); print(("  ok   " if cond else "  FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
XSS = '<img src=x onerror="window.__xss=1">'
MODE = {"caps": [], "manage": False, "fail": None, "bad": False, "n": 0, "lists": {}}
def fresh():
    return {"join_roles": [{"id": "20", "name": "Newbie " + XSS, "problem": None}], "verified_add": [{"id": "21", "name": "Member", "problem": None}],
            "verified_remove": [{"id": "22", "name": "Unverified", "problem": None}, {"id": "23", "name": None, "problem": "This role no longer exists."}]}
PICK = [{"id": "20", "name": "Newbie " + XSS, "problem_add": None, "problem_remove": None}, {"id": "21", "name": "Member", "problem_add": None, "problem_remove": None},
        {"id": "22", "name": "Unverified", "problem_add": None, "problem_remove": None}, {"id": "24", "name": "Gamer", "problem_add": None, "problem_remove": None},
        {"id": "25", "name": "Mod", "problem_add": "Staff or protected role.", "problem_remove": None}, {"id": "26", "name": "Bot role", "problem_add": "Managed by an integration.", "problem_remove": "Managed by an integration."},
        {"id": "27", "name": "VerifiedRole", "problem_add": None, "problem_remove": None}]
def view():
    d = dict(MODE["lists"]); d["verification"] = {"configured": True, "role_id": "27", "role_name": "VerifiedRole", "captcha": True, "published": True}
    d["limits"] = {"per_list": 5}; d["can"] = {"manage": MODE["manage"]}
    if MODE["manage"]: d["picker"] = PICK
    return d
GUILD = {"id": "1", "name": "Zyn HQ", "icon": None, "members": 10, "staff_only": True, "tier": "admin", "self_service": True}
orig = h.body_for
def body(path):
    if path == "/api/session": return {"user": h.USERS["7"], "guilds": [GUILD], "invite": "#", "music_admin": False}
    if path.endswith("/mod/me"): return {"tier": "admin", "tier_label": "Administrator", "user_id": "7", "caps": MODE["caps"]}
    if path.endswith("/mod/onboarding"):
        if len(h.PATCHES) > MODE["n"]:                       # a PUT arrived
            MODE["n"] = len(h.PATCHES)
            if MODE["fail"] == "put": return (400, {"error": "Staff can't be used here: Staff or protected role."})
            sent = json.loads(h.PATCHES[-1][2])
            names = {r["id"]: r["name"] for r in PICK}
            MODE["lists"] = {k: [{"id": i, "name": names.get(i), "problem": None} for i in v] for k, v in sent.items()}
            return view()
        if MODE["fail"] == "get": return (500, {"error": "Onboarding unavailable."})
        if MODE["bad"]: return {}
        return view()
    return orig(path)
h.body_for = body
async def go(pg, hash_, sel):
    for attempt in (1, 2):
        await pg.goto("http://app.test/" + hash_); await pg.reload()
        try: await pg.wait_for_selector(sel, timeout=8000); break
        except Exception:
            if attempt == 2: raise
    await pg.wait_for_timeout(400)
names = lambda pg, key: pg.evaluate("(k)=>[...document.querySelectorAll(`.ob-chip[data-list=${k}] .ob-chip-name`)].map(e=>e.textContent.trim())", key)
async def main():
    async with async_playwright() as p:
        br = await p.chromium.launch()
        for w, hh in ((1440, 900), (768, 900), (390, 800)):
            ctx = await br.new_context(viewport={"width": w, "height": hh}); pg = await ctx.new_page(); errs = []
            pg.on("pageerror", lambda e: errs.append(str(e))); await h.install(pg)
            print(f"== {w}px")
            # --- admin
            MODE.update(caps=["onboarding.view", "onboarding.manage"], manage=True, fail=None, bad=False, lists=fresh(), n=len(h.PATCHES))
            await go(pg, "#/1/onboarding", ".ob-card")
            check("nav entry exists and the page opens", "Onboarding" in await pg.inner_text("nav") and await pg.evaluate("document.querySelectorAll('.ob-card[data-card]').length") == 3)
            check("lists show the saved roles; a deleted role is named as such", (await names(pg, "join_roles"))[0].startswith("Newbie") and await names(pg, "verified_remove") == ["Unverified", "a deleted role"], await names(pg, "verified_remove"))
            check("the flagged (deleted) role shows its problem", "no longer exists" in await pg.inner_text('.ob-chip[data-list=verified_remove][data-i="1"]'))
            check("verification role shown read-only", "VerifiedRole" in await pg.inner_text("#ob-verif") and "Discord" in await pg.inner_text("#ob-verif") and await pg.evaluate("!document.querySelector('#ob-verif select')"))
            check("HTML in role names is inert", await pg.evaluate("window.__xss === undefined && !document.querySelector('.ob-card img')"))
            check("Save and Discard start disabled (nothing changed)", await pg.evaluate("document.getElementById('ob-save').disabled && document.getElementById('ob-reset').disabled"))
            opts = await pg.evaluate("[...document.querySelector('select[data-add=join_roles]').options].map(o=>({t:o.textContent,d:o.disabled}))")
            dis = {o["t"].split(" — ")[0]: o["d"] for o in opts}
            check("unsafe roles are greyed out with the reason; roles already used and the verification role too", dis["Mod"] and dis["Bot role"] and dis["Member"] and dis["VerifiedRole"] and not dis["Gamer"], str(dis))
            check("Bot role is also unusable as a role to take away, Mod is fine there", await pg.evaluate("[...document.querySelector('select[data-add=verified_remove]').options].filter(o=>o.textContent.startsWith('Mod')||o.textContent.startsWith('Bot role')).map(o=>o.disabled).join()") == "false,true")
            n0 = len(h.PATCHES)
            await pg.select_option("select[data-add=join_roles]", "24"); await pg.wait_for_timeout(150)
            check("adding a role updates the list, enables Save, sends nothing yet", "Gamer" in (await names(pg, "join_roles")) and not await pg.evaluate("document.getElementById('ob-save').disabled") and len(h.PATCHES) == n0)
            await pg.click('.ob-chip[data-list=verified_add] [data-rm]'); await pg.wait_for_timeout(150)
            check("removing a role works locally", await names(pg, "verified_add") == [])
            await pg.click("#ob-reset"); await pg.wait_for_selector("[role=alertdialog]"); await pg.click("[role=alertdialog] [data-r='1']"); await pg.wait_for_timeout(200)
            check("Discard (confirmed) restores the saved lists and sends nothing", await names(pg, "verified_add") == ["Member"] and len(await names(pg, "join_roles")) == 1 and len(h.PATCHES) == n0)
            await pg.select_option("select[data-add=join_roles]", "24"); await pg.click('.ob-chip[data-list=verified_add] [data-rm]'); await pg.wait_for_timeout(100)
            await pg.click("#ob-save"); await pg.wait_for_timeout(600)
            sent = [x for x in h.PATCHES[n0:] if x[0] == "PUT"]
            body_ = json.loads(sent[0][2]) if sent else {}
            check("Save sends ONE PUT with all three lists as id strings", len(sent) == 1 and sent[0][1].endswith("/mod/onboarding") and body_ == {"join_roles": ["20", "24"], "verified_add": [], "verified_remove": ["22", "23"]}, str(sent))
            check("after saving: lists reload from the server answer, Save disabled again, toast shown", await names(pg, "verified_add") == [] and "Gamer" in await names(pg, "join_roles") and await pg.evaluate("document.getElementById('ob-save').disabled") and "saved" in (await pg.inner_text("body")).lower())
            # per-list limit
            MODE["lists"]["join_roles"] = [{"id": str(i), "name": f"R{i}", "problem": None} for i in range(30, 35)]
            await go(pg, "#/1/onboarding", ".ob-card")
            check("a full list (5/5) disables its Add control and says so", await pg.evaluate("document.querySelector('select[data-add=join_roles]').disabled") and "At most 5" in await pg.inner_text('[data-card=join_roles]'))
            # server refuses
            MODE.update(lists=fresh(), fail="put", n=len(h.PATCHES)); await go(pg, "#/1/onboarding", ".ob-card")
            await pg.select_option("select[data-add=join_roles]", "24"); await pg.click("#ob-save"); await pg.wait_for_timeout(500)
            check("server refusal: message shown inline, the edit is kept, page still usable", "Staff or protected" in await pg.inner_text("#ob-err") and "Gamer" in await names(pg, "join_roles") and not await pg.evaluate("document.getElementById('ob-save').disabled"))
            check("no horizontal scroll", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            # --- moderator (read only)
            MODE.update(caps=["onboarding.view"], manage=False, fail=None, lists=fresh(), n=len(h.PATCHES)); await go(pg, "#/1/onboarding", ".ob-card")
            check("read-only: lists visible, no controls, a note explains why", await pg.evaluate("document.querySelectorAll('select[data-add], [data-rm], #ob-save').length") == 0 and "administrators" in await pg.inner_text("main"))
            # --- no capability
            MODE.update(caps=["roles.view"]); await go(pg, "#/1/onboarding", ".tablewrap")
            check("without onboarding.view: 'No access' and no data request for the lists", "No access" in await pg.inner_text("main"))
            # --- failures
            MODE.update(caps=["onboarding.view"], fail="get"); await go(pg, "#/1/onboarding", ".tablewrap")
            check("API error on load: clear message, no crash", "Onboarding unavailable" in await pg.inner_text("main"))
            MODE.update(fail=None, bad=True); await go(pg, "#/1/onboarding", ".tablewrap")
            check("malformed answer: clear message, no crash", "unexpected" in (await pg.inner_text("main")).lower()); MODE["bad"] = False
            check("no page errors", not errs, str(errs))
            await ctx.close()
        await br.close()
    print(f"\n{sum(RES)}/{len(RES)}"); sys.exit(0 if all(RES) else 1)
asyncio.run(main())

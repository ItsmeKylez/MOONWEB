"""Optional UI test (Playwright + Chromium, MOCKED stateful api): Role Panels editor (Self-Service gap closing, Stage 2).
Run: python tests/ui_smoke_panels.py [screenshot_dir]  - proves the front end only, not the live bot or a real Discord post."""
import asyncio, os, sys, json, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_fx_harness as h
from playwright.async_api import async_playwright
OUT = sys.argv[1] if len(sys.argv) > 1 else None
RES = []
def check(name, cond, extra=""):
    RES.append(bool(cond)); print(("  ok   " if cond else "  FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
XSS = '<img src=x onerror="window.__xss=1">'
MODE = {"caps": ["panels.view", "panels.manage"], "fail_list": False, "publish_fail": False, "seen": 0, "n": 100}
GUILD = {"id": "1", "name": "Zyn HQ", "icon": None, "members": 321, "staff_only": True, "tier": "admin", "self_service": True}
PICKER = {"channels": [{"id": "10", "name": "roles", "can_send": True}, {"id": "11", "name": "locked", "can_send": False}],
          "roles": [{"id": "20", "name": "Gamer", "problem": None}, {"id": "21", "name": "Artist", "problem": None}, {"id": "22", "name": "Moderator", "problem": "Staff or protected role."},
                    {"id": "23", "name": "Admin", "problem": "Has moderation or admin permissions."}]}
PANELS = {}
def opt(rid, name, label=None, usable=True, problem=None, emoji=None, description=None):
    return {"role_id": rid, "role_name": name, "label": label or name, "emoji": emoji, "description": description, "usable": usable, "problem": problem}
def mk(i, title, options, **kw):
    p = {"id": str(i), "title": title, "description": None, "max_roles": 0, "options": options, "published": False, "channel_id": None, "channel_name": None, "message_id": None}
    p["usable_options"] = sum(1 for o in options if o["usable"]); p.update(kw); return p
def reset():
    PANELS.clear(); MODE["seen"] = len(h.PATCHES); MODE["n"] = 100
    for p in (mk(1, "Games " + XSS, [opt("20", "Gamer", emoji="🎮", description="Plays games " + XSS), opt("21", "Artist")], published=True, channel_id="10", channel_name="roles", message_id="900", max_roles=2),
              mk(2, "Old menu", [opt("20", "Gamer"), opt("23", "Admin", usable=False, problem="Has moderation or admin permissions.")]),
              mk(3, "Empty panel", [])):
        PANELS[p["id"]] = p
def lst():
    can = {"manage": "panels.manage" in MODE["caps"]}
    out = {"items": list(PANELS.values()), "can": can, "limits": {"panels": 25, "options": 25, "title": 200, "description": 2000, "label": 100}}
    if can["manage"]: out["picker"] = PICKER
    return out
def apply(p, data):
    for k in ("title", "description", "max_roles"):
        if k in data: p[k] = data[k]
    if "options" in data:
        p["options"] = [opt(o["role_id"], next((r["name"] for r in PICKER["roles"] if r["id"] == o["role_id"]), "?"), label=o.get("label"), emoji=o.get("emoji"), description=o.get("description")) for o in data["options"]]
        p["usable_options"] = len(p["options"])
orig = h.body_for
def body(path):
    if path == "/api/session": return {"user": h.USERS["7"], "guilds": [GUILD], "invite": "#", "music_admin": False}
    if path.endswith("/mod/me"): return {"tier": "admin", "tier_label": "Admin", "user_id": "7", "caps": MODE["caps"]}
    m = re.search(r"/mod/panels(?:/(\d+))?(?:/(publish|unpublish|delete))?$", path)
    if m:
        write = len(h.PATCHES) > MODE["seen"]; MODE["seen"] = len(h.PATCHES)
        pid, act = m.group(1), m.group(2)
        if not write:
            if pid is None:
                if MODE["fail_list"]: return (500, {"error": "Role panels are unavailable."})
                return lst()
            return PANELS[pid] if pid in PANELS else (404, {"error": "Panel not found."})
        meth, _, data = h.PATCHES[-1]; data = json.loads(data) if data else {}
        if pid is None:
            MODE["n"] += 1; p = mk(MODE["n"], data["title"], []); apply(p, data); PANELS[p["id"]] = p; return (201, p)
        p = PANELS[pid]
        if act is None: apply(p, data); return p
        if act == "publish":
            if MODE["publish_fail"]: return (502, {"error": "Discord refused: the bot lacks permission in that channel."})
            ch = next(c for c in PICKER["channels"] if c["id"] == data["channel_id"])
            p.update(published=True, channel_id=ch["id"], channel_name=ch["name"], message_id="901"); return p
        if act == "unpublish": p.update(published=False, channel_id=None, channel_name=None, message_id=None); p = dict(p); p["message_removed"] = True; return p
        if act == "delete": del PANELS[pid]; return {"ok": True, "message_removed": True}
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
async def dialog(pg, accept):
    await pg.wait_for_selector(".modal .dialog", timeout=3000)
    t = await pg.inner_text(".modal .dialog"); await pg.click(f'.modal [data-r="{1 if accept else 0}"]'); await pg.wait_for_timeout(500); return t
def writes(n0): return [(m, p, json.loads(d) if d else {}) for m, p, d in h.PATCHES[n0:]]
async def main():
    async with async_playwright() as p:
        br = await p.chromium.launch()
        for w, hh in ((1440, 900), (768, 900), (390, 800)):
            ctx = await br.new_context(viewport={"width": w, "height": hh}); pg = await ctx.new_page(); errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            await h.install(pg)
            print(f"== {w}px (admin: view + manage)")
            reset(); MODE.update(caps=["panels.view", "panels.manage"], fail_list=False, publish_fail=False)
            await go(pg, "#/1/ss-panels", ".an-row")
            nav = await pg.evaluate("[...document.querySelectorAll('nav a')].map(a=>a.textContent.trim())")
            check("nav: Role Panels link present in the Self-Service group", "Role Panels" in nav and "Request Queue" in nav, nav)
            t = await pg.inner_text("main")
            tl = t.lower(); check("list: titles, Published / Not published, role counts", "Old menu" in t and "published" in tl and "not published" in tl and "2 roles" in t and "#roles" in t and "pick up to 2" in t)
            check("list: row with an unusable role warns", "can't be offered" in t)
            check("list: HTML in titles is inert", await pg.evaluate("window.__xss === undefined && !document.querySelector('main img[src=x]')"))
            check("list: New panel button for managers", await pg.evaluate("!!document.getElementById('pn-new')"))
            check("no horizontal scroll (list)", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            if OUT: await pg.screenshot(path=os.path.join(OUT, f"pn_list_{w}.png"), full_page=True)

            # ---- new panel
            await pg.click("#pn-new"); await pg.wait_for_selector("#pn-form")
            check("editor opens empty; preview shows no roles yet", "No roles yet" in await pg.inner_text("#pn-preview"))
            check("warning asks for a title", "title" in (await pg.inner_text("#pn-warn")).lower())
            await pg.fill("#pn-title", "Pick <b>roles</b>" + XSS); await pg.fill("#pn-desc", "Choose " + XSS)
            check("preview is inert and escaped", "&lt;b&gt;roles" in await pg.inner_html("#pn-preview") and await pg.evaluate("window.__xss === undefined && !document.querySelector('#pn-preview img[src=x]')"))
            check("counters update", (await pg.inner_text("#pn-tc")).startswith(str(len("Pick <b>roles</b>" + XSS))) and "/2000" in await pg.inner_text("#pn-dc"))
            await pg.fill("#pn-title", "Pick roles")
            await pg.click("#pn-add"); await pg.click("#pn-add")
            check("two empty rows added; warning asks for a role", await pg.evaluate("document.querySelectorAll('.pn-opt').length") == 2 and "Choose a role" in await pg.inner_text("#pn-warn"))
            dis = await pg.evaluate("[...document.querySelectorAll('.pn-opt:first-child select option')].filter(o=>o.disabled).map(o=>o.textContent.split(' — ')[0])")
            check("roles that can't be self-service are disabled with the reason", dis == ["Moderator", "Admin"] and "Staff or protected" in await pg.inner_html(".pn-opt:first-child select"), dis)
            await pg.select_option(".pn-opt:nth-child(1) select[data-f=role_id]", "20"); await pg.select_option(".pn-opt:nth-child(2) select[data-f=role_id]", "20")
            check("duplicate role warns", "twice" in await pg.inner_text("#pn-warn"))
            await pg.select_option(".pn-opt:nth-child(2) select[data-f=role_id]", "21")
            await pg.fill(".pn-opt:nth-child(1) [data-f=emoji]", "🎮"); await pg.fill(".pn-opt:nth-child(2) [data-f=label]", "Artists"); await pg.fill(".pn-opt:nth-child(2) [data-f=description]", "Draw things")
            pv = await pg.inner_text("#pn-preview")
            check("preview lists roles with emoji, label default and description", "🎮 Gamer" in pv and "Artists" in pv and "Draw things" in pv, pv)
            await pg.click(".pn-opt:nth-child(2) [data-move='-1']")
            check("move up reorders (and keeps typed values)", await pg.evaluate("[...document.querySelectorAll('.pn-opt [data-f=role_id]')].map(s=>s.value).join()") == "21,20" and await pg.input_value(".pn-opt:nth-child(1) [data-f=label]") == "Artists")
            await pg.click(".pn-opt:nth-child(1) [data-move='1']")
            await pg.fill("#pn-max", "1")
            n0 = len(h.PATCHES); await pg.click("#pn-save"); await pg.wait_for_timeout(500)
            wr = writes(n0)
            check("Save POSTs the clean body", wr and wr[0][0] == "POST" and wr[0][1].endswith("/mod/panels") and wr[0][2] == {"title": "Pick roles", "description": "Choose " + XSS, "max_roles": 1,
                  "options": [{"role_id": "20", "label": None, "emoji": "🎮", "description": None}, {"role_id": "21", "label": "Artists", "emoji": None, "description": "Draw things"}]}, wr)
            check("after save: the new panel is open, not published", "not published" in (await pg.inner_text(".an-top")).lower() and await pg.evaluate("document.querySelectorAll('.pn-opt').length") == 2)
            # publish
            n0 = len(h.PATCHES); await pg.click("#pn-publish"); await pg.wait_for_timeout(200)
            check("publish without a channel is stopped with a message, nothing sent", "channel" in (await pg.inner_text("#pn-err")).lower() and not writes(n0))
            check("channel the bot can't post in is disabled", await pg.evaluate("document.querySelector('#pn-channel option[value=\"11\"]').disabled"))
            await pg.select_option("#pn-channel", "10"); await pg.click("#pn-publish"); t = await dialog(pg, False)
            check("publish dialog names the channel", "#roles" in t, t)
            check("cancelled dialog sends nothing", not [x for x in writes(n0) if x[1].endswith("/publish")])
            await pg.click("#pn-publish"); await dialog(pg, True); await pg.wait_for_timeout(300)
            wr = [x for x in writes(n0) if x[1].endswith("/publish")]
            check("publish saves first, then POSTs channel + confirm", wr and wr[0][2] == {"channel_id": "10", "confirm": True} and any(x[0] == "PUT" for x in writes(n0)), writes(n0))
            check("now shown as Published with Unpublish + re-publish", "published" in (await pg.inner_text(".an-top")).lower() and "not published" not in (await pg.inner_text(".an-top")).lower() and await pg.evaluate("!!document.getElementById('pn-unpublish')") and "re-publish" in (await pg.inner_text("#pn-publish")).lower())
            if OUT: await pg.screenshot(path=os.path.join(OUT, f"pn_edit_{w}.png"), full_page=True)
            check("no horizontal scroll (editor)", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            n0 = len(h.PATCHES); await pg.click("#pn-unpublish"); t = await dialog(pg, True)
            check("unpublish confirms, posts, goes back to Not published", "deleted" in t and writes(n0)[-1][1].endswith("/unpublish") and "not published" in (await pg.inner_text(".an-top")).lower(), t)
            # dirty back prompt
            await pg.fill("#pn-title", "Changed"); await pg.click("#pn-back"); t = await dialog(pg, False)
            check("leaving with unsaved changes asks first (cancel keeps editing)", "not saved" in t and await pg.evaluate("!!document.getElementById('pn-form')"))
            await pg.click("#pn-back"); await dialog(pg, True); await pg.wait_for_selector(".an-row")

            # ---- existing published panel, XSS in texts, unusable role
            await pg.click("[data-open='1']"); await pg.wait_for_selector("#pn-form")
            check("existing panel: values and options loaded (max 2, emoji)", await pg.input_value("#pn-max") == "2" and await pg.input_value(".pn-opt:nth-child(1) [data-f=emoji]") == "🎮" and "published in #roles" in (await pg.inner_text(".an-top")).lower())
            check("existing panel: HTML inert in inputs and preview", await pg.evaluate("window.__xss === undefined && !document.querySelector('main img[src=x]')"))
            await pg.click("#pn-back"); await pg.wait_for_selector(".an-row")
            await pg.click("[data-open='2']"); await pg.wait_for_selector("#pn-form")
            check("unusable existing role is flagged with its reason", "can't use this role" in await pg.inner_text("#pn-opts") and await pg.evaluate("!!document.querySelector('.pn-opt.pn-bad')"))
            await pg.select_option("#pn-channel", "10"); n0 = len(h.PATCHES); await pg.click("#pn-publish"); await pg.wait_for_timeout(300)
            check("publish blocked client-side while that role is there; nothing sent", "Admin" in await pg.inner_text("#pn-err") and not writes(n0))
            await pg.click(".pn-opt.pn-bad [data-rm]")
            check("removing it clears the problem", await pg.evaluate("document.querySelectorAll('.pn-opt').length") == 1 and not await pg.evaluate("!!document.querySelector('.pn-bad')"))
            MODE["publish_fail"] = True; await pg.click("#pn-publish"); await dialog(pg, True); await pg.wait_for_timeout(400)
            check("Discord refusal shows the server's message and says changes were saved", "Discord refused" in await pg.inner_text("#pn-err") and "saved" in await pg.inner_text("#pn-err"))
            check("panel is still not published after the refusal", "not published" in (await pg.inner_text(".an-top")).lower())
            MODE["publish_fail"] = False
            n0 = len(h.PATCHES); await pg.click("#pn-del"); t = await dialog(pg, True)
            check("delete confirms and POSTs confirm:true", writes(n0)[-1][1].endswith("/delete") and writes(n0)[-1][2] == {"confirm": True} and "2" not in PANELS, t)
            await pg.wait_for_selector(".an-row")
            check("back on the list without the deleted panel", "Old menu" not in await pg.inner_text("main"))
            await pg.click("#pn-new"); await pg.wait_for_selector("#pn-form")
            for _ in range(25): await pg.click("#pn-add")
            check("25-role cap: Add is disabled at the limit", await pg.evaluate("document.querySelectorAll('.pn-opt').length") == 25 and await pg.evaluate("document.getElementById('pn-add').disabled"))
            await pg.click("#pn-back"); await dialog(pg, True); await pg.wait_for_selector(".an-row")
            check(f"{w}px: no JS errors", not errs, errs)

            # ---- states
            print(f"== {w}px (states)")
            MODE["caps"] = ["panels.view"]; reset()
            await go(pg, "#/1/ss-panels", ".an-row")
            check("view-only: no New panel, read-only note", not await pg.evaluate("!!document.getElementById('pn-new')") and "can see the panels" in await pg.inner_text("main"))
            await pg.click("[data-open='1']"); await pg.wait_for_selector("#pn-form")
            check("view-only editor: fields disabled, no save/publish/delete buttons", await pg.evaluate("[...document.querySelectorAll('#pn-form input, #pn-form textarea, #pn-form select')].every(x=>x.disabled) && !document.querySelector('[data-act]') && !document.getElementById('pn-add')"))
            check("view-only still shows the preview", "Gamer" in await pg.inner_text("#pn-preview") or "Games" in await pg.inner_text("#pn-preview"))
            MODE["caps"] = []; await go(pg, "#/1/ss-panels", "main .empty")
            check("no panels.view -> No access", "No access" in await pg.inner_text("main"))
            MODE["caps"] = ["panels.view", "panels.manage"]; MODE["fail_list"] = True
            await go(pg, "#/1/ss-panels", "main .empty")
            check("list API error -> clear message", "unavailable" in await pg.inner_text("main"))
            MODE["fail_list"] = False; PANELS.clear()
            await go(pg, "#/1/ss-panels", "main .empty")
            check("empty state invites the first panel", "No role panels yet" in await pg.inner_text("main") and await pg.evaluate("!!document.getElementById('pn-new')"))
            check(f"{w}px: no JS errors (states)", not errs, errs)
            await ctx.close()
        await br.close()
    n = sum(RES); print(f"\n{n}/{len(RES)}"); sys.exit(0 if n == len(RES) else 1)
asyncio.run(main())

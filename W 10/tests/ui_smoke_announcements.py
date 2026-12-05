"""Optional UI test (Playwright + Chromium, MOCKED stateful api): Announcement Manager (Feature 3, Stage B).
Run: python tests/ui_smoke_announcements.py [screenshot_dir]  - proves the front end only, not the live bot or a real Discord post."""
import asyncio, os, sys, time, json, re
from urllib.parse import parse_qs
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_fx_harness as h
from playwright.async_api import async_playwright
OUT = sys.argv[1] if len(sys.argv) > 1 else None
NOW = int(time.time()); RES = []
def check(name, cond, extra=""):
    RES.append(bool(cond)); print(("  ok   " if cond else "  FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
XSS = '<img src=x onerror="window.__xss=1">'
MODE = {"kind": "staff", "caps": ["announcements.view", "announcements.manage"], "fail_list": False, "send_fail": False, "seen": 0, "n": 100}
GUILD = {"staff": {"id": "1", "name": "Zyn HQ", "icon": None, "members": 321, "staff_only": True, "tier": "senior", "self_service": True},
         "admin": {"id": "1", "name": "Zyn HQ", "icon": None, "members": 321}}
OPTIONS = {"channels": [{"id": "10", "name": "general", "can_send": True, "can_mention_everyone": False},
                        {"id": "11", "name": "locked", "can_send": False, "can_mention_everyone": False},
                        {"id": "12", "name": "news", "can_send": True, "can_mention_everyone": True}],
           "roles": [{"id": "20", "name": "Events", "mentionable": True}, {"id": "21", "name": "Quiet", "mentionable": False}]}
ROWS = {}
def mkrow(i, status, **kw):
    r = {"id": i, "title": f"Row {i}", "body": "text", "color": 0x5865f2, "mention": "none", "image_url": None, "status": status, "scheduled_at": None, "sent_at": None,
         "last_error": None, "created_at": NOW - 5000, "updated_at": NOW - 100, "channel_id": "10", "role_id": None, "message_id": None, "created_by": "7", "updated_by": "7",
         "channel_name": "general", "role_name": None, "editable": status in ("draft", "scheduled", "failed")}
    r.update(kw); return r
def reset():
    ROWS.clear(); MODE["seen"] = len(h.PATCHES); MODE["n"] = 100
    for r in (mkrow(1, "draft", title="Draft " + XSS, body="**bold** and `code` " + XSS),
              mkrow(2, "scheduled", scheduled_at=NOW + 7200, title="Scheduled one"),
              mkrow(3, "sent", sent_at=NOW - 3600, title="Already sent", message_id="999"),
              mkrow(4, "failed", last_error="The bot needs the Mention Everyone permission in #general.", title="Failed one"),
              mkrow(5, "draft", title="Everyone ping", mention="everyone"),
              *[mkrow(10 + k, "sent", sent_at=NOW - 7200 - k, title=f"Old {k}") for k in range(30)]):
        ROWS[r["id"]] = r
def counts():
    c = {k: 0 for k in ("draft", "scheduled", "sending", "sent", "failed")}
    for r in ROWS.values(): c[r["status"]] += 1
    return c
def lst(q):
    items = list(ROWS.values())
    s = q.get("status", [""])[0]
    if s: items = [r for r in items if r["status"] == s]
    pg = int(q.get("page", ["1"])[0]); page = items[(pg - 1) * 25: pg * 25]
    can = {"manage": "announcements.manage" in MODE["caps"], "everyone": "announcements.everyone" in MODE["caps"]}
    out = {"items": page, "total": len(items), "page_size": 25, "counts": counts(), "can": can, "limits": {"title": 256, "body": 4000, "scheduled": 50}, "users": {"7": {"id": "7", "name": "alice", "avatar": None}}}
    if can["manage"]: out["options"] = OPTIONS
    return out
orig = h.body_for
def body(path):
    if path == "/api/session":
        return {"user": h.USERS["7"], "guilds": [GUILD[MODE["kind"]]], "invite": "#", "music_admin": False}
    if path.endswith("/mod/me"): return {"tier": "senior", "tier_label": "Senior", "user_id": "7", "caps": MODE["caps"]}
    m = re.search(r"/mod/announcements(?:/(\d+))?(?:/(schedule|unschedule|send|delete))?$", path)
    if m:
        write = len(h.PATCHES) > MODE["seen"]; MODE["seen"] = len(h.PATCHES)
        aid, act = (int(m.group(1)) if m.group(1) else None), m.group(2)
        if not write:
            if aid is None:
                if MODE["fail_list"]: return (500, {"error": "Announcements are unavailable."})
                return lst(parse_qs(h.LAST["query"]))
            return ROWS[aid] if aid in ROWS else (404, {"error": "Announcement not found."})
        meth, _, data = h.PATCHES[-1]; data = json.loads(data) if data else {}
        if aid is None:                                           # create
            MODE["n"] += 1; r = mkrow(MODE["n"], "draft")
            r.update({k: data[k] for k in ("title", "body", "mention", "image_url", "role_id") if k in data})
            r["channel_id"] = data.get("channel_id"); r["channel_name"] = next((c["name"] for c in OPTIONS["channels"] if c["id"] == data.get("channel_id")), None)
            r["color"] = int(data["color"].lstrip("#"), 16); ROWS[r["id"]] = r; return (201, r)
        r = ROWS[aid]
        if act is None:                                            # PUT
            r.update({k: data[k] for k in ("title", "body", "mention", "image_url", "role_id") if k in data})
            r["channel_id"] = data.get("channel_id"); r["channel_name"] = next((c["name"] for c in OPTIONS["channels"] if c["id"] == data.get("channel_id")), None)
            r["color"] = int(data["color"].lstrip("#"), 16); return r
        if act == "schedule": r.update(status="scheduled", scheduled_at=data["scheduled_at"], editable=True); return r
        if act == "unschedule": r.update(status="draft", scheduled_at=None); return r
        if act == "send":
            if MODE["send_fail"]:
                r.update(status="failed", last_error="Discord refused: Missing Permissions"); return (502, {"error": "Discord refused: Missing Permissions"})
            r.update(status="sent", sent_at=NOW, editable=False); return r
        if act == "delete": del ROWS[aid]; return {"ok": True}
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
def writes(n0=0): return [(m, p, json.loads(d) if d else {}) for m, p, d in h.PATCHES[n0:]]
async def dialog(pg, accept):
    await pg.wait_for_selector(".modal .dialog", timeout=3000)
    t = await pg.inner_text(".modal .dialog"); await pg.click(f'.modal [data-r="{1 if accept else 0}"]'); await pg.wait_for_timeout(500); return t
async def main():
    async with async_playwright() as p:
        br = await p.chromium.launch()
        for w, hh in ((1440, 900), (768, 900), (390, 800)):
            ctx = await br.new_context(viewport={"width": w, "height": hh}); pg = await ctx.new_page(); errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            await h.install(pg)
            print(f"== {w}px (senior staff: view + manage)")
            reset(); MODE.update(kind="staff", caps=["announcements.view", "announcements.manage"], fail_list=False, send_fail=False)
            await go(pg, "#/1/announcements", ".an-row")
            nav = await pg.evaluate("[...document.querySelectorAll('nav a')].map(a=>a.textContent.trim())")
            check("nav: Announcements link present", "Announcements" in nav, nav)
            check("nav: own 'Announcements' group (not under Moderation)", "Announcements" in await pg.evaluate("[...document.querySelectorAll('nav h4')].map(x=>x.textContent.trim())"))
            t = await pg.inner_text("main")
            check("list shows rows with status pills", "Scheduled one" in t and "Already sent" in t and "Failed one" in t and "Draft" in t)
            check("failed row shows its error", "Mention Everyone permission" in t)
            check("filter chips carry counts (All 35)", await pg.evaluate("document.querySelector('[data-status=\"\"]').textContent.includes('35')"))
            check("HTML in titles/bodies is inert", await pg.evaluate("window.__xss === undefined && !document.querySelector('main img[src=x]')"))
            check("New announcement button for managers", await pg.evaluate("!!document.getElementById('an-new')"))
            check("pagination appears (35 rows, 25/page)", "Page 1 of 2" in t)
            check("no horizontal scroll (list)", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            if OUT: await pg.screenshot(path=os.path.join(OUT, f"ann_list_{w}.png"), full_page=True)
            n0 = len(h.PATCHES); await pg.click("[data-status='failed']"); await pg.wait_for_timeout(400)
            check("status chip requests status=failed", "status=failed" in h.LAST["query"], h.LAST["query"])
            check("only failed rows shown", await pg.evaluate("document.querySelectorAll('.an-row').length") == 1)
            await pg.click("[data-status='']"); await pg.wait_for_timeout(300)
            await pg.click("#an-next"); await pg.wait_for_timeout(400)
            check("next page requests page=2", "page=2" in h.LAST["query"], h.LAST["query"])
            await pg.click("#an-prev"); await pg.wait_for_timeout(300)

            # ---- new announcement: live preview, counters, validation
            await pg.click("#an-new"); await pg.wait_for_selector("#an-form")
            check("editor opened empty with preview hint", "Nothing to preview" in await pg.inner_text("#an-preview"))
            check("@everyone/@here NOT offered without announcements.everyone", await pg.evaluate("[...document.querySelectorAll('#an-mention option')].map(o=>o.value).join()") == "none,role")
            check("channel the bot can't post in is disabled", await pg.evaluate("document.querySelector('#an-channel option[value=\"11\"]').disabled"))
            await pg.fill("#an-title", "Hello <b>world</b>" + XSS); await pg.fill("#an-body", "Line **one**\nsecond `x` " + XSS)
            pv = await pg.inner_html("#an-preview")
            check("preview shows title and markdown subset", "Hello &lt;b&gt;world&lt;/b&gt;" in pv and "<b>one</b>" in pv and "<code>x</code>" in pv and "<br>" in pv)
            check("preview is inert (no injected elements)", await pg.evaluate("window.__xss === undefined && !document.querySelector('#an-preview img[src=x]') && !document.querySelector('#an-preview .an-embed-title b')"))
            check("character counters update", (await pg.inner_text("#an-tc")).startswith(str(len("Hello <b>world</b>" + XSS))) and "/4000" in await pg.inner_text("#an-bc"))
            await pg.fill("#an-title", "Server update"); await pg.fill("#an-body", "Maintenance tonight")
            check("warning asks for a channel", "Choose the channel" in await pg.inner_text("#an-warn"))
            await pg.select_option("#an-channel", "10"); await pg.select_option("#an-mention", "role")
            check("role picker appears for 'A role…'", await pg.is_visible("#an-role"))
            check("warning asks for a role", "Choose which role" in await pg.inner_text("#an-warn"))
            await pg.select_option("#an-role", "21")
            check("warns when role isn't mentionable", "isn't mentionable" in await pg.inner_text("#an-warn"))
            await pg.select_option("#an-role", "20")
            check("preview shows the role mention + channel", "@Events" in await pg.inner_text("#an-preview") and "#general" in await pg.inner_text("#an-preview"))
            await pg.fill("#an-colorhex", "#ff0000")
            check("preview bar uses the chosen colour", await pg.evaluate("getComputedStyle(document.querySelector('.an-embed')).borderLeftColor") == "rgb(255, 0, 0)")
            await pg.fill("#an-image", "http://insecure.example/x.png")
            check("non-https image is flagged", "https://" in await pg.inner_text("#an-warn"))
            await pg.fill("#an-image", "")
            check("no horizontal scroll (editor)", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            if OUT: await pg.screenshot(path=os.path.join(OUT, f"ann_edit_{w}.png"), full_page=True)

            # ---- save draft
            n0 = len(h.PATCHES); await pg.click("#an-save"); await pg.wait_for_timeout(600)
            wr = writes(n0)
            check("Save draft POSTs the create body", len(wr) == 1 and wr[0][0] == "POST" and wr[0][1].endswith("/mod/announcements") and wr[0][2] == {"title": "Server update", "body": "Maintenance tonight", "color": "#ff0000", "channel_id": "10", "channel_ids": ["10"], "mention": "role", "role_id": "20", "image_url": None}, wr)   # Stage 3: body also carries channel_ids
            check("editor now shows the saved Draft pill", "Draft" in await pg.inner_text(".an-top"))
            # leaving with unsaved edits asks first
            await pg.fill("#an-title", "Changed")
            await pg.click("#an-back"); t = await dialog(pg, False)
            check("back with unsaved changes asks to discard", "Discard" in t and await pg.evaluate("!!document.getElementById('an-form')"))
            await pg.fill("#an-title", "Server update"); await pg.click("#an-save"); await pg.wait_for_timeout(500)
            check("second save is a PUT to the same id", writes(n0)[-1][0] == "PUT" and writes(n0)[-1][1].endswith("/mod/announcements/101"), writes(n0)[-1][:2])

            # ---- schedule
            n0 = len(h.PATCHES); await pg.click("#an-schedule"); await pg.wait_for_timeout(200)
            check("schedule without a time: message, no request", "date and time" in await pg.inner_text("#an-err") and not writes(n0))
            await pg.fill("#an-when", "2020-01-01T10:00"); await pg.click("#an-schedule"); await pg.wait_for_timeout(200)
            check("schedule in the past: refused client-side, no request", "future" in await pg.inner_text("#an-err") and not writes(n0))
            await pg.fill("#an-when", "2030-01-01T10:00")
            exp = await pg.evaluate("Math.floor(new Date('2030-01-01T10:00').getTime()/1000)")
            await pg.click("#an-schedule"); await pg.wait_for_timeout(700)
            wr = writes(n0)
            check("schedule saves then POSTs an integer Unix time", [x[0] for x in wr] == ["PUT", "POST"] and wr[-1][1].endswith("/schedule") and wr[-1][2] == {"scheduled_at": exp}, wr)
            check("now shows Scheduled + Unschedule", "Scheduled" in await pg.inner_text(".an-top") and await pg.evaluate("!!document.getElementById('an-unsched')"))
            check("Delete disabled while scheduled", await pg.evaluate("document.getElementById('an-del').disabled"))
            n0 = len(h.PATCHES); await pg.click("#an-unsched"); await pg.wait_for_timeout(500)
            check("Unschedule POSTs and returns to Draft", writes(n0)[-1][1].endswith("/unschedule") and "Draft" in await pg.inner_text(".an-top"))

            # ---- send now: confirm text, cancel, confirm
            n0 = len(h.PATCHES); await pg.click("#an-send"); t = await dialog(pg, False)
            check("send dialog names channel and mention", "#general" in t and "@Events" in t, t)
            check("cancel sends nothing", not [x for x in writes(n0) if x[1].endswith("/send")])
            await pg.click("#an-send"); await dialog(pg, True); await pg.wait_for_timeout(500)
            sends = [x for x in writes(n0) if x[1].endswith("/send")]
            check("confirm POSTs /send with confirm:true", len(sends) == 1 and sends[0][2] == {"confirm": True}, sends)
            check("sent announcement becomes read-only", await pg.evaluate("!document.getElementById('an-form')") and "Sent" in await pg.inner_text("main"))
            check("sent view has no save/send buttons", await pg.evaluate("!document.getElementById('an-save') && !document.getElementById('an-send')"))
            n0 = len(h.PATCHES); await pg.click("#an-del"); t = await dialog(pg, True)
            check("deleting a sent one says Discord message stays", "stays" in t or "stay" in t, t)
            check("delete POSTs confirm:true", writes(n0)[-1][1].endswith("/delete") and writes(n0)[-1][2] == {"confirm": True})
            check("back on the list after delete", await pg.evaluate("!!document.querySelector('.an-row')"))

            # ---- send failure keeps the page honest
            MODE["send_fail"] = True
            await pg.click("[data-open='1']"); await pg.wait_for_selector("#an-form")
            await pg.select_option("#an-channel", "10"); await pg.click("#an-send"); await dialog(pg, True); await pg.wait_for_timeout(700)
            check("Discord refusal shows the server's message", "Missing Permissions" in await pg.inner_text("main"))
            check("row is now Failed with its error", "Failed" in await pg.inner_text(".an-top") and ROWS[1]["status"] == "failed")
            MODE["send_fail"] = False

            # ---- read-only rows
            await pg.click("#an-back"); await pg.wait_for_selector(".an-row")
            await pg.click("[data-open='3']"); await pg.wait_for_selector(".an-meta")
            check("sent row opens read-only with preview + 'already posted' note", "already posted" in await pg.inner_text("main") and await pg.evaluate("!document.getElementById('an-form')") and "Already sent" in await pg.inner_text("#an-preview"))
            await pg.click("#an-back"); await pg.wait_for_selector(".an-row")
            await pg.click("[data-open='5']"); await pg.wait_for_selector(".an-meta")
            check("@everyone row is locked without announcements.everyone", "administrator" in await pg.inner_text("main") and await pg.evaluate("!document.getElementById('an-form')"))
            check("no horizontal scroll (read-only)", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            if OUT: await pg.screenshot(path=os.path.join(OUT, f"ann_readonly_{w}.png"), full_page=True)

            # ---- moderator: view only
            print(f"== {w}px (moderator: view only)")
            reset(); MODE["caps"] = ["announcements.view"]
            await go(pg, "#/1/announcements", ".an-row")
            t = await pg.inner_text("main")
            check("no New button, explanation shown", await pg.evaluate("!document.getElementById('an-new')") and "can read announcements but not change" in t)
            check("rows offer View, never Edit", await pg.evaluate("[...document.querySelectorAll('.an-row .btn')].every(b=>b.textContent.trim()==='View')"))
            await pg.click("[data-open='1']"); await pg.wait_for_selector(".an-meta")
            check("detail is read-only, no action buttons", await pg.evaluate("!document.getElementById('an-form') && !document.querySelector('[data-act]')") and "can't change announcements" in await pg.inner_text("main"))

            # ---- admin with @everyone capability
            print(f"== {w}px (can use @everyone)")
            reset(); MODE["caps"] = ["announcements.view", "announcements.manage", "announcements.everyone"]
            await go(pg, "#/1/announcements", ".an-row")
            await pg.click("#an-new"); await pg.wait_for_selector("#an-form")
            check("@everyone and @here offered", await pg.evaluate("[...document.querySelectorAll('#an-mention option')].map(o=>o.value).join()") == "none,everyone,here,role")
            await pg.fill("#an-title", "Big news"); await pg.select_option("#an-channel", "10"); await pg.select_option("#an-mention", "everyone")
            check("warns when bot lacks Mention Everyone in channel", "Mention Everyone" in await pg.inner_text("#an-warn"))
            await pg.select_option("#an-channel", "12")
            check("warning clears in a channel that allows it", "Mention Everyone" not in await pg.inner_text("#an-warn"))
            n0 = len(h.PATCHES); await pg.click("#an-send"); t = await dialog(pg, False)
            check("@everyone send dialog warns it will notify @everyone", "@everyone" in t and "notify" in t, t)
            await pg.click("#an-back"); await dialog(pg, True)
            await pg.click("[data-open='5']"); await pg.wait_for_selector("#an-form")
            check("existing @everyone row is editable with the capability", await pg.evaluate("document.getElementById('an-mention').value") == "everyone")

            # ---- states
            print(f"== {w}px (states)")
            reset(); MODE["caps"] = ["announcements.view"]
            await go(pg, "#/1/announcements", ".an-row")
            MODE["caps"] = []; await go(pg, "#/1/announcements", "main .empty")
            check("no announcements.view -> No access", "No access" in await pg.inner_text("main"))
            MODE["caps"] = ["announcements.view", "announcements.manage"]; MODE["fail_list"] = True
            await go(pg, "#/1/announcements", "main .empty")
            check("list API error -> clear message", "unavailable" in await pg.inner_text("main"))
            MODE["fail_list"] = False; ROWS.clear()
            await go(pg, "#/1/announcements", "main .empty")
            check("empty state invites the first announcement", "No announcements yet" in await pg.inner_text("main") and await pg.evaluate("!!document.getElementById('an-new')"))
            check(f"{w}px: no JS errors", not errs, errs)
            await ctx.close()
        await br.close()
    n = sum(RES); print(f"\n{n}/{len(RES)}"); sys.exit(0 if n == len(RES) else 1)
asyncio.run(main())

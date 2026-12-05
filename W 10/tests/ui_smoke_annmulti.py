"""Optional UI test (Playwright + Chromium, MOCKED stateful api): multi-channel announcements (Stage 3 gap-closing).
Run: python tests/ui_smoke_annmulti.py [screenshot_dir]  - proves the front end only, not the live bot or a real Discord post."""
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
MODE = {"caps": ["announcements.view", "announcements.manage"], "partial": False, "seen": 0, "n": 100}
GUILD = {"id": "1", "name": "Zyn HQ", "icon": None, "members": 321, "staff_only": True, "tier": "senior", "self_service": True}
CH = [("10", "general", True, False), ("11", "locked", False, False), ("12", "news", True, True), ("13", "alerts", True, True), ("14", "extra", True, True)]
OPTIONS = {"channels": [{"id": i, "name": n, "can_send": s, "can_mention_everyone": m} for i, n, s, m in CH], "roles": [{"id": "20", "name": "Events", "mentionable": True}]}
NAME = {i: n for i, n, _, _ in CH}
ROWS = {}
def tg(cid, status="pending", error=None, name=None):
    return {"channel_id": cid, "channel_name": name or NAME.get(cid), "status": status, "message_id": "900" + cid if status == "sent" else None, "error": error, "sent_at": NOW - 60 if status == "sent" else None}
def fin(r):
    t = r["targets"]; r["channel_ids"] = [x["channel_id"] for x in t]; r["channel_id"] = t[0]["channel_id"] if t else None
    r["channel_name"] = t[0]["channel_name"] if t else None
    r["delivery"] = {"total": len(t), "sent": sum(x["status"] == "sent" for x in t), "failed": sum(x["status"] == "failed" for x in t)}; return r
def mkrow(i, status, targets, **kw):
    r = {"id": i, "title": f"Row {i}", "body": "text", "color": 0x5865f2, "mention": "none", "image_url": None, "status": status, "scheduled_at": None, "sent_at": None,
         "last_error": None, "created_at": NOW - 5000, "updated_at": NOW - 100, "role_id": None, "message_id": None, "created_by": "7", "updated_by": "7",
         "role_name": None, "editable": status in ("draft", "scheduled", "failed"), "targets": targets}
    r.update(kw); return fin(r)
def reset():
    ROWS.clear(); MODE["seen"] = len(h.PATCHES); MODE["n"] = 100; MODE["partial"] = False
    for r in (mkrow(1, "draft", [tg("10")], title="Single draft"),
              mkrow(2, "failed", [tg("10", "sent"), tg("12", "failed", "Discord error: Missing Access " + XSS, name="news"), tg("13", "sent")], title="Partial one",
                    last_error="Posted in 2 of 3 channels. #news: Discord error"),
              mkrow(3, "sent", [tg("10", "sent"), tg("12", "sent")], title="Sent to two", sent_at=NOW - 3600, editable=False),
              mkrow(4, "draft", [tg("12", "pending", name="<b>gone</b>" + XSS)], title="Odd name"),
              mkrow(5, "failed", [], title="Legacy failed", channel_id="12", last_error="Discord refused: Missing Permissions", channel_name="news")):
        if r["id"] == 5: r.pop("targets"); r.pop("channel_ids"); r.pop("delivery"); r.update(channel_id="12", channel_name="news")   # an OLD-server row: no per-channel fields at all
        ROWS[r["id"]] = r
def lst(q):
    items = list(ROWS.values()); can = {"manage": "announcements.manage" in MODE["caps"], "everyone": "announcements.everyone" in MODE["caps"]}
    c = {k: 0 for k in ("draft", "scheduled", "sending", "sent", "failed")}
    for r in items: c[r["status"]] += 1
    out = {"items": items, "total": len(items), "page_size": 25, "counts": c, "can": can, "limits": {"title": 256, "body": 4000, "scheduled": 50, "channels": 3}, "users": {"7": {"id": "7", "name": "alice", "avatar": None}}}
    if can["manage"]: out["options"] = OPTIONS
    return out
def apply(r, data):
    for k in ("title", "body", "mention", "image_url", "role_id"):
        if k in data: r[k] = data[k]
    if "channel_ids" in data:
        old = {t["channel_id"]: t for t in r.get("targets", [])}; sent = {c for c, t in old.items() if t["status"] == "sent"}
        if sent - set(data["channel_ids"]): return (409, {"error": "A channel this announcement was already posted in can't be removed from the list."})
        r["targets"] = [old.get(c) or tg(c) for c in data["channel_ids"]]
    r["color"] = int(data["color"].lstrip("#"), 16); fin(r); return r
orig = h.body_for
def body(path):
    if path == "/api/session": return {"user": h.USERS["7"], "guilds": [GUILD], "invite": "#", "music_admin": False}
    if path.endswith("/mod/me"): return {"tier": "senior", "tier_label": "Senior", "user_id": "7", "caps": MODE["caps"]}
    m = re.search(r"/mod/announcements(?:/(\d+))?(?:/(schedule|unschedule|send|delete))?$", path)
    if m:
        write = len(h.PATCHES) > MODE["seen"]; MODE["seen"] = len(h.PATCHES)
        aid, act = (int(m.group(1)) if m.group(1) else None), m.group(2)
        if not write:
            if aid is None: return lst(parse_qs(h.LAST["query"]))
            return ROWS[aid] if aid in ROWS else (404, {"error": "Announcement not found."})
        meth, _, data = h.PATCHES[-1]; data = json.loads(data) if data else {}
        if aid is None:
            MODE["n"] += 1; r = mkrow(MODE["n"], "draft", []); res = apply(r, data); ROWS[r["id"]] = r; return (201, r) if not isinstance(res, tuple) else res
        r = ROWS[aid]
        if act is None: return apply(r, data)
        if act == "send":
            if MODE["partial"]:
                for i, t in enumerate(r["targets"]):
                    if t["status"] != "sent": t.update(tg(t["channel_id"], "sent") if i == 0 else tg(t["channel_id"], "failed", "Discord error: Missing Access"))
                r.update(status="failed", last_error=f"Posted in 1 of {len(r['targets'])} channels. Discord error", editable=True); fin(r)
                return (502, {"error": r["last_error"]})
            r["targets"] = [tg(t["channel_id"], "sent") for t in r["targets"]]; r.update(status="sent", sent_at=NOW, editable=False); return fin(r)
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
async def back(pg):
    await pg.click("#an-back"); await pg.wait_for_timeout(300)
    if await pg.query_selector(".modal .dialog"): await dialog(pg, True)
    await pg.wait_for_selector(".an-row", timeout=4000)
async def opened(pg, aid):
    await pg.click(f'.an-row[data-aid="{aid}"] button.btn'); await pg.wait_for_selector("#an-preview", timeout=4000); await pg.wait_for_timeout(250)
async def main():
    async with async_playwright() as p:
        br = await p.chromium.launch()
        for w, hh in ((1440, 900), (768, 900), (390, 800)):
            ctx = await br.new_context(viewport={"width": w, "height": hh}); pg = await ctx.new_page(); errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            await h.install(pg)
            print(f"== {w}px")
            reset(); MODE["caps"] = ["announcements.view", "announcements.manage"]
            await go(pg, "#/1/announcements", ".an-row")
            row = lambda i: pg.inner_text(f'.an-row[data-aid="{i}"]')
            check("list: single channel shows its name only", "#general" in await row(1) and "more" not in await row(1))
            check("list: multi-channel row says '+N more'", "#general +2 more" in await row(2), await row(2))
            check("list: partial failure says '2 of 3 channels sent'", "2 of 3 channels sent" in await row(2))
            check("list: fully sent multi row says '2 of 2'", "2 of 2 channels sent" in await row(3))
            check("list: OLD row without targets still renders its channel", "#news" in await row(5) and "Missing Permissions" in await row(5))
            check("list: hostile channel name is inert", await pg.evaluate("window.__xss === undefined && !document.querySelector('main img[src=x]')"))
            check("no horizontal scroll (list)", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))

            # ---- partial failure: per-channel delivery + locked channels
            await opened(pg, 2)
            d = await pg.inner_text(".an-deliv")
            check("delivery panel lists every channel with its status", "#general" in d and "#news" in d and "#alerts" in d and d.count("Sent") == 2 and d.count("Failed") == 1, d)
            check("failed channel shows its own error", "Missing Access" in d)
            check("error text is inert", await pg.evaluate("window.__xss === undefined && !document.querySelector('.an-deliv img')"))
            check("explains retry only posts to unsent channels", "only posts in the channels that are not Sent" in await pg.inner_text("#an-form"))
            check("first channel (already sent) can't be changed", await pg.evaluate("document.getElementById('an-channel').disabled"))
            check("already-posted extra channel is locked + ticked", await pg.evaluate("(()=>{const b=document.querySelector('.an-xch input[value=\"13\"]');return b.checked&&b.disabled})()"))
            check("failed (not sent) channel can still be unticked", await pg.evaluate("(()=>{const b=document.querySelector('.an-xch input[value=\"12\"]');return b.checked&&!b.disabled})()"))
            check("'Also post in' is open when several channels are chosen", await pg.evaluate("document.querySelector('.an-more').open"))
            if OUT: await pg.screenshot(path=os.path.join(OUT, f"annmulti_partial_{w}.png"), full_page=True)
            n0 = len(h.PATCHES); await pg.click("#an-save"); await pg.wait_for_timeout(500)
            wr = writes(n0); check("saving keeps all channels in order", len(wr) == 1 and wr[0][2]["channel_ids"] == ["10", "12", "13"] and wr[0][2]["channel_id"] == "10", wr)
            n0 = len(h.PATCHES); await pg.click('.an-xch input[value="12"]'); await pg.click("#an-save"); await pg.wait_for_timeout(500)
            wr = writes(n0); check("unticking a failed channel saves without it", wr and wr[-1][2]["channel_ids"] == ["10", "13"], wr)
            n0 = len(h.PATCHES); await pg.click("#an-send"); t = await dialog(pg, True)
            check("confirm names the number of channels", "2 channels" in t and "#general" in t, t)
            wr = writes(n0); check("send posts confirm after saving", any(p.endswith("/send") and b == {"confirm": True} for m_, p, b in wr), wr)
            check("after a successful retry the row is Sent in both remaining channels", ROWS[2]["status"] == "sent" and all(t["status"] == "sent" for t in ROWS[2]["targets"]) and len(ROWS[2]["targets"]) == 2)

            # ---- read-only sent multi row
            await back(pg); await opened(pg, 3)
            check("sent multi row shows per-channel delivery read-only", "#general" in await pg.inner_text(".an-deliv") and not await pg.query_selector("#an-form"))

            # ---- new announcement with several channels
            await back(pg); await pg.click("#an-new"); await pg.wait_for_selector("#an-form")
            check("'Also post in' list offers every channel", await pg.evaluate("document.querySelectorAll('.an-xch').length") == 5)
            check("channel the bot can't post in is disabled in the list", await pg.evaluate("document.querySelector('.an-xch input[value=\"11\"]').disabled"))
            await pg.fill("#an-title", "Server update"); await pg.fill("#an-body", "Maintenance tonight")
            await pg.select_option("#an-channel", "10"); await pg.click(".an-more summary")
            check("the first channel is not repeated in the list", await pg.evaluate("document.querySelector('.an-xch input[value=\"10\"]').closest('label').hidden"))
            await pg.click('.an-xch input[value="12"]'); await pg.click('.an-xch input[value="13"]')
            check("counter shows how many extra", "2 more" in await pg.inner_text(".an-more summary"))
            check("preview shows '+2 more'", "+2 more" in await pg.inner_text("#an-preview"))
            check("channel limit (3 in this mock) disables the remaining boxes", await pg.evaluate("document.querySelector('.an-xch input[value=\"14\"]').disabled"))
            await pg.click('.an-xch input[value="13"]')
            check("unticking frees the limit again", await pg.evaluate("!document.querySelector('.an-xch input[value=\"14\"]').disabled"))
            await pg.click('.an-xch input[value="14"]')
            n0 = len(h.PATCHES); await pg.click("#an-save"); await pg.wait_for_timeout(500)
            wr = writes(n0); check("Save draft POSTs channel_ids in order + channel_id (first)", len(wr) == 1 and wr[0][0] == "POST" and wr[0][2]["channel_ids"] == ["10", "12", "14"] and wr[0][2]["channel_id"] == "10", wr)
            check("saved draft reopens with 3 pending channels", "Waiting" in await pg.inner_text(".an-deliv") or await pg.evaluate("document.querySelectorAll('.an-xch input:checked').length") == 2)
            # change the first channel: the old first becomes unlistable, the new first leaves the extras
            await pg.select_option("#an-channel", "12")
            n0 = len(h.PATCHES); await pg.click("#an-save"); await pg.wait_for_timeout(500)
            wr = writes(n0); check("choosing a ticked channel as first doesn't duplicate it", wr and wr[-1][2]["channel_ids"] == ["12", "14"], wr)

            # ---- partial failure on send now: honest error + delivery panel
            MODE["partial"] = True
            n0 = len(h.PATCHES); await pg.click("#an-send"); await dialog(pg, True); await pg.wait_for_timeout(600)
            err = await pg.inner_text("#an-err") if await pg.query_selector("#an-err") else ""
            check("partial failure shows the server's reason", "Posted in 1 of 2 channels" in err, err)
            dl = await pg.inner_text(".an-deliv") if await pg.query_selector(".an-deliv") else ""
            check("editor reloaded with honest per-channel status", dl.count("Sent") == 1 and dl.count("Failed") == 1, dl)
            check("row is Failed (not Sent) after a partial send", ROWS[MODE["n"]]["status"] == "failed")
            MODE["partial"] = False

            # ---- warnings per channel
            await back(pg)
            MODE["caps"] = ["announcements.view", "announcements.manage", "announcements.everyone"]
            await go(pg, "#/1/announcements", ".an-row"); await pg.click("#an-new"); await pg.wait_for_selector("#an-form")
            await pg.fill("#an-title", "t"); await pg.select_option("#an-channel", "12"); await pg.select_option("#an-mention", "everyone")
            await pg.click(".an-more summary"); await pg.click('.an-xch input[value="10"]')
            wtxt = await pg.inner_text("#an-warn")
            check("warns about @everyone in the extra channel without the permission", "#general" in wtxt and "Mention Everyone" in wtxt, wtxt)
            n0 = len(h.PATCHES); await pg.click("#an-send"); await pg.wait_for_timeout(400)
            check("blocked client-side while a channel has a problem (no dialog, no request)", not await pg.query_selector(".modal .dialog") and not writes(n0))
            await pg.click('.an-xch input[value="10"]'); await pg.wait_for_timeout(200)
            check("warning clears when the channel is removed", "Mention Everyone" not in await pg.inner_text("#an-warn"))

            # ---- odd data
            await back(pg); await opened(pg, 4)
            check("hostile channel name is escaped in the editor", await pg.evaluate("window.__xss === undefined && !document.querySelector('#an-form img[src=x]')"))
            await back(pg); await opened(pg, 5)
            check("OLD row (no targets) opens with its channel selected", await pg.evaluate("document.getElementById('an-channel').value") == "12")
            n0 = len(h.PATCHES); await pg.click("#an-save"); await pg.wait_for_timeout(400)
            wr = writes(n0); check("saving an old row sends channel_ids [its channel]", wr and wr[-1][2]["channel_ids"] == ["12"], wr)
            check("no horizontal scroll (editor)", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            check(f"{w}px: no JS errors", not errs, errs)
            await ctx.close()
        await br.close()
    n = sum(RES); print(f"\n{n}/{len(RES)}"); sys.exit(0 if n == len(RES) else 1)
asyncio.run(main())

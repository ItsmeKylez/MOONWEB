"""Optional UI test (Playwright + Chromium, MOCKED api): Phase 7b Lockdown page.
Run: python tests/ui_smoke_lockdown.py [screenshot_dir]  - proves the front end only, not the live bot."""
import asyncio, copy, json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_fx_harness as h
from playwright.async_api import async_playwright
OUT = sys.argv[1] if len(sys.argv) > 1 else None
RES = []
def check(name, cond, extra=""):
    RES.append(bool(cond)); print(("  ok   " if cond else "  FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
XSS = '<img src=x onerror="window.__xss=1">'
NOW = int(time.time())

def fresh(can_use=True, can_manage=True, many=0):
    chans = [("10", "general", 0, None), ("11", "chat-open", 0, "allow"), ("12", "announcements", 0, "ro"), ("13", XSS, 30, None), ("14", "no-perm", 0, None)]
    chans += [(str(100 + i), f"extra-{i}", 0, None) for i in range(many)]
    return {"can_use": can_use, "can_manage": can_manage, "users": {"7": {"id": "7", "name": "Boss", "username": "boss"}},
            "chan": [{"id": i, "name": n, "slowmode": s, "prior_if_locked": p, "locked": False, "read_only": p == "ro", "can_lock": i != "14", "can_slowmode": i != "14"} for i, n, s, p in chans],
            "locks": [], "since": None, "by": None, "source": None, "reason": None,
            "raid": {"enabled": True, "panic": False, "lockdown_on_raid": True, "lockdown_minutes": 10, "active_now": False},
            "newmember": {"enabled": False, "minutes": 10, "role_name": "Quarantine", "problem": None, "updated_by": None, "updated_at": None}}
ST = {"d": fresh(), "fail": None}
def view():
    s = ST["d"]; locks = [c for c in s["chan"] if c["locked"]]
    return {"lockdown": {"active": bool(locks), "locked_count": len(locks), "since": s["since"], "by": s["by"], "source": s["source"], "reason": s["reason"], "missing_channels": 0},
            "locked": [{"id": c["id"], "name": c["name"], "prior": c["prior_if_locked"] if c["prior_if_locked"] in ("allow", "deny") else "neutral", "locked_at": s["since"]} for c in locks],
            "channels": [{"id": c["id"], "name": c["name"], "slowmode": c["slowmode"], "locked": c["locked"], "prior": None, "read_only": c["read_only"] and not c["locked"], "can_lock": c["can_lock"], "can_slowmode": c["can_slowmode"]} for c in s["chan"]],
            "raid": s["raid"], "newmember": s["newmember"], "limits": {"slowmode_max": 21600, "minutes_min": 1, "minutes_max": 1440, "reason_max": 200},
            "users": s["users"], "can_use": s["can_use"], "can_manage": s["can_manage"]}
def write(method, path, raw):
    s = ST["d"]; b = json.loads(raw) if raw else {}
    if ST["fail"]: return (409, {"error": ST["fail"]})
    if path.endswith("/lockdown/lock"):
        targets = [c for c in s["chan"] if c["can_lock"] and not c["read_only"]] if b["scope"] == "server" else [c for c in s["chan"] if c["id"] == b["channel_id"]]
        for c in targets: c["locked"] = True
        s["since"], s["by"], s["source"], s["reason"] = NOW - 60, "7", "dashboard", b.get("reason")
        return {"message": f"Locked {len(targets)} channel(s).", "result": {}, "view": view()}
    if path.endswith("/lockdown/unlock"):
        for c in s["chan"]:
            if b["scope"] == "server" or c["id"] == b["channel_id"]: c["locked"] = False
        return {"message": "Unlock done: restored.", "result": {}, "view": view()}
    if path.endswith("/lockdown/slowmode"):
        next(c for c in s["chan"] if c["id"] == b["channel_id"])["slowmode"] = b["seconds"]
        return {"message": "Slowmode set.", "result": {}, "view": view()}
    if path.endswith("/lockdown/newmember"):
        s["newmember"].update(enabled=b["enabled"], minutes=b["minutes"]); return {"message": "New-member restriction saved.", "result": {}, "view": view()}
orig = h.body_for; seen = {"n": 0}
def body(path):
    if len(h.PATCHES) > seen["n"]:
        seen["n"] = len(h.PATCHES); m, p, raw = h.PATCHES[-1]
        if "/mod/lockdown" in p: return write(m, p, raw)
    if path == "/api/session":
        return {"user": h.USERS["7"], "guilds": [{"id": "1", "name": "Zyn HQ", "icon": None, "members": 321}], "invite": "#", "music_admin": False}
    if path.endswith("/mod/me"): return {"tier": "admin", "tier_label": "Administrator", "user_id": "7", "caps": []}
    if path.endswith("/mod/lockdown"): return view()
    return orig(path)
h.body_for = body
def writes(reqs, n0): return [r for r in reqs[n0:] if r[0] != "GET" and "/mod/lockdown" in r[1]]
async def dlg(pg, text="", confirm=True):
    await pg.wait_for_selector(".dialog")
    if text: await pg.fill("#dlg-r", text)
    await pg.click(f".dialog [data-r='{1 if confirm else 0}']"); await pg.wait_for_timeout(450)

async def main():
    async with async_playwright() as p:
        br = await p.chromium.launch()
        for w, hh in ((1440, 900), (768, 900), (390, 800)):
            ctx = await br.new_context(viewport={"width": w, "height": hh}); pg = await ctx.new_page(); errs = []; reqs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.on("request", lambda r: reqs.append((r.method, r.url, r.post_data)) if "/api/" in r.url else None)
            await h.install(pg)
            print(f"== {w}px"); ST.update(d=fresh(), fail=None)
            await pg.goto("http://app.test/#/1/mod-lockdown"); await pg.wait_for_selector("#lk-lock-all"); await pg.wait_for_timeout(300)
            t = await pg.inner_text("main")
            check("real page: no placeholder, sidebar highlights Lockdown", "Not implemented yet" not in t and await pg.evaluate("document.querySelector('nav a[aria-current]').textContent.trim()") == "Lockdown")
            check("shows Not active + Lock server button, no Unlock", "Not active" in t and await pg.query_selector("#lk-unlock-all") is None and "Lock server" in t)
            check("anti-raid summary from real data", "Anti-raid: on" in t and "10 min" in t)
            check("5 channels listed; read-only one has no Lock button; no-perm one is disabled", await pg.evaluate("document.querySelectorAll('tbody tr').length") == 5 and await pg.query_selector("[data-lock='12']") is None and await pg.evaluate("document.querySelector(\"[data-lock='14']\").disabled"))
            check("channel name with HTML is inert", await pg.evaluate("window.__xss === undefined && !document.querySelector('tbody img')"))
            check("current slowmode preselected (30 s on the XSS channel)", await pg.evaluate("document.querySelector(\"[data-slow='13']\").value") == "30")
            check("no horizontal scroll", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            if OUT: await pg.screenshot(path=os.path.join(OUT, f"lockdown_{w}.png"), full_page=True)

            print("-- lock the server")
            n0 = len(reqs)
            await pg.click("#lk-lock-all"); await dlg(pg, confirm=False)
            check("cancel sends nothing", not writes(reqs, n0))
            await pg.click("#lk-lock-all"); await pg.wait_for_selector(".dialog")
            check("dialog explains what happens and offers a reason", "read-only stay as they are" in await pg.inner_text(".dialog") and await pg.is_visible("#dlg-r"))
            await dlg(pg, "raid wave")
            w_ = writes(reqs, n0)
            check("POST scope=server, confirm=true, reason sent", len(w_) == 1 and w_[0][0] == "POST" and w_[0][1].endswith("/mod/lockdown/lock") and json.loads(w_[0][2]) == {"scope": "server", "confirm": True, "reason": "raid wave"}, w_)
            t = await pg.inner_text("main")
            check("now Active with 3 channels, who/how/why, previous permission listed", "Active: 3 channels locked" in t and "Boss" in t and "the dashboard" in t and "raid wave" in t and "Before the lockdown: allowed to write" in t and "default permissions" in t, t[:300])
            check("Unlock server + Lock the rest offered; per-channel Unlock buttons; read-only still no Lock", await pg.query_selector("#lk-unlock-all") is not None and "Lock the rest" in t and await pg.evaluate("document.querySelectorAll('[data-unlock]').length") == 3)
            if OUT: await pg.screenshot(path=os.path.join(OUT, f"lockdown_active_{w}.png"), full_page=True)

            print("-- unlock one channel, then the server")
            n0 = len(reqs)
            await pg.click("[data-unlock='11']"); await dlg(pg)
            w_ = writes(reqs, n0)
            check("POST unlock scope=channel with the channel id (no reason key when blank)", len(w_) == 1 and w_[0][1].endswith("/mod/lockdown/unlock") and json.loads(w_[0][2]) == {"scope": "channel", "channel_id": "11"}, w_)
            check("2 channels left locked", "Active: 2 channels locked" in await pg.inner_text("main"))
            n0 = len(reqs)
            await pg.click("#lk-unlock-all"); await pg.wait_for_selector(".dialog")
            check("unlock dialog says changed-by-hand channels are left alone", "left as it is" in await pg.inner_text(".dialog"))
            await dlg(pg)
            w_ = writes(reqs, n0)
            check("POST unlock scope=server confirm=true", len(w_) == 1 and json.loads(w_[0][2]) == {"scope": "server", "confirm": True}, w_)
            check("back to Not active", "Not active" in await pg.inner_text("main") and await pg.query_selector("#lk-unlock-all") is None)

            print("-- single channel lock + server error")
            n0 = len(reqs)
            await pg.click("[data-lock='10']"); await dlg(pg, "just this one")
            w_ = writes(reqs, n0)
            check("POST lock scope=channel", len(w_) == 1 and json.loads(w_[0][2]) == {"scope": "channel", "channel_id": "10", "reason": "just this one"}, w_)
            ST["fail"] = "Already locked."
            await pg.click("[data-lock='11']"); await dlg(pg)
            check("409 shows a toast and the page stays intact", await pg.is_visible(".toast.err") and "Already locked." in await pg.inner_text(".toast.err") and await pg.query_selector("#lk-lock-all") is not None)
            ST["fail"] = None

            print("-- slowmode")
            n0 = len(reqs)
            await pg.select_option("[data-slow='10']", "300"); await pg.wait_for_timeout(450)
            w_ = writes(reqs, n0)
            check("PUT slowmode with seconds as a number", len(w_) == 1 and w_[0][0] == "PUT" and json.loads(w_[0][2]) == {"channel_id": "10", "seconds": 300}, w_)
            check("select shows the saved value after redraw", await pg.evaluate("document.querySelector(\"[data-slow='10']\").value") == "300")
            ST["fail"] = "Discord refused."
            await pg.select_option("[data-slow='10']", "5"); await pg.wait_for_timeout(450)
            check("failed slowmode change reverts the select to the real value + toast", await pg.evaluate("document.querySelector(\"[data-slow='10']\").value") == "300" and await pg.is_visible(".toast.err"))
            ST["fail"] = None
            check("no-permission channel's slowmode select is disabled", await pg.evaluate("document.querySelector(\"[data-slow='14']\").disabled"))

            print("-- search")
            await pg.fill("#lk-q", "chat"); await pg.wait_for_timeout(150)
            check("search narrows the list and keeps focus/typing", await pg.evaluate("document.querySelectorAll('tbody tr').length") == 1 and await pg.evaluate("document.activeElement.id") == "lk-q")
            await pg.fill("#lk-q", "zzz"); await pg.wait_for_timeout(150)
            check("no match message", "No channel matches" in await pg.inner_text("tbody"))
            await pg.fill("#lk-q", ""); await pg.wait_for_timeout(150)

            print("-- new-member restriction")
            check("shows role name and Save (admin)", "@Quarantine" in await pg.inner_text("main") and await pg.query_selector("#lk-nm-save") is not None)
            n0 = len(reqs)
            await pg.fill("#lk-nm-min", "0"); await pg.click("#lk-nm-save"); await pg.wait_for_timeout(300)
            check("invalid minutes: nothing sent, error toast", not writes(reqs, n0) and await pg.is_visible(".toast.err"))
            await pg.fill("#lk-nm-min", "15"); await pg.click("label.switch:has(#lk-nm-on)"); await pg.wait_for_timeout(100)
            check("nothing sent before Save", not writes(reqs, n0))
            await pg.click("#lk-nm-save"); await pg.wait_for_timeout(450)
            w_ = writes(reqs, n0)
            check("PUT {enabled:true, minutes:15}", len(w_) == 1 and w_[0][0] == "PUT" and json.loads(w_[0][2]) == {"enabled": True, "minutes": 15}, w_)
            check("saved state shown after redraw", await pg.evaluate("document.getElementById('lk-nm-on').checked") and await pg.input_value("#lk-nm-min") == "15")
            ST["d"]["newmember"]["problem"] = "No quarantine role is set for this server (Config → quarantine role)."; ST["d"]["newmember"]["role_name"] = None
            await pg.goto("http://app.test/#/1/mod-staff"); await pg.goto("http://app.test/#/1/mod-lockdown"); await pg.wait_for_selector("#lk-lock-all")
            check("setup problem is explained next to the switch", "No quarantine role is set" in await pg.inner_text("main") and "not set" in await pg.inner_text("main"))
            ST["d"]["newmember"]["problem"] = None; ST["d"]["newmember"]["role_name"] = "Quarantine"
            check("no horizontal scroll (active state)", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))

            print("-- many channels")
            ST.update(d=fresh(many=60))
            await pg.goto("http://app.test/#/1/mod-staff"); await pg.goto("http://app.test/#/1/mod-lockdown"); await pg.wait_for_selector("#lk-lock-all")
            check("only 50 rows rendered + a note about the rest", await pg.evaluate("document.querySelectorAll('tbody tr').length") == 50 and "15 more channels" in await pg.inner_text("main"))

            print("-- viewer without permission")
            ST.update(d=fresh(can_use=False, can_manage=False))
            await pg.goto("http://app.test/#/1/mod-staff"); await pg.goto("http://app.test/#/1/mod-lockdown"); await pg.wait_for_selector("table"); await pg.wait_for_timeout(200)
            t = await pg.inner_text("main")
            check("no lock / unlock / slowmode controls, says who can", await pg.query_selector("#lk-lock-all") is None and await pg.query_selector("[data-lock]") is None and await pg.query_selector("[data-slow]") is None and "Senior moderator" in t)
            check("new-member switch disabled, no Save, says admins only", await pg.evaluate("document.getElementById('lk-nm-on').disabled") and await pg.query_selector("#lk-nm-save") is None and "Only administrators" in t)
            check("slowmode shown as plain text (30 s)", "30 s" in t)
            check(f"{w}px: no JS errors", not errs, str(errs[:2]))
            await ctx.close()
        await br.close()
    ok = sum(RES); print(f"\n{ok}/{len(RES)} ok"); sys.exit(0 if ok == len(RES) else 1)
asyncio.run(main())

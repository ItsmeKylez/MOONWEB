"""Optional UI test (Playwright + Chromium, MOCKED api): Phase 7a Auto Moderation page.
Run: python tests/ui_smoke_automod.py [screenshot_dir]  - proves the front end only, not the live bot."""
import asyncio, copy, json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_fx_harness as h
from playwright.async_api import async_playwright
OUT = sys.argv[1] if len(sys.argv) > 1 else None
RES = []
def check(name, cond, extra=""):
    RES.append(bool(cond)); print(("  ok   " if cond else "  FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
XSS = '<img src=x onerror="window.__xss=1">'
KEYS = [("rate", "Message flood", "threshold", "messages per window", 2, 50, 3, True, 6), ("duplicados", "Repeated messages", "threshold", "similar messages", 2, 20, 3, True, 4),
        ("menciones", "Mass mentions", "threshold", "mentions in one message", 2, 50, 4, True, 6), ("everyone", "@everyone / @here", "switch", None, None, None, 4, True, None),
        ("mayusculas", "Excessive capitals", "threshold", "% capitals", 30, 100, 1, True, 75), ("emojis", "Emoji spam", "threshold", "emojis in one message", 2, 100, 1, True, 10),
        ("saltos", "Line-break spam", "threshold", "line breaks in one message", 2, 100, 1, True, 15), ("adjuntos", "Attachment spam", "threshold", "attachments in one message", 2, 20, 2, True, 5),
        ("invitacion", "Discord invites", "switch", None, None, None, 4, True, None), ("enlace", "Links", "switch", None, None, None, 2, False, None),
        ("caracteres", "Zalgo / invisible characters", "switch", None, None, None, 2, True, None), ("palabra", "Banned words", "words", None, None, None, 3, True, None)]
def fresh(can_edit=True):
    rules = [{"key": k, "label": l, "desc": f"About {l}.", "kind": kind, "unit": u, "min": mn, "max": mx, "always_on": k in ("rate", "palabra"), "default_points": dp, "custom": False,
              "enabled": en, "threshold": th, "server_enabled": en, "server_threshold": th, "points": None, "action": "escalate", "exempt_roles": [], "exempt_channels": [], "log_channel_id": None,
              "updated_by": None, "updated_at": None} for k, l, kind, u, mn, mx, dp, en, th in KEYS]
    return {"master": {"enabled": True, "window_seconds": 5, "delete_message": True, "ladder": {"warn_at": 3, "mute_at": 6, "kick_at": 12, "ban_at": 20, "mute_minutes": 10, "decay": 60}},
            "rules": rules, "actions": [{"key": "escalate", "label": "Add points"}, {"key": "delete", "label": "Delete"}, {"key": "warn", "label": "Warn"}, {"key": "timeout", "label": "Timeout"}],
            "limits": {"points_min": 1, "points_max": 20, "max_exempt": 25}, "cases_7d": 4, "banned_words": 2, "can_edit": can_edit}
ST = {"d": fresh(), "fail": None}
orig = h.body_for; seen = {"n": 0}
def apply_write(method, path, raw):
    d = ST["d"]; body = json.loads(raw) if raw else {}
    if ST["fail"]: return (400, {"error": ST["fail"]})
    if path.endswith("/mod/automod"): d["master"]["enabled"] = body["enabled"]; return d
    key = path.rsplit("/", 1)[1]; r = next(x for x in d["rules"] if x["key"] == key)
    if method == "DELETE":
        base = next(k for k in KEYS if k[0] == key); r.update(custom=False, enabled=base[7], threshold=base[8], points=None, action="escalate", exempt_roles=[], exempt_channels=[], log_channel_id=None)
    else:
        r.update(custom=True, enabled=body["enabled"], threshold=body.get("threshold"), points=body.get("points"), action=body["action"], exempt_roles=body["exempt_roles"], exempt_channels=body["exempt_channels"], log_channel_id=body["log_channel_id"])
    return d
def body(path):
    if len(h.PATCHES) > seen["n"]:                  # the harness logged a write just before asking for the body
        seen["n"] = len(h.PATCHES); m, p, raw = h.PATCHES[-1]
        if "/mod/automod" in p: return apply_write(m, p, raw)
    if path == "/api/session":
        return {"user": h.USERS["7"], "guilds": [{"id": "1", "name": "Zyn HQ", "icon": None, "members": 321}], "invite": "#", "music_admin": False}
    if path.endswith("/meta"):
        m = orig(path); m["roles"] = [{"id": "20", "name": "Mods", "color": None, "managed": False}, {"id": "21", "name": XSS, "color": None, "managed": False}, {"id": "22", "name": "BotRole", "color": None, "managed": True}]
        m["categories"] = [{"id": "70", "name": "Staff area"}]; return m
    if path.endswith("/mod/me"): return {"tier": "admin", "tier_label": "Administrator", "user_id": "7", "caps": []}
    if path.endswith("/mod/automod"): return ST["d"]
    return orig(path)
h.body_for = body
def writes(reqs, n0): return [r for r in reqs[n0:] if r[0] in ("PUT", "DELETE") and "/mod/automod" in r[1]]
async def main():
    async with async_playwright() as p:
        br = await p.chromium.launch()
        for w, hh in ((1440, 900), (768, 900), (390, 800)):
            ctx = await br.new_context(viewport={"width": w, "height": hh}); pg = await ctx.new_page(); errs = []; reqs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.on("request", lambda r: reqs.append((r.method, r.url, r.post_data)) if "/api/" in r.url else None)
            await h.install(pg)
            print(f"== {w}px"); ST.update(d=fresh(), fail=None)
            await pg.goto("http://app.test/#/1/mod-automod"); await pg.wait_for_selector(".am-rule"); await pg.wait_for_timeout(300)
            t = await pg.inner_text("main")
            check("real page: no placeholder, sidebar highlights Auto Moderation", "Not implemented yet" not in t and "Arrives in phase" not in t and await pg.evaluate("document.querySelector('nav a[aria-current]').textContent.trim()") == "Auto Moderation")
            check("12 rules listed", await pg.evaluate("document.querySelectorAll('.am-rule').length") == 12)
            check("links rule shows Off (server-wide off), others On", await pg.evaluate("[...document.querySelectorAll('.am-rule')].find(r=>r.textContent.includes('Links')).textContent.includes('Off')") and await pg.evaluate("document.querySelectorAll('.am-rule .pill.unban').length") == 11)
            check("ladder + counters shown from real data", "warn at 3" in t and "ban at 20" in t and "Automatic actions in the last 7 days: 4" in t and "2 banned words" in t)
            check("no rule is marked Customised before any edit", "Customised" not in t)
            check("no horizontal scroll", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            if OUT: await pg.screenshot(path=os.path.join(OUT, f"automod_{w}.png"), full_page=True)

            n0 = len(reqs)
            await pg.click("[data-open='menciones']"); await pg.wait_for_selector(".am-panel")
            check("panel opens with limit field showing the server-wide value as placeholder", await pg.get_attribute("#am-th", "placeholder") == "6" and await pg.evaluate("document.querySelectorAll('.am-panel').length") == 1)
            await pg.click("[data-open='menciones']"); await pg.click("[data-open='palabra']"); await pg.wait_for_selector(".am-panel")
            check("banned-words rule has no limit field; only one panel open at a time", await pg.query_selector("#am-th") is None and await pg.evaluate("document.querySelectorAll('.am-panel').length") == 1)
            await pg.click("[data-open='palabra']"); await pg.click("[data-open='menciones']"); await pg.wait_for_selector("#am-th")
            check("managed (bot) roles are not offered as exemptions", await pg.evaluate("![...document.querySelectorAll('#am-addrole option')].some(o=>o.textContent==='BotRole')"))
            check("role name with HTML is inert", await pg.evaluate("window.__xss === undefined && !document.querySelector('.am-panel img[src=x]')"))
            await pg.select_option("#am-act", "warn"); await pg.wait_for_timeout(100)
            check("action hint updates", "records a warning" in (await pg.inner_text("#am-hint")))
            await pg.fill("#am-th", "10"); await pg.fill("#am-pt", "2")
            await pg.select_option("#am-addrole", "20"); await pg.wait_for_timeout(100)
            check("adding an exemption keeps what was typed", await pg.input_value("#am-th") == "10" and await pg.input_value("#am-act") == "warn" and await pg.input_value("#am-pt") == "2")
            await pg.select_option("#am-addchan", "70"); await pg.select_option("#am-addchan", "10"); await pg.select_option("#am-log", "11")
            await pg.select_option("#am-addrole", "21"); await pg.click("[data-rm='role:21']"); await pg.wait_for_timeout(100)
            chip = (await pg.inner_text(".am-panel")).lower()
            check("exemption chips shown (role, category, channel); removed role is gone", "@mods ×" in chip and "staff area (category) ×" in chip and "#general ×" in chip and await pg.evaluate("!document.querySelector('[data-rm=\"role:21\"]')"))
            check("nothing sent before Save", not writes(reqs, n0))
            await pg.click("[data-save]"); await pg.wait_for_timeout(500)
            w_ = writes(reqs, n0)
            check("PUT to the rule with the full body", len(w_) == 1 and w_[0][0] == "PUT" and w_[0][1].endswith("/mod/automod/menciones") and json.loads(w_[0][2]) == {"enabled": True, "threshold": 10, "points": 2, "action": "warn", "exempt_roles": ["20"], "exempt_channels": ["70", "10"], "log_channel_id": "11"}, w_)
            t = await pg.inner_text("main")
            check("saved: panel closed, rule marked Customised, summary lists limit / action / exemptions / log", await pg.evaluate("!document.querySelector('.am-panel')") and "Customised" in t and "limit 10 mentions in one message" in t and "3 exemptions" in t and "logs to #mod-log" in t, t[:200])
            if OUT: await pg.screenshot(path=os.path.join(OUT, f"automod_saved_{w}.png"), full_page=True)

            print("-- server error keeps the form open")
            ST["fail"] = "The log channel was not found in this server (it must be a text channel)."
            await pg.click("[data-open='emojis']"); await pg.wait_for_selector("#am-th"); await pg.fill("#am-th", "4")
            await pg.click("[data-save]"); await pg.wait_for_timeout(400)
            check("error shown inside the panel, form still open, value kept", await pg.is_visible(".am-err") and "log channel was not found" in await pg.inner_text(".am-err") and await pg.input_value("#am-th") == "4")
            check("save button usable again after an error", not await pg.evaluate("document.querySelector('[data-save]').disabled"))
            ST["fail"] = None
            await pg.click("[data-close]"); await pg.wait_for_timeout(150)
            n0 = len(reqs)
            await pg.click("[data-open='emojis']"); await pg.click("[data-close]"); await pg.wait_for_timeout(150)
            check("cancel sends nothing", not writes(reqs, n0))

            print("-- reset")
            await pg.click("[data-open='menciones']"); await pg.wait_for_selector("[data-reset]")
            check("reset offered only on a customised rule", await pg.query_selector("[data-reset]") is not None)
            await pg.click("[data-reset]"); await pg.wait_for_selector(".dialog")
            check("reset asks for confirmation first", "server-wide" in (await pg.inner_text(".dialog")) and not writes(reqs, n0))
            await pg.keyboard.press("Escape"); await pg.wait_for_timeout(200)
            check("cancelled confirm sends nothing", not writes(reqs, n0))
            await pg.click("[data-reset]"); await pg.wait_for_selector(".dialog"); await pg.click(".dialog .btn.primary, .dialog [data-r='1']"); await pg.wait_for_timeout(500)
            w_ = writes(reqs, n0)
            check("DELETE sent; rule back to server-wide", len(w_) == 1 and w_[0][0] == "DELETE" and w_[0][1].endswith("/mod/automod/menciones") and "Customised" not in await pg.inner_text("main"), w_)

            print("-- master switch")
            n0 = len(reqs)
            await pg.click("label.switch:has(#am-master)"); await pg.wait_for_timeout(500)
            w_ = writes(reqs, n0)
            check("master toggle PUTs {enabled:false} and says rules do nothing while off", len(w_) == 1 and json.loads(w_[0][2]) == {"enabled": False} and "Rules do nothing while it is off" in await pg.inner_text("main"), w_)

            print("-- read-only viewer")
            ST.update(d=fresh(can_edit=False))
            await pg.goto("http://app.test/#/1/mod-staff"); await pg.goto("http://app.test/#/1/mod-automod"); await pg.wait_for_selector(".am-rule"); await pg.wait_for_timeout(200)
            check("master switch disabled, buttons say View", await pg.evaluate("document.getElementById('am-master').disabled") and await pg.evaluate("[...document.querySelectorAll('[data-open]')].every(b=>b.textContent.trim()==='View')"))
            await pg.click("[data-open='menciones']"); await pg.wait_for_selector(".am-panel")
            check("no Save / Reset, inputs disabled, explains why", await pg.query_selector("[data-save]") is None and await pg.query_selector("[data-reset]") is None and await pg.evaluate("document.getElementById('am-th').disabled") and "Only administrators" in await pg.inner_text(".am-panel"))
            check("no horizontal scroll (panel open)", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            check(f"{w}px: no JS errors", not errs, str(errs[:2]))
            await ctx.close()
        await br.close()
    ok = sum(RES); print(f"\n{ok}/{len(RES)} ok"); sys.exit(0 if ok == len(RES) else 1)
asyncio.run(main())

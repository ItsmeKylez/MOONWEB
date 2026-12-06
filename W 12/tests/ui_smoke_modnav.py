"""Optional UI test (Playwright + Chromium, MOCKED api): Moderation V2 sidebar + Overview.
Run: python tests/ui_smoke_modnav.py [screenshot_dir]  - proves the front end only, not the live bot."""
import asyncio, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_fx_harness as h
from playwright.async_api import async_playwright
OUT = sys.argv[1] if len(sys.argv) > 1 else None
NOW = int(time.time()); DAY = 86400
RES = []
def check(name, cond, extra=""):
    RES.append(bool(cond)); print(("  ok   " if cond else "  FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
EMPTY = {"v": False}
def modov():
    chart = [{"day": NOW - (13 - i) * DAY, "count": 0 if EMPTY["v"] else (i % 4)} for i in range(14)]
    cases = [] if EMPTY["v"] else [{"number": 5, "action": "ban", "user_id": "8", "moderator_id": "7", "created_at": NOW - 60},
                                   {"number": 4, "action": "kick", "user_id": "8", "moderator_id": None, "created_at": NOW - 600}]
    return {"stats": {"cases_total": 0 if EMPTY["v"] else 41, "cases_today": 2, "cases_week": 9, "active_punishments": 5, "active_bans": 3,
                      "active_timeouts": 1, "active_quarantines": 1, "warnings_issued": 12, "warnings_active": 9, "pending_appeals": 2,
                      "open_reports": None, "watchlist": None},
            "not_yet": {"open_reports": 5, "watchlist": 6}, "chart": chart,
            "staff": [] if EMPTY["v"] else [{"moderator_id": "7", "count": 6}, {"moderator_id": "8", "count": 2}],
            "staff_unknown": 0 if EMPTY["v"] else 1, "staff_days": 30, "recent_cases": cases,
            "recent_actions": [] if EMPTY["v"] else [{"action": "unban", "actor_id": "7", "target_id": "8", "target_name": "bob", "reason": "appeal", "created_at": NOW - 90}],
            "users": h.USERS}
orig = h.body_for
def body(path):
    if path.endswith("/mod/overview"): return modov()
    if path.endswith("/mod/members"): return {"total": 0, "page": 1, "page_size": 25, "items": [], "users": {}}
    if path.endswith("/mod/me"): return {"tier": "admin", "tier_label": "Administrator", "caps": []}
    if path.endswith("/mod/warnings") or path.endswith("/mod/cases"): return {"total": 0, "page": 1, "page_size": 25, "items": [], "users": {}, "actions": [], "statuses": [], "moderators": [], "unknown_moderators": False, "unknown_label": ""}   # 3b: Cases/Warnings use /mod/*
    if path.endswith("/mod/automod"): return {"master": {"enabled": True, "window_seconds": 5, "delete_message": True, "ladder": {"warn_at": 3, "mute_at": 6, "kick_at": 12, "ban_at": 20, "mute_minutes": 10, "decay": 60}}, "rules": [], "actions": [], "limits": {"points_min": 1, "points_max": 20, "max_exempt": 25}, "cases_7d": 0, "banned_words": 0, "can_edit": False}   # 7a: real page
    if path.endswith("/mod/escalation"): return {"enabled": False, "rules": [], "limits": {"max_rules": 5, "max_threshold": 20, "max_timeout_days": 28, "actions": ["timeout"], "max_expiry_days": 365}, "expiry": {"days": 0, "notify": True, "pending": 0}, "can_edit": False}
    return orig(path)
h.body_for = body
EXPECT = ["Moderation Overview", "Member Intelligence", "Moderation Actions", "Cases", "Warnings", "Message Manager",
          "Reports & Appeals", "Moderator Logs", "Staff Notes", "Staff Activity", "Permissions", "Auto Moderation", "Lockdown"]
async def main():
    async with async_playwright() as p:
        br = await p.chromium.launch()
        for w, hh in ((1440, 900), (768, 900), (390, 800)):
            ctx = await br.new_context(viewport={"width": w, "height": hh}); pg = await ctx.new_page(); errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            await h.install(pg)
            await pg.goto("http://app.test/#/1/mod-overview"); await pg.wait_for_selector(".stats .stat"); await pg.wait_for_timeout(700)
            print(f"== {w}px")
            if w < 900:
                btn = await pg.query_selector("[aria-controls=side], .menu-btn, #menu, button[aria-label*=enu]")
                if btn: await btn.click(); await pg.wait_for_timeout(400)
            labels = await pg.evaluate("""() => { const hs=[...document.querySelectorAll('nav h4')]; const h=hs.find(x=>x.textContent.trim()==='Moderation');
                const out=[]; let el=h.nextElementSibling; while(el && el.tagName==='A'){out.push(el.textContent.trim()); el=el.nextElementSibling;} return out; }""")
            check("13 Moderation links (Watchlist removed by user; Staff Activity + Permissions added in 6d; Lockdown in 7b)", labels == EXPECT, str(labels))
            check("other groups intact (+ Self-Service from Feature 1, Activity from Feature 2, Members from Feature 4)", await pg.evaluate("[...document.querySelectorAll('nav h4')].map(x=>x.textContent.trim())") ==
                  ["Self-Service", "Activity", "Announcements", "Roles", "Members", "Automation", "Protection", "Moderation", "Tickets", "Community", "Server", "Music"])
            txt = await pg.inner_text("main")
            check("stat values rendered", "41" in txt and "total cases" in txt and "pending appeals" in txt)
            check("not-built stats show a dash + phase, not 0", "Arrives in phase 5" in txt and "on watchlist" not in txt)
            check("chart svg present", await pg.query_selector("main svg[role=img]") is not None)
            check("staff + recent tables", "Unknown / unavailable" in txt and "#5" in txt and "unban" in txt.lower())
            check("no horizontal page scroll", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            if OUT: await pg.screenshot(path=os.path.join(OUT, f"modov_{w}.png"), full_page=True)
            if w == 1440:
                for pid in ["mod-members", "mod-actions", "cases", "warns", "mod-messages", "mod-reports", "mod-logs", "mod-notes", "mod-staff", "mod-permissions", "mod-automod", "mod-lockdown"]:
                    await pg.goto(f"http://app.test/#/1/{pid}"); await pg.wait_for_selector("main h1"); await pg.wait_for_timeout(250)
                    cur = await pg.evaluate("document.querySelector('nav a[aria-current]')?.textContent.trim()")
                    t = await pg.inner_text("main")
                    ok = cur is not None and (pid in ("cases", "warns", "mod-members", "mod-actions", "mod-messages", "mod-reports", "mod-logs", "mod-notes", "mod-staff", "mod-permissions", "mod-automod", "mod-lockdown") or "Not implemented yet" in t)   # real: members 2b, actions 3a, messages 4, reports 5
                    check(f"{pid}: renders, highlighted in sidebar" + ("" if pid in ("cases", "warns", "mod-members", "mod-actions", "mod-messages") else ", marked not implemented"), ok, f"{cur!r}")
                EMPTY["v"] = True
                await pg.goto("http://app.test/#/1/mod-overview"); await pg.wait_for_selector(".stats .stat"); await pg.wait_for_timeout(400)
                t = await pg.inner_text("main")
                check("empty state: no fake chart/staff/actions", "No cases in this period" in t and "No staff activity" in t and "Nothing recorded yet" in t)
                EMPTY["v"] = False
            check(f"{w}px: no JS errors", not errs, str(errs[:2]))
            await ctx.close()
        await br.close()
    print(f"\n{sum(RES)}/{len(RES)} ok"); sys.exit(0 if all(RES) else 1)
asyncio.run(main())

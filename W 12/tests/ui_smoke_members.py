"""Optional UI test (Playwright + Chromium, MOCKED api): Member Intelligence search + profile + staff-only session.
Run: python tests/ui_smoke_members.py [screenshot_dir]  - proves the front end only, not the live bot."""
import asyncio, os, sys, time, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_fx_harness as h
from playwright.async_api import async_playwright
OUT = sys.argv[1] if len(sys.argv) > 1 else None
NOW = int(time.time()); DAY = 86400
RES = []
def check(name, cond, extra=""):
    RES.append(bool(cond)); print(("  ok   " if cond else "  FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
ST = {"staff": False, "empty": False}
XSS = '<img src=x onerror="window.__xss=1">'
def row(i, name, **k):
    r = {"id": i, "name": name, "username": name, "avatar": None, "bot": False, "known": True, "in_server": True, "joined_at": NOW - 2 * DAY,
         "created_at": NOW - 900 * DAY, "cases": 0, "last_case_at": None, "active_punishment": False, "left_at": None}
    r.update(k); return r
SEARCH = {"total": 3, "page": 1, "page_size": 25, "filter": "all", "q": "", "users": {},
          "items": [row("1100000000000000001", XSS + "Eve", cases=3, last_case_at=NOW - 3600, active_punishment=True),
                    row("1100000000000000002", "carol"),
                    row("1100000000000000003", "dave_the_great", in_server=False, joined_at=None, left_at=NOW - 19 * DAY, known=False)]}
def prof(full=True):
    U = {"7": {"id": "7", "name": "alice", "avatar": None}, "8": {"id": "8", "name": "bob", "avatar": None}}
    cases = [{"number": 3, "action": "timeout", "reason": XSS + "raid", "duration": 600, "created_at": NOW - 3600, "status": "active", "ends_at": NOW + 7200, "source": "bot",
              "voided": False, "moderator_id": None, "moderator_name": None, "appeal": None, "evidence_count": 2 if full else None},
             {"number": 2, "action": "warn", "reason": "spam", "duration": None, "created_at": NOW - 3 * DAY, "status": None, "ends_at": None, "source": "bot",
              "voided": True, "moderator_id": "7", "moderator_name": "alice", "appeal": {"status": "pending", "created_at": NOW - 100}, "evidence_count": 0 if full else None}]
    tl = [{"source": "case", "kind": "timeout", "at": NOW - 3600, "number": 3, "reason": XSS + "raid", "moderator_id": None, "duration": 600, "voided": False},
          {"source": "event", "kind": "nickname", "at": NOW - 7000, "actor_id": None, "channel_id": None, "data": {"old": None, "new": XSS}},
          {"source": "event", "kind": "voice_join", "at": NOW - 8000, "actor_id": None, "channel_id": "77", "data": {}},
          {"source": "appeal", "kind": "appeal", "at": NOW - 100, "number": 2, "status": "pending"},
          {"source": "event", "kind": "join", "at": NOW - 2 * DAY, "actor_id": None, "channel_id": None, "data": {}}] * 3
    return {"member": {"id": "1100000000000000001", "known": True, "name": XSS + "Eve", "username": "eve", "global_name": "Eve G", "avatar": None, "bot": False, "created_at": NOW - 900 * DAY},
            "membership": {"in_server": True, "joined_at": NOW - 2 * DAY, "duration_seconds": 2 * DAY, "left_at": None, "last_stay_seconds": None, "joins_recorded": 2,
                           "first_join_recorded": NOW - 5 * DAY, "created_at": NOW - 900 * DAY, "account_age_seconds": 900 * DAY},
            "roles": [{"id": "50", "name": "VIP", "color": None}], "roles_note": None, "timed_out_until": NOW + 3000,
            "invite": {"tracked": True, "latest": {"joined_at": NOW - 2 * DAY, "code": "abc", "inviter_id": "7", "confidence": "likely", "reason": "Another invite disappeared at the same moment.", "candidates": ["abc", "zzz"]},
                       "history": [{"joined_at": NOW - 2 * DAY, "code": "abc", "inviter_id": "7", "confidence": "likely", "reason": None, "candidates": []},
                                   {"joined_at": NOW - 5 * DAY, "code": None, "inviter_id": None, "confidence": "unknown", "reason": "x", "candidates": []}],
                       "invited": {"total": 2, "remaining": 1, "left": 0, "banned": 1, "exact": 1, "likely": 1,
                                   "recent": [{"user_id": "8", "joined_at": NOW - DAY, "confidence": "exact", "in_server": True, "banned": False},
                                              {"user_id": "7", "joined_at": NOW - 4 * DAY, "confidence": "likely", "in_server": False, "banned": True}]},
                       "codes_created": [{"code": "abc", "uses": 3, "max_uses": 0, "created_at": NOW - 50 * DAY, "deleted_at": None}]},
            "moderation": {"cases": cases, "active": [cases[0]], "counts": {"timeout": 1}, "cases_total": 1, "warns": {"total": 2, "active": 1, "expired": 1}, "evidence_visible": full},
            "activity": {"counts_30d": {"voice_join": 4, "nickname": 1, "role_add": 2}, "events": [], "since_note": True},
            "messages": {"deleted": 2, "edited": 1} if full else None,
            "message_log": {"enabled": True, "retention_days": 14, "total": 1, "channels": {"77": "general"}, "recent": [{"id": 1, "message_id": "900", "channel_id": "77", "user_id": "1100000000000000001",
                            "author_name": "eve", "content": XSS + "hi there", "original": None, "attachments": [], "created_at": NOW - 60, "edited_at": None, "deleted_at": None,
                            "deleted_by": None, "preserved": False, "preserved_by": None, "preserved_at": None, "case_number": None, "reason": None}]} if full else None,
            "notes": [{"id": 1, "author_id": "8", "content": "<script>window.__xss=2</script>note", "created_at": NOW - 100}] if full else None,
            "timeline": tl, "timeline_truncated": False, "not_yet": {"reports": 5, "watchlist": 6, "notes_write": 6}, "users": U}
orig = h.body_for
def body(path):
    if path == "/api/session":
        g = {"id": "1", "name": "Zyn HQ", "icon": None, "members": 321}
        if ST["staff"]: g.update(staff_only=True, tier="moderator")
        return {"user": h.USERS["7"], "guilds": [g], "invite": "#", "music_admin": False}
    if path.endswith("/mod/members"): return {**SEARCH, "items": [] if ST["empty"] else SEARCH["items"], "total": 0 if ST["empty"] else 3}
    if "/mod/members/" in path:
        if path.endswith("/404"): return {}
        return prof(not ST["staff"])
    if path.endswith("/mod/overview"):
        return {"stats": {"cases_total": 1, "cases_today": 0, "cases_week": 0, "active_punishments": 0, "active_bans": 0, "active_timeouts": 0, "active_quarantines": 0,
                          "warnings_issued": 0, "warnings_active": 0, "pending_appeals": 0, "open_reports": None, "watchlist": None}, "not_yet": {"open_reports": 5, "watchlist": 6},
                "chart": [{"day": NOW - (13 - i) * DAY, "count": 0} for i in range(14)], "staff": [], "staff_unknown": 0, "staff_days": 30, "recent_cases": [], "recent_actions": [], "users": h.USERS}
    if path.endswith("/mod/me"): return {"tier": "moderator", "tier_label": "Moderator", "caps": []}
    return orig(path)
h.body_for = body
async def main():
    async with async_playwright() as p:
        br = await p.chromium.launch()
        for w, hh in ((1440, 900), (768, 900), (390, 800)):
            ctx = await br.new_context(viewport={"width": w, "height": hh}); pg = await ctx.new_page(); errs = []; reqs = []
            pg.on("pageerror", lambda e: errs.append(str(e))); pg.on("request", lambda r: reqs.append(r.url) if "/api/" in r.url else None)
            await h.install(pg)
            print(f"== {w}px")
            ST["staff"] = False; ST["empty"] = False
            await pg.goto("http://app.test/#/1/mod-members"); await pg.wait_for_selector("main table, main .empty"); await pg.wait_for_timeout(500)
            t = await pg.inner_text("main")
            check("search page renders rows", "carol" in t and "dave_the_great" in t and "Member Intelligence" in t)
            tl = t.lower(); check("status + active punishment shown (pills are uppercased by CSS)", "in server" in tl and "active punishment" in tl and "left" in tl)
            check("HTML in a member name is escaped (no injected element)", await pg.evaluate("window.__xss === undefined && !document.querySelector('main img[src=x]')") and "<img" in t)
            check("no 'Not implemented yet' on this page any more", "Not implemented yet" not in t)
            check("inviter field hidden until 'Invited by' is chosen", await pg.evaluate("document.querySelector('input[name=inviter]').offsetParent === null"))
            await pg.select_option("select[name=filter]", "invited_by"); await pg.wait_for_timeout(400)
            check("inviter field appears", await pg.evaluate("document.querySelector('input[name=inviter]').offsetParent !== null"))
            await pg.fill("input[name=inviter]", "1100000000000000009"); await pg.keyboard.press("Enter"); await pg.wait_for_timeout(400)
            await pg.fill("input[name=q]", "eve"); await pg.keyboard.press("Enter"); await pg.wait_for_timeout(500)
            last = [u for u in reqs if "/mod/members?" in u][-1]
            check("filters sent to the API as query params", "filter=invited_by" in last and "inviter=1100000000000000009" in last and "q=eve" in last, last)
            ST["empty"] = True; await pg.fill("input[name=q]", "zz"); await pg.keyboard.press("Enter"); await pg.wait_for_timeout(500)
            check("empty result state", "No members found" in await pg.inner_text("main")); ST["empty"] = False
            await pg.select_option("select[name=filter]", "all"); await pg.fill("input[name=q]", ""); await pg.keyboard.press("Enter"); await pg.wait_for_timeout(500)
            opts = await pg.evaluate("[...document.querySelectorAll('select[name=filter] option')].map(o=>o.value)")
            check("4D-a: filter list offers no_roles, no_avatar, unverified (old ones kept)", all(k in opts for k in ("no_roles", "no_avatar", "unverified", "all", "left", "invited_by")), str(opts))
            await pg.select_option("select[name=filter]", "unverified"); await pg.keyboard.press("Enter"); await pg.wait_for_timeout(500)
            check("4D-a: choosing 'unverified' sends filter=unverified", "filter=unverified" in [u for u in reqs if "/mod/members?" in u][-1])
            await pg.select_option("select[name=filter]", "all"); await pg.keyboard.press("Enter"); await pg.wait_for_timeout(400)
            check("no horizontal page scroll (search)", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            if OUT: await pg.screenshot(path=os.path.join(OUT, f"mi_search_{w}.png"), full_page=True)
            await pg.click("[data-open='1100000000000000001']"); await pg.wait_for_selector(".mi-head"); await pg.wait_for_timeout(500)
            check("opens the profile via hash route", "mod-members/1100000000000000001" in pg.url)
            check("profile: sidebar still highlights Member Intelligence", await pg.evaluate("document.querySelector('nav a[aria-current]').textContent.trim()") == "Member Intelligence")
            t = await pg.inner_text("main")
            check("overview: stats + membership + roles", "account age" in t and "Joins recorded" in t and "VIP" in t and "Timed out until" in t and "has rejoined" in t)
            check("honest limits listed", "from before this version" in t and "no moderator" in t)
            check("XSS payloads in name/reason/nickname are inert", await pg.evaluate("window.__xss === undefined && !document.querySelector('main img[src=x]')"))
            tabs = await pg.evaluate("[...document.querySelectorAll('[role=tab]')].map(b=>b.textContent.trim())")
            check("7 tabs in order", tabs == ["Overview", "Activity", "Moderation", "Messages", "Invites", "Notes", "Reports"], str(tabs))
            for k, needle in (("activity", "voice sessions"), ("moderation", "Case history"), ("messages", "Open in Message Manager"), ("invites", "How they joined"), ("notes", "Staff notes"), ("reports", "arrive in phase 5")):
                await pg.click(f"#mt-{k}"); await pg.wait_for_timeout(150)
                vis = await pg.evaluate(f"!document.getElementById('mp-{k}').hidden && [...document.querySelectorAll('[role=tabpanel]')].filter(p=>!p.hidden).length===1")
                check(f"tab {k}: shown alone, contains '{needle}'", vis and needle in await pg.inner_text(f"#mp-{k}"))
            await pg.click("#mt-moderation")
            mt = await pg.inner_text("#mp-moderation")
            ml = mt.lower(); check("moderation: unknown moderator, voided flag, appeal, evidence, active-now", "unknown / unavailable" in ml and "voided" in ml and "pending" in ml and "2 files" in ml and "active now" in ml, mt[:300])
            await pg.click("#mt-invites"); it = await pg.inner_text("#mp-invites")
            check("invites: confidence + reason + candidates + counts + not-certain note", "Likely" in it and "Another invite disappeared" in it and "zzz" in it and "never certain" in it and "Join history" in it)
            await pg.click("#mt-messages"); check("messages tab: recorded messages (escaped) + counts + link to Message Manager", "2 deleted and 1 edited" in await pg.inner_text("#mp-messages") and "hi there" in await pg.inner_text("#mp-messages") and "#general" in await pg.inner_text("#mp-messages") and await pg.evaluate("window.__xss === undefined && !document.querySelector('#mp-messages img[src=x]') && !!document.querySelector('#mp-messages a[href$=\"/mod-messages/1100000000000000001\"]')"))
            await pg.click("#mt-notes"); check("notes: read-only here, link to Staff Notes, HTML escaped", "<script>" in await pg.inner_text("#mp-notes") and "Staff Notes" in await pg.inner_text("#mp-notes"))
            await pg.click("#mt-overview"); await pg.focus("#mt-overview"); await pg.keyboard.press("ArrowRight"); await pg.wait_for_timeout(150)
            check("keyboard: arrow moves to next tab", await pg.evaluate("document.getElementById('mt-activity').getAttribute('aria-selected')") == "true")
            check("tab hash kept without reload", "mod-members/1100000000000000001/activity" in pg.url)
            check("no horizontal page scroll (profile)", await pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            if OUT:
                await pg.click("#mt-overview"); await pg.wait_for_timeout(1200); await pg.screenshot(path=os.path.join(OUT, f"mi_profile_{w}.png"), full_page=True)
            await pg.click("#mt-invites"); await pg.click("#mp-invites [data-open]"); await pg.wait_for_timeout(600)
            check("clicking a person opens their profile", "mod-members/" in pg.url)
            # staff-only session: restricted sidebar, hidden sections
            ST["staff"] = True
            ctx2 = await br.new_context(viewport={"width": w, "height": hh}); p2 = await ctx2.new_page(); e2 = []
            p2.on("pageerror", lambda e: e2.append(str(e))); r2 = []; p2.on("request", lambda r: r2.append(r.url) if "/api/" in r.url else None)
            await h.install(p2)
            await p2.goto("http://app.test/#/1/overview"); await p2.wait_for_selector("main h1"); await p2.wait_for_timeout(600)
            check("staff: old admin overview redirects to Moderation Overview", "mod-overview" in p2.url)
            check("staff: no admin-only API call was made (/meta, /overview, /cases)", not any(u.endswith("/api/guilds/1/meta") or u.endswith("/api/guilds/1/overview") or "/cases" in u for u in r2), str(r2))
            if w < 900:
                b = await p2.query_selector("[aria-controls=side]");  await b.click(); await p2.wait_for_timeout(300)
            groups = await p2.evaluate("[...document.querySelectorAll('nav h4')].map(x=>x.textContent.trim())")
            links = await p2.evaluate("[...document.querySelectorAll('nav a')].map(x=>x.textContent.trim())")
            check("staff sidebar: Moderation group (+ Self-Service from Feature 1), no admin groups", groups == ["Self-Service", "Activity", "Announcements", "Roles", "Members", "Automation", "Moderation"], str(groups))
            check("staff sidebar: Cases / Warnings shown since 3b (they use /mod/* routes)", "Cases" in links and "Warnings" in links and "Member Intelligence" in links, str(links))
            await p2.goto("http://app.test/#/1/levels"); await p2.wait_for_timeout(500)
            check("staff: typing an admin-only URL redirects back", "mod-overview" in p2.url)
            await p2.goto("http://app.test/#/1/mod-members/1100000000000000001"); await p2.wait_for_selector(".mi-head"); await p2.wait_for_timeout(400)
            await p2.click("#mt-notes"); check("staff: hidden notes/evidence handled", "Hidden at your staff level" in await p2.inner_text("#mp-notes"))
            await p2.click("#mt-moderation"); check("staff: evidence column says hidden", "hidden" in await p2.inner_text("#mp-moderation"))
            await p2.goto("http://app.test/#/"); await p2.wait_for_selector(".srv"); t = await p2.inner_text("main")
            check("picker lists the staff server, says staff access", "staff access" in t and "moderation staff" in t)
            check(f"{w}px: no JS errors", not errs and not e2, str((errs + e2)[:2]))
            ST["staff"] = False
            await ctx2.close(); await ctx.close()
        await br.close()
    print(f"\n{sum(RES)}/{len(RES)} ok"); sys.exit(0 if all(RES) else 1)
asyncio.run(main())

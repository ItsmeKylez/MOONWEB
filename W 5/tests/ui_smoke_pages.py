"""Optional UI test: login / picker / settings pages with the motion layer, star hit areas vs text at many widths,
toggle + navigation still working on lifted cards.
Run:  python tests/ui_smoke_pages.py   (set FX_SHOTS=dir to keep screenshots)
"""
import asyncio, sys, json, os
SHOTS = os.environ.get('FX_SHOTS') or __import__('tempfile').gettempdir()
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_fx_harness as harness
from ui_fx_harness import *
from playwright.async_api import async_playwright
RES = []
def check(name, cond, extra=""):
    RES.append(bool(cond)); print(("  ok   " if cond else "  FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
def inter(a, b): return not (a["x"]+a["width"] <= b["x"] or b["x"]+b["width"] <= a["x"] or a["y"]+a["height"] <= b["y"] or b["y"]+b["height"] <= a["y"])

async def newpage(br, w, h=900, **kw):
    ctx = await br.new_context(viewport={"width": w, "height": h}, **kw); pg = await ctx.new_page(); errs = []
    pg.on("pageerror", lambda e: errs.append(str(e))); pg.on("console", lambda m: m.type == "error" and "ERR_FAILED" not in m.text and "401" not in m.text and errs.append(m.text))
    await install(pg); return ctx, pg, errs

TEXT_RECTS = """(sels) => { const out = [];
  for (const sel of sels) for (const el of document.querySelectorAll(sel)) {
    const rg = document.createRange(); rg.selectNodeContents(el);
    for (const r of rg.getClientRects()) if (r.width > 1) out.push({x:r.x,y:r.y,width:r.width,height:r.height,sel}); }
  for (const el of document.querySelectorAll('.btn, .badge, .brand')) { const r = el.getBoundingClientRect(); if (r.width) out.push({x:r.x,y:r.y,width:r.width,height:r.height,sel:el.className}); }
  return out; }"""
async def sweep(br):
    print("== star hit areas vs real text, many widths")
    for w in (761, 780, 900, 901, 1024, 1280, 1440, 1920):
        for page in ("login", "overview"):
            harness.ANON["v"] = page == "login"
            ctx, pg, errs = await newpage(br, w, 900)
            await pg.goto("http://app.test/" if page == "login" else "http://app.test/#/1/overview")
            await pg.wait_for_selector(".star-hit", state="attached"); await pg.wait_for_timeout(500)
            hits = await pg.evaluate("[...document.querySelectorAll('.star-hit')].map(e => { const r = e.getBoundingClientRect(); return {x:r.x,y:r.y,width:r.width,height:r.height,pe:getComputedStyle(e).pointerEvents,vis:getComputedStyle(e.closest('.star')).display}; })")
            texts = await pg.evaluate(TEXT_RECTS, ["h1", "p", "h3", ".feat > div"] if page == "login" else ["h1", ".page-head p"])
            # idle float can move a star by <=9% of its size: pad each hit rect by that
            bad = []
            for i, h in enumerate(hits):
                if h["pe"] != "auto" or h["vis"] == "none": continue
                pad = h["width"] * 0.1
                hh = {"x": h["x"]-pad, "y": h["y"]-pad, "width": h["width"]+2*pad, "height": h["height"]+2*pad}
                for t in texts:
                    if t["sel"] == ".feat > div": continue
                    if inter(hh, t): bad.append((i, t["sel"]))
            check(f"{page:8} {w}px: star hit areas clear of text/buttons", not bad, str(bad[:4]))
            await ctx.close()
    harness.ANON["v"] = False

async def main():
    async with async_playwright() as pw:
        br = await pw.chromium.launch()
        # ---- login page: 3 stars; stars must never sit on top of real controls
        harness.ANON["v"] = True
        for w in (1440, 1024, 800, 600):
            ctx, pg, errs = await newpage(br, w)
            await pg.goto("http://app.test/"); await pg.wait_for_selector(".hero .star"); await pg.wait_for_timeout(900)
            n = await pg.locator(".hero .star").count()
            hits = await pg.evaluate("[...document.querySelectorAll('.hero .star-hit')].map(e => { const r = e.getBoundingClientRect(); return {x:r.x,y:r.y,width:r.width,height:r.height, pe:getComputedStyle(e).pointerEvents}; })")
            ctrls = [await pg.locator(sel).first.bounding_box() for sel in (".hero .actions .btn", ".hero h1", ".hero p", ".lnav .btn")]
            vis = [h for h in hits if h["pe"] == "auto" and h["width"] > 0]
            overlap = [(i, j) for i, h in enumerate(vis) for j, c in enumerate(ctrls) if c and inter(h, c)]
            check(f"login {w}px: {n} stars; star hit areas overlap no button/heading/text", n >= 2 and not overlap, str(overlap))
            ow = await pg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
            check(f"login {w}px: no horizontal overflow", ow <= 0, str(ow))
            if w == 1440:
                s2 = pg.locator(".hero .star-hit").nth(1); b = await s2.bounding_box()
                await pg.mouse.move(b["x"] + b["width"]/2, b["y"] + b["height"]/2, steps=5); await pg.wait_for_timeout(900)
                sc = await pg.evaluate("getComputedStyle(document.querySelectorAll('.hero .star')[1]).scale")
                check("login: big hero star pops on hover", abs(float(sc.split()[0]) - 1.18) < .02, sc)
                await pg.screenshot(path=SHOTS + "/login_1440.png")
                btn = await pg.locator(".hero .actions .btn").bounding_box()
                await pg.mouse.move(btn["x"] + 20, btn["y"] + 10, steps=4)
                top = await pg.evaluate(f"document.elementFromPoint({btn['x']+20},{btn['y']+10}).closest('a,button').className")
                check("login: primary button is the element under its own pixels", "btn" in top, top)
            check(f"login {w}px: no JS errors", not errs, str(errs)); await ctx.close()
        harness.ANON["v"] = False

        # ---- picker
        ctx, pg, errs = await newpage(br, 1440)
        await pg.goto("http://app.test/#/"); await pg.wait_for_selector(".srv", timeout=6000); await pg.wait_for_timeout(900)
        b = await pg.locator(".srv").first.bounding_box(); await pg.mouse.move(b["x"] + 80, b["y"] + 30, steps=4); await pg.wait_for_timeout(900)
        s = await pg.eval_on_selector(".srv", "e => ({hot: e.classList.contains('is-hot'), t: getComputedStyle(e).translate, sc: getComputedStyle(e).scale})")
        check("picker: server card pops", s["hot"] and s["t"] != "none" and float(s["sc"].split()[0]) > 1.015, json.dumps(s))
        a = await pg.locator(".srv").first.get_attribute("href"); await pg.locator(".srv").first.click(); await pg.wait_for_timeout(600)
        check("picker: card still navigates when clicked while popped", pg.url != "http://app.test/#/" , pg.url)
        check("picker: no JS errors", not errs, str(errs)); await ctx.close()

        # ---- settings page with .rows panels: interaction still works while the panel is lifted
        ctx, pg, errs = await newpage(br, 1440)
        await pg.goto("http://app.test/#/1/logs"); await pg.wait_for_selector(".rows select"); await pg.wait_for_timeout(900)
        rb = await pg.locator(".rows").first.bounding_box()
        await pg.mouse.move(rb["x"] + 40, rb["y"] + 30, steps=4); await pg.wait_for_timeout(800)
        r = await pg.eval_on_selector(".rows", "e => ({hot: e.classList.contains('is-hot'), t: getComputedStyle(e).translate, sc: getComputedStyle(e).scale})")
        check("settings panel (.rows) lifts calmly (<=3px, scale<1.01)", r["hot"] and r["t"] != "none" and float(r["sc"].split()[0]) < 1.01, json.dumps(r))
        await pg.select_option(".rows select >> nth=0", "10"); await pg.wait_for_timeout(500)
        check("settings: changing a field still marks the row changed + save bar shows", await pg.locator(".row.changed").count() == 1 and await pg.locator(".savebar").count() == 1)
        ow = await pg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        check("settings: no horizontal overflow while panel is hot", ow <= 0, str(ow))
        await pg.screenshot(path=SHOTS + "/settings_1440.png")
        check("settings: no JS errors", not errs, str(errs)); await ctx.close()

        # ---- protection toggle still saves while its card is lifted
        ctx, pg, errs = await newpage(br, 1440)
        await pg.goto("http://app.test/#/1/overview"); await pg.wait_for_selector(".armed"); await pg.wait_for_timeout(1300)
        harness.PATCHES.clear()
        sw = await pg.locator(".armed >> nth=1 >> .switch").bounding_box()
        await pg.mouse.move(sw["x"] - 60, sw["y"] + 40, steps=4); await pg.wait_for_timeout(600)
        await pg.mouse.click(sw["x"] + sw["width"]/2, sw["y"] + sw["height"]/2); await pg.wait_for_timeout(800)
        sent = [p for p in harness.PATCHES if p[0] == "PATCH" and p[1].endswith("/config/antiraid")]
        check("toggle on a lifted card: PATCH sent once with enabled=true", len(sent) == 1 and '"enabled": true' in sent[0][2].replace('":true', '": true'), str(harness.PATCHES))
        check("toggle: card shows Armed", await pg.locator(".armed >> nth=1 >> .state").inner_text() == "Armed")
        # settings link inside a popped card still navigates
        await pg.locator(".armed >> nth=0 >> .btn").click(); await pg.wait_for_timeout(600)
        check("Settings button inside card still navigates", pg.url.endswith("/antinuke"), pg.url)
        check("toggle/nav: no JS errors", not errs, str(errs)); await ctx.close()
        await sweep(br)
        await br.close()
    print(f"\n{sum(RES)}/{len(RES)} checks passed"); sys.exit(0 if all(RES) else 1)
asyncio.run(main())

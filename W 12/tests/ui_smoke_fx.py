"""Optional UI test for the premium motion layer (stars, card/panel pop-up, buttons, background).

Needs Playwright + Chromium. Mocked API only. Desktop (mouse), mobile (touch) and reduced-motion runs.
Run:  python tests/ui_smoke_fx.py      (set FX_SHOTS=dir to keep screenshots)
"""
import asyncio, sys, json, os
SHOTS = os.environ.get('FX_SHOTS') or __import__('tempfile').gettempdir()
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ui_fx_harness import *
from playwright.async_api import async_playwright
RES = []
def check(name, cond, extra=""):
    RES.append(bool(cond)); print(("  ok   " if cond else "  FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))

async def center(pg, sel, i=0):
    b = await pg.locator(sel).nth(i).bounding_box(); return b["x"] + b["width"]/2, b["y"] + b["height"]/2, b

async def desktop(br):
    print("== desktop 1440x900 (mouse)")
    ctx = await br.new_context(viewport={"width": 1440, "height": 900}); pg = await ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.on("console", lambda m: m.type == "error" and "ERR_FAILED" not in m.text and errs.append(m.text))
    await install(pg)
    await pg.goto("http://app.test/#/1/overview"); await pg.wait_for_selector(".armed"); await pg.wait_for_timeout(1400)

    # --- structure & artwork preserved
    check("2 stars on overview", await pg.locator(".star").count() == 2)
    d = await pg.eval_on_selector(".star-art path", "p => p.getAttribute('d')")
    check("original star path untouched", d == "M50 3C53 33 67 47 97 50 67 53 53 67 50 97 47 67 33 53 3 50 33 47 47 33 50 3z")
    check("original gradient defs present", await pg.locator("#starg, #starr, #starclip").count() == 3)

    # --- idle animation: running, float+rotate+sweep+pulse, different timing per star
    info = await pg.evaluate("""() => [...document.querySelectorAll('.star')].map(s => {
        const idle = s.querySelector('.star-idle'), cs = getComputedStyle(idle);
        return { anim: cs.animationName, dur: cs.animationDuration, delay: cs.animationDelay,
                 running: idle.getAnimations().length,
                 pulse: s.getAnimations({subtree:false}).length + getComputedStyle(s, '::before').animationName,
                 sweep: getComputedStyle(s.querySelector('.star-sheen'), '::before').animationName,
                 lum: getComputedStyle(idle, '::before').animationName } })""")
    print("   ", json.dumps(info))
    check("both stars: float + rotate running", all("starfloat" in i["anim"] and "starspin" in i["anim"] and i["running"] >= 2 for i in info))
    check("both stars: sweep + brightness + pulse animations defined", all(i["sweep"] == "starsweep" and i["lum"] == "starlum" and "starpulse" in i["pulse"] for i in info))
    check("timing differs between the two stars", info[0]["dur"] != info[1]["dur"] and info[0]["delay"] != info[1]["delay"])
    # it really moves
    ys = []
    for _ in range(6):
        ys.append(await pg.eval_on_selector(".star-art", "e => e.getBoundingClientRect().top")); await pg.wait_for_timeout(900)
    check("idle star actually moves (float + rotation)", max(ys) - min(ys) > 1.0, str([round(v, 1) for v in ys]))
    await pg.screenshot(path=SHOTS + "/idle_1440.png", clip={"x":1100,"y":60,"width":340,"height":230})

    # --- star hover: scale ~1.15-1.2, upward, glow up, tilt toward cursor, reflection
    sx, sy, sb = await center(pg, ".star-hit", 0)
    rest = await pg.eval_on_selector(".star", "e => { const r = e.getBoundingClientRect(); return [r.width, r.top]; }")
    await pg.mouse.move(sx - 400, sy + 200); await pg.wait_for_timeout(100)
    await pg.mouse.move(sx + sb["width"]*0.28, sy - sb["height"]*0.18, steps=8); await pg.wait_for_timeout(1100)
    h = await pg.evaluate("""() => { const s = document.querySelector('.star'), cs = getComputedStyle(s);
        return { scale: cs.scale, translate: cs.translate, transform: cs.transform, tx: s.style.getPropertyValue('--tx'), ty: s.style.getPropertyValue('--ty'),
                 gx: s.style.getPropertyValue('--gx'), gy: s.style.getPropertyValue('--gy'),
                 glint: getComputedStyle(s.querySelector('.star-sheen'), '::after').opacity,
                 halo: getComputedStyle(s, '::after').opacity,
                 filter: getComputedStyle(s.querySelector('.star-art')).filter, hover: s.matches(':hover') } }""")
    print("   ", json.dumps(h))
    check("star hover detected", h["hover"])
    check("star scale ~1.18", abs(float(h["scale"].split()[0]) - 1.18) < 0.02, h["scale"])
    check("star moved upward", h["translate"].startswith("0px -") , h["translate"])
    check("tilt vars set toward cursor (cursor upper-right: tx>0, ty>0)", float(h["tx"][:-3]) > 0 and float(h["ty"][:-3]) > 0, f'{h["tx"]} {h["ty"]}')
    check("cursor reflection follows (gx>50%, gy<50%)", float(h["gx"][:-1]) > 50 and float(h["gy"][:-1]) < 50, f'{h["gx"]} {h["gy"]}')
    check("reflection + halo visible on hover", float(h["glint"]) > .9 and float(h["halo"]) > .9)
    check("glow/brightness increased", "brightness(1.14)" in h["filter"], h["filter"])
    await pg.screenshot(path=SHOTS + "/star_hover_1440.png", clip={"x":1100,"y":40,"width":340,"height":260})
    # leave -> back to rest
    await pg.mouse.move(600, 600, steps=6); await pg.wait_for_timeout(1600)
    r = await pg.evaluate("""() => { const s = document.querySelector('.star'), cs = getComputedStyle(s);
        return { scale: cs.scale, translate: cs.translate, tx: s.style.getPropertyValue('--tx'), anim: s.querySelector('.star-idle').getAnimations().length } }""")
    check("star returned to scale 1 + origin", r["scale"] in ("none", "1") and r["translate"] in ("none", "0px"), json.dumps(r))
    check("tilt vars cleared; idle animations still running", r["tx"] == "" and r["anim"] >= 2, json.dumps(r))

    # --- cards
    for sel, nm in ((".armed", "protection card"), (".stat", "stat card")):
        cx, cy, cb = await center(pg, sel, 0)
        await pg.mouse.move(cx - 30, cy - 20); await pg.wait_for_timeout(700)
        await pg.mouse.move(cx, cy, steps=5); await pg.wait_for_timeout(900)
        c = await pg.evaluate("""(sel) => { const e = document.querySelector(sel), cs = getComputedStyle(e), a = getComputedStyle(e, '::after');
            return { hot: e.classList.contains('is-hot'), translate: cs.translate, scale: cs.scale, shadow: cs.boxShadow, border: cs.borderColor,
                     light: a.opacity, mx: e.style.getPropertyValue('--mx'), transform: cs.transform } }""", sel)
        lift = float(c["translate"].split()[1][:-2]) if c["translate"] != "none" else 0
        check(f"{nm}: hot + lifted {abs(lift):.0f}px (4-7)", c["hot"] and 4 <= abs(lift) <= 7, json.dumps(c))
        check(f"{nm}: scale 1.015-1.025", 1.015 <= float(c["scale"].split()[0]) <= 1.025, c["scale"])
        check(f"{nm}: glow border + deeper shadow + cursor light", any(k in c["shadow"] for k in ("168, 85, 247", "82, 3, 128")) and "216, 180, 254" in c["border"] and float(c["light"]) > .9 and c["mx"] != "", json.dumps(c))
        if nm == "protection card": await pg.screenshot(path=SHOTS + "/card_hover_1440.png", clip={"x":280,"y":250,"width":760,"height":300})
        await pg.mouse.move(700, 20, steps=4); await pg.wait_for_timeout(1000)
        c2 = await pg.evaluate("(sel) => { const e = document.querySelector(sel), cs = getComputedStyle(e); return { hot: e.classList.contains('is-hot'), t: cs.translate, s: cs.scale, mx: e.style.getPropertyValue('--mx') } }", sel)
        check(f"{nm}: returns to rest", (not c2["hot"]) and c2["t"] in ("none", "0px") and c2["s"] in ("none", "1") and c2["mx"] == "", json.dumps(c2))

    # edge flicker: park the cursor on the bottom edge (inside) of a card -> state must stay stable
    cx, cy, cb = await center(pg, ".armed", 1)
    await pg.mouse.move(cx, cb["y"] + cb["height"] - 2, steps=3)
    flips = []
    for _ in range(12):
        await pg.wait_for_timeout(90); flips.append(await pg.eval_on_selector_all(".armed", "els => els[1].classList.contains('is-hot')"))
    check("no flicker with cursor parked on card edge", all(flips), str(flips))

    # panels
    await pg.goto("http://app.test/#/1/overview"); await pg.wait_for_timeout(300)
    tb = pg.locator(".tablewrap").first
    bb = await tb.bounding_box()
    await pg.mouse.move(bb["x"] + 300, bb["y"] + 40, steps=4); await pg.wait_for_timeout(900)
    p = await tb.evaluate("e => ({ hot: e.classList.contains('is-hot'), t: getComputedStyle(e).translate, s: getComputedStyle(e).scale })")
    check("dashboard panel (table) lifts gently", p["hot"] and p["t"] != "none" and float(p["s"].split()[0]) < 1.01, json.dumps(p))

    # buttons
    btn = pg.locator(".armed .btn").first; bx, by, bb2 = await center(pg, ".armed .btn", 0)
    await pg.mouse.move(bx, by, steps=4); await pg.wait_for_timeout(700)
    b1 = await btn.evaluate("e => ({ s: getComputedStyle(e).scale, sweep: getComputedStyle(e, '::after').animationName })")
    check("button hover: scale ~1.035 + shine sweep", abs(float(b1["s"].split()[0]) - 1.035) < .01 and b1["sweep"] == "btnsweep", json.dumps(b1))
    await pg.mouse.down(); await pg.wait_for_timeout(350)
    b2 = await btn.evaluate("e => ({ s: getComputedStyle(e).scale, t: getComputedStyle(e).translate })")
    check("button press-down: scale ~.96", float(b2["s"].split()[0]) < .98, json.dumps(b2))
    await pg.mouse.move(700, 8); await pg.mouse.up(); await pg.wait_for_timeout(300)
    url_ok = pg.url.endswith("#/1/overview")
    check("pressing + dragging off the button did not navigate", url_ok, pg.url)

    # background + overflow + errors
    bg = await pg.evaluate("""() => ({ html: getComputedStyle(document.documentElement, '::before').animationName, body: getComputedStyle(document.body, '::before').animationName,
        light: getComputedStyle(document.body, '::after').translate, ow: document.documentElement.scrollWidth - document.documentElement.clientWidth })""")
    check("ambient background layers animating (2) + cursor light uses translate", bg["html"] == "atmos" and bg["body"] == "drift" and "px" in bg["light"], json.dumps(bg))
    check("no horizontal overflow after all hovering", bg["ow"] <= 0, str(bg["ow"]))
    check("no JS errors / console errors", not errs, str(errs))
    await ctx.close()

async def mobile(br):
    print("== mobile 390x844 (touch)")
    ctx = await br.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True, device_scale_factor=2); pg = await ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e))); pg.on("console", lambda m: m.type == "error" and "ERR_FAILED" not in m.text and errs.append(m.text))
    await install(pg)
    await pg.goto("http://app.test/#/1/overview"); await pg.wait_for_selector(".armed"); await pg.wait_for_timeout(1400)
    check("mobile: stars idle-animating", await pg.evaluate("document.querySelector('.star-idle').getAnimations().length") >= 2)
    check("mobile: star hit area disabled on touch", await pg.eval_on_selector(".star-hit", "e => getComputedStyle(e).pointerEvents") == "none")
    await pg.tap(".armed >> nth=0"); await pg.wait_for_timeout(600)
    check("mobile: tap does not leave a stuck hover/pop state", await pg.locator(".is-hot").count() == 0)
    check("mobile: no sticky button hover scale", await pg.eval_on_selector(".armed .btn", "e => getComputedStyle(e).scale") in ("none", "1"))
    ow = await pg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    check("mobile: no horizontal overflow", ow <= 0, str(ow))
    check("mobile: no JS errors", not errs, str(errs))
    await pg.screenshot(path=SHOTS + "/mobile_390.png")
    await ctx.close()

async def reduced(br):
    print("== reduced motion")
    ctx = await br.new_context(viewport={"width": 1440, "height": 900}, reduced_motion="reduce"); pg = await ctx.new_page()
    errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
    await install(pg)
    await pg.goto("http://app.test/#/1/overview"); await pg.wait_for_selector(".armed"); await pg.wait_for_timeout(800)
    check("reduced: no star animations", await pg.evaluate("document.querySelector('.star-idle').getAnimations().length") == 0)
    check("reduced: no background animation", await pg.evaluate("getComputedStyle(document.documentElement, '::before').animationName") == "none")
    cx, cy, _ = await center(pg, ".armed", 0); await pg.mouse.move(cx, cy, steps=4); await pg.wait_for_timeout(500)
    check("reduced: card does not pop", await pg.locator(".is-hot").count() == 0)
    sx, sy, _ = await center(pg, ".star-hit", 0); await pg.mouse.move(sx, sy, steps=4); await pg.wait_for_timeout(500)
    check("reduced: star does not pop", await pg.eval_on_selector(".star", "e => getComputedStyle(e).scale") in ("none", "1"))
    check("reduced: no errors", not errs, str(errs)); await ctx.close()

async def main():
    async with async_playwright() as pw:
        br = await pw.chromium.launch()
        await desktop(br); await mobile(br); await reduced(br); await br.close()
    print(f"\n{sum(RES)}/{len(RES)} checks passed"); sys.exit(0 if all(RES) else 1)
asyncio.run(main())

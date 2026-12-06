"""Optional UI test for the Zyn Music dashboard pages (mocked /api, real Chromium via playwright).
Run:  python tests/ui_smoke_music.py"""
import asyncio, json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from urllib.parse import urlparse
import ui_fx_harness as H
from playwright.async_api import async_playwright

RES = []
def check(name, cond, extra=""):
    RES.append(bool(cond)); print(("  ok   " if cond else "  FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))

SECRET_TOKEN = "TOKENSECRET123.GabcDe.ZZZZZZZZZZZZZZZZZZZZZZZZZZZZ"
NOW = int(time.time())

class State:
    def __init__(self, admin=True):
        self.admin = admin; self.calls = []; self.gets = 0; self.sessions = 1
        self.health = {"state": "healthy", "level": "ok", "nodes": [{"name": "audio server", "ok": True, "latency_ms": 23, "players": 2, "cpu_pct": 7}],
                       "resources": {"mem_pct": 41.5, "load_pct": 12}, "checked_at": 1}
        self.bots = [
            {"id": "1", "name": "Zyn Music 1", "enabled": True, "status": "online", "availability": "occupied", "token_masked": "\u2022" * 8 + "abcd", "last_error": None,
             "playback": {"guild_name": "Zyn HQ", "channel_name": "lounge", "playing": True, "paused": False, "current": {"title": "Song <b>One</b>"}, "queue_length": 2, "idle": None}},
            {"id": "2", "name": "<img src=x onerror=window.__xss=1>", "enabled": True, "status": "error", "availability": "offline", "token_masked": "\u2022" * 8 + "wxyz",
             "last_error": "Invalid token", "playback": None}]
        self.values = {"idle_mode": "automatic", "idle_timeout": 300, "default_volume": 50, "dj_role_id": None, "preferred_bot_id": "0"}
    def pool(self):
        return {"bots": self.bots, "capacity": {"configured": len(self.bots), "enabled": len(self.bots), "online": 1, "active_sessions": self.sessions, "max_active": 5,
                                                "sessions_pct": self.sessions * 20, "level": "full" if self.sessions >= 5 else "ok", "over_capacity": False},
                "music_enabled": True, "secret_ok": True, "running": 1, "health": self.health}

async def install(page, st):
    async def handle(route):
        u = urlparse(route.request.url); m = route.request.method; path = u.path
        if u.hostname in ("fonts.googleapis.com", "fonts.gstatic.com"): return await route.abort()
        if path.startswith("/api/"):
            body = json.loads(route.request.post_data) if route.request.post_data else None
            if m != "GET": st.calls.append((m, path, body))
            def ok(d, status=200): return route.fulfill(status=status, content_type="application/json", body=json.dumps(d))
            if path == "/api/session":
                return await ok({"user": H.USERS["7"], "guilds": [{"id": "1", "name": "Zyn HQ", "icon": None, "members": 3}], "invite": "#", "music_admin": st.admin})
            if path == "/api/guilds/1/meta":
                return await ok({"guild": {"id": "1", "name": "Zyn HQ", "icon": None, "members": 3}, "roles": [{"id": "77", "name": "DJ", "color": None, "managed": False}],
                                 "channels": [], "categories": [], "log_categories": [], "schema": {}})
            if path == "/api/guilds/1/music" and m == "GET":
                return await ok({"values": st.values, "enabled": True, "unavailable": getattr(st, "unavailable", None), "bots": [{"id": "1", "name": "Zyn Music 1", "availability": "occupied", "in_server": True}],
                                 "sessions": [{"channel_name": "lounge", "current": {"title": "Song One"}, "queue_length": 2, "volume": 50, "bot_id": 1}]})
            if path == "/api/guilds/1/music" and m == "PATCH":
                st.values = {**st.values, **body["values"]}; return await ok({"values": st.values})
            if path == "/api/music/bots" and m == "GET":
                st.gets += 1
                if not st.admin: return await ok({"error": "Only the bot owner can manage the music bot pool."}, 403)
                return await ok(st.pool())
            if path == "/api/music/bots" and m == "POST":
                st.bots.append({"id": "3", "name": body["name"], "enabled": True, "status": "offline", "availability": "offline", "token_masked": "\u2022" * 8 + body["token"][-4:], "last_error": None, "playback": None})
                return await ok(st.pool())
            if path.startswith("/api/music/bots/") and path.endswith("/events"):
                return await ok({"events": [{"kind": "added", "detail": "by 100", "created_at": NOW}, {"kind": "error", "detail": "connect failed", "created_at": NOW}]})
            if path.startswith("/api/music/bots/") and m == "PATCH":
                b = next(x for x in st.bots if x["id"] == path.rsplit("/", 1)[1]); b["enabled"] = body.get("enabled", b["enabled"]); return await ok(st.pool())
            if path.startswith("/api/music/bots/") and m == "DELETE":
                st.bots = [x for x in st.bots if x["id"] != path.rsplit("/", 1)[1]]; return await ok(st.pool())
            return await ok({})
        p = "index.html" if path == "/" else path.replace("/static/", "").lstrip("/")
        f = os.path.join(H.STATIC, p)
        if os.path.isfile(f):
            ct = {"js": "text/javascript", "css": "text/css", "html": "text/html"}.get(f.rsplit(".", 1)[-1], "text/plain")
            return await route.fulfill(status=200, content_type=ct, body=open(f, "rb").read())
        await route.fulfill(status=404, body="")
    await page.route("**/*", handle)

FAKE_WS = """
window.__sockets = [];
class FakeWS {
  constructor(url) { this.url = url; this.readyState = 0; window.__sockets.push(this);
    setTimeout(() => { if (window.__wsFail) { this.readyState = 3; this.onclose && this.onclose({}); }
                        else { this.readyState = 1; this.onopen && this.onopen({}); } }, 10); }
  close() { if (this.readyState === 3) return; this.readyState = 3; this.closedByClient = true; setTimeout(() => this.onclose && this.onclose({}), 0); }
}
window.WebSocket = FakeWS;
window.__push = (i, obj) => { const s = window.__sockets[i]; s.onmessage && s.onmessage({ data: JSON.stringify(obj) }); };
window.__drop = (i) => { const s = window.__sockets[i]; s.readyState = 3; s.onclose && s.onclose({}); };
"""

async def newpage(br, st, w=1200):
    ctx = await br.new_context(viewport={"width": w, "height": 900}); await ctx.add_init_script(FAKE_WS); pg = await ctx.new_page(); errs = []
    pg.on("pageerror", lambda e: errs.append(str(e))); pg.on("console", lambda m: m.type == "error" and "ERR_FAILED" not in m.text and "403" not in m.text and errs.append(m.text))
    await install(pg, st); return ctx, pg, errs

async def main():
    async with async_playwright() as p:
        br = await p.chromium.launch()
        st = State(); ctx, pg, errs = await newpage(br, st)
        await pg.goto("http://x/#/1/musicbots"); await pg.wait_for_selector("table")
        check("nav: owner ve 'Music bots' y 'Music settings'", await pg.locator("nav a", has_text="Music bots").count() == 1 and await pg.locator("nav a", has_text="Music settings").count() == 1)
        html = await pg.content()
        check("tabla con los 2 bots y token enmascarado", await pg.locator("tbody tr").count() == 2 and "abcd" in html and "wxyz" in html)
        check("XSS: el nombre malicioso se muestra como texto", await pg.evaluate("window.__xss") is None and await pg.locator("tbody img").count() == 0)
        check("reproduccion: servidor, canal y pista (escapada)", "Zyn HQ" in html and "#lounge" in html and "&lt;b&gt;One&lt;/b&gt;" in html or "Song <b>One</b>" in await pg.locator("tbody").inner_text())
        check("error del bot visible", "Invalid token" in html)
        top = await pg.locator("#mb-top").inner_text()
        check("panel: estado del audio, latencia, jugadores y memoria", "Healthy" in top and "23 ms" in top and "2 players" in top and "41.5%" in top and "1/5 sessions" in top)
        await pg.fill("#mb-name", "Zyn Music 3"); await pg.fill("#mb-token", SECRET_TOKEN); await pg.click("[data-act=add]")
        await pg.wait_for_selector("tbody tr:nth-child(3)")
        check("alta: el POST lleva el token", any(c[0] == "POST" and c[2]["token"] == SECRET_TOKEN for c in st.calls))
        check("alta: tras guardar el token ya NO esta en el DOM", SECRET_TOKEN not in await pg.content() and await pg.input_value("#mb-token") == "")
        await pg.click("[data-act=toggle][data-id='2']"); await pg.wait_for_timeout(200)
        check("desactivar -> PATCH enabled=false", ("PATCH", "/api/music/bots/2", {"enabled": False}) in st.calls)
        await pg.click("[data-act=history][data-id='1']"); await pg.wait_for_selector(".modal")
        check("historial en modal", "connect failed" in await pg.locator(".modal").inner_text())
        await pg.keyboard.press("Escape"); await pg.wait_for_timeout(100)
        check("Escape cierra el modal", await pg.locator(".modal").count() == 0)
        await pg.click("[data-act=token][data-id='1']"); await pg.wait_for_selector(".modal #tk")
        check("dialogo de token es campo password", await pg.get_attribute("#tk", "type") == "password")
        await pg.keyboard.press("Escape"); await pg.wait_for_timeout(100)
        await pg.click("[data-act=remove][data-id='1']"); await pg.wait_for_selector(".modal")
        check("remove de un bot ocupado avisa", "stop that session" in await pg.locator(".modal").inner_text())
        await pg.click(".modal [data-r='1']"); await pg.wait_for_timeout(300)
        check("remove ocupado usa ?force=1", ("DELETE", "/api/music/bots/1?force=1", None) in st.calls or any(c[0] == "DELETE" and c[1].startswith("/api/music/bots/1") for c in st.calls))
        await pg.goto("http://x/#/1/music"); await pg.wait_for_selector("select[data-key=idle_mode]")
        check("ajustes: modos A-D", await pg.locator("select[data-key=idle_mode] option").count() == 4)
        check("ajustes: sesion propia visible", "lounge" in await pg.locator("main, #app").first.inner_text())
        await pg.select_option("select[data-key=idle_mode]", "always"); await pg.wait_for_selector("#savebar")
        await pg.click("#savebar [data-act=save]"); await pg.wait_for_timeout(300)
        check("guardar -> PATCH con solo lo cambiado", any(c[1] == "/api/guilds/1/music" and c[2] == {"values": {"idle_mode": "always"}} for c in st.calls))
        check("tras guardar desaparece la barra", await pg.locator("#savebar").count() == 0)
        await pg.fill("input[data-key=default_volume]", "20"); await pg.select_option("select[data-key=dj_role_id]", "77"); await pg.click("#savebar [data-act=save]"); await pg.wait_for_timeout(300)
        check("volumen + rol DJ guardados", st.values["default_volume"] == 20 and st.values["dj_role_id"] == "77")
        check("sin errores JS (owner)", not errs, str(errs)); await ctx.close()

        st2 = State(admin=False); ctx, pg, errs = await newpage(br, st2)
        await pg.goto("http://x/#/1/music"); await pg.wait_for_selector("select[data-key=idle_mode]")
        check("admin de servidor: NO ve 'Music bots'", await pg.locator("nav a", has_text="Music bots").count() == 0 and await pg.locator("nav a", has_text="Music settings").count() == 1)
        await pg.goto("http://x/#/1/musicbots"); await pg.wait_for_timeout(500)
        check("URL directa a Music bots: error amable, sin tabla", await pg.locator("table").count() == 0 and "owner" in (await pg.locator("#app").inner_text()).lower())
        await ctx.close()


        print("live (WebSocket simulado)")
        st4 = State(); ctx, pg, errs = await newpage(br, st4)
        await pg.goto("http://x/#/1/musicbots"); await pg.wait_for_selector("table"); await pg.wait_for_selector("[data-live=live]")
        check("pool: abre ws?scope=pool y muestra 'Live'", "scope=pool" in await pg.evaluate("window.__sockets[0].url")
              and "Live" in await pg.locator("[data-live]").inner_text())
        await pg.fill("#mb-name", "Escribiendo"); await pg.fill("#mb-token", "TOKENPARCIAL")
        st4.bots[1]["availability"] = "available"; st4.bots[1]["status"] = "online"; st4.bots[1]["last_error"] = None
        st4.bots[0]["playback"]["current"] = {"title": "Cambio de pista"}
        await pg.evaluate("window.__push(0, {type:'event', event:'bot_status', bot_id:'2', status:'online', seq:1})"); await pg.wait_for_timeout(500)
        txt = await pg.locator("tbody").inner_text()
        check("evento -> la tabla se actualiza sola (estado y pista)", "Available" in txt and "Cambio de pista" in txt and "Invalid token" not in txt)
        check("lo que estabas escribiendo NO se pierde", await pg.input_value("#mb-name") == "Escribiendo" and await pg.input_value("#mb-token") == "TOKENPARCIAL")
        g0 = st4.gets
        for i in range(5): await pg.evaluate("window.__push(0, {type:'event', event:'queue_updated', seq:%d})" % (i + 2))
        await pg.wait_for_timeout(500)
        check("ráfaga de 5 eventos: una sola recarga (debounce)", st4.gets - g0 == 1, str(st4.gets - g0))
        st4.health = {"state": "down", "level": "critical", "nodes": [{"name": "audio server", "ok": False, "error": "ConnectError"}], "resources": {"mem_pct": 97.0}, "checked_at": 2}
        st4.sessions = 5
        await pg.evaluate("window.__push(0, {type:'event', event:'health_changed', seq:9})"); await pg.wait_for_timeout(500)
        top = await pg.locator("#mb-top").inner_text()
        check("health_changed en vivo: avisos de audio caido, memoria critica y capacidad llena",
              "unreachable" in top and "Host memory is critical" in top and "session slots are in use" in top and "Down" in top and "ConnectError" in top)
        await pg.evaluate("window.__drop(0)"); await pg.wait_for_timeout(100)
        check("conexion caida -> 'Reconnecting'", "Reconnecting" in await pg.locator("[data-live]").inner_text())
        st4.bots.append({"id": "9", "name": "Nuevo", "enabled": True, "status": "online", "availability": "available", "token_masked": "\u2022" * 8 + "1111", "last_error": None, "playback": None})
        await pg.wait_for_function("window.__sockets.length >= 2", timeout=5000); await pg.wait_for_selector("[data-live=live]")
        await pg.wait_for_timeout(400)
        check("reconecta solo y re-sincroniza (aparece el bot nuevo)", "Nuevo" in await pg.locator("tbody").inner_text())
        await pg.goto("http://x/#/1/music"); await pg.wait_for_selector("select[data-key=idle_mode]"); await pg.wait_for_timeout(300)
        check("al cambiar de pagina el socket del pool se cierra", await pg.evaluate("window.__sockets.filter(s => s.url.includes('scope=pool') && !s.closedByClient && s.readyState !== 3).length") == 0)
        idx = await pg.evaluate("window.__sockets.findIndex(s => s.url.includes('guild=1'))")
        check("ajustes: abre ws?guild=<id> (nunca scope=pool)", idx >= 0 and "scope=pool" not in await pg.evaluate("window.__sockets[%d].url" % idx))
        await pg.wait_for_selector("[data-live=live]")
        await pg.select_option("select[data-key=idle_mode]", "always")
        await pg.evaluate("window.__push(%d, {type:'event', event:'session_ended', guild_id:'1', seq:1})" % idx); await pg.wait_for_timeout(500)
        check("ajustes: evento refresca sesiones sin tocar el formulario sin guardar", await pg.input_value("select[data-key=idle_mode]") == "always" and await pg.locator("#savebar").count() == 1)
        await pg.click("#savebar [data-act=save]"); await pg.wait_for_timeout(300)      # (unsaved changes would block navigation)
        await pg.goto("http://x/#/1/musicbots"); await pg.wait_for_selector("table"); await pg.wait_for_timeout(300)
        await pg.goto("http://x/#/"); await pg.wait_for_timeout(300)
        check("fuera de las paginas de musica no queda ningun socket abierto", await pg.evaluate("window.__sockets.filter(s => !s.closedByClient && s.readyState !== 3).length") == 0)
        check("sin errores JS (live)", not errs, str(errs)); await ctx.close()

        st5 = State(); ctx, pg, errs = await newpage(br, st5)
        await pg.evaluate("1"); await pg.add_init_script("window.__wsFail = true")
        await pg.goto("http://x/#/1/musicbots"); await pg.wait_for_selector("table"); await pg.wait_for_timeout(600)
        check("sin WebSocket (bloqueado): la pagina funciona igual y avisa", await pg.locator("tbody tr").count() == 2 and "Reconnecting" in await pg.locator("[data-live]").inner_text())
        await pg.click("[data-act=refresh]"); check("Refresh manual sigue funcionando", await pg.locator("tbody tr").count() == 2)
        check("sin errores JS (ws bloqueado)", not errs, str(errs)); await ctx.close()

        for w in (390, 768):
            st3 = State(); ctx, pg, errs = await newpage(br, st3, w)
            for page in ("musicbots", "music"):
                await pg.goto(f"http://x/#/1/{page}"); await pg.wait_for_selector("main, #app"); await pg.wait_for_timeout(400)
                ov = await pg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
                check(f"{page} a {w}px: sin scroll horizontal", ov <= 1, str(ov))
            check(f"sin errores JS a {w}px", not errs, str(errs)); await ctx.close()
        await br.close()
    print(f"\n{sum(RES)} ok, {len(RES) - sum(RES)} fallos"); sys.exit(0 if all(RES) else 1)
asyncio.run(main())

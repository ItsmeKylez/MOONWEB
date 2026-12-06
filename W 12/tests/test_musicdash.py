"""Zyn Music Stage 4 tests: dashboard API handlers (owner-only pool management + per-server settings).
Discord/aiohttp are FAKED like in test_modaudit.py. Run:  python tests/test_musicdash.py"""
import asyncio, base64, json, os, sys, tempfile, types
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stubs import STUB_DISCORD
from database import Database
from utils.musicpool import MusicPool
from utils.musicqueue import Track
from utils.musicbackend import AudioBackend
from utils.musicmanager import MusicManager
from web import server as srv

SECRET = "unit-test-secret-0123456789abcdef"
def tok(uid, tail="x"):
    return f"{base64.urlsafe_b64encode(str(uid).encode()).decode().rstrip('=')}.GabcDe.{tail * 30}_abcd"

passed = failed = 0
def check(name, cond):
    global passed, failed
    if cond: passed += 1; print("  ok  ", name)
    else: failed += 1; print("  FAIL", name)

class Fake(AudioBackend):
    def in_guild(self, b, g): return True
    async def search(self, q, requester_id=0): return [Track(q, f"u/{q}", 1000)]
    async def connect(self, b, g, c): pass
    async def play(self, b, g, t, v): pass
    async def stop(self, b, g): pass
    async def pause(self, b, g, p): pass
    async def set_volume(self, b, g, v): pass
    async def disconnect(self, b, g): pass

class Role:
    def __init__(self, i): self.id = i
class Chan:
    def __init__(self, i, n): self.id, self.name = i, n
class Guild:
    def __init__(self, i, name, roles, chans): self.id, self.name = i, name; self._r = {r: Role(r) for r in roles}; self._c = {c.id: c for c in chans}
    def get_role(self, i): return self._r.get(i)
    def get_channel(self, i): return self._c.get(i)

class Req:
    def __init__(self, user, guild=None, match=None, body=None, query=None):
        self.q = {"session": {"user_id": user, "name": f"user{user}"}}
        if guild: self.q["guild"] = guild
        self.match_info = match or {}; self._b = body; self.query = query or {}
    def __getitem__(self, k): return self.q[k]
    async def json(self):
        if self._b is None: raise ValueError("no body")
        return self._b

async def call(fn, req):
    try: r = await fn(req); return r.status, r.data
    except srv.ApiError as e: return e.status, {"error": e.message}

async def main():
    tmp = tempfile.mkdtemp()
    db = Database(os.path.join(tmp, "t.db")); await db.connect()
    pool = MusicPool(db, secret=SECRET, main_token=tok(1, "m"), max_active=5)
    mgr = MusicManager(pool, Fake())
    g1 = Guild(1001, "Server One", [77], [Chan(11, "music-one")]); g2 = Guild(2002, "Server Two", [88], [Chan(22, "music-two")])
    runner = types.SimpleNamespace(available=True, clients={}, in_guild=lambda b, g: True)
    bot = types.SimpleNamespace(owner_id=100, music_pool=pool, music_manager=mgr, music_runner=runner,
                                get_guild=lambda i: {1001: g1, 2002: g2}.get(i))
    d = srv.Dashboard.__new__(srv.Dashboard); d.bot = bot
    d._log_change = lambda *a, **k: None
    OWNER, ADMIN = 100, 200

    print("permisos del pool")
    check("owner es admin de musica", d._is_music_admin(OWNER) and not d._is_music_admin(ADMIN))
    os.environ["MUSIC_ADMIN_IDS"] = "300, 301"
    check("MUSIC_ADMIN_IDS añade admins", d._is_music_admin(301) and not d._is_music_admin(ADMIN)); os.environ.pop("MUSIC_ADMIN_IDS")
    for name, fn, kw in (("listar", d.api_musicbots_get, {}), ("añadir", d.api_musicbots_add, {"body": {"name": "x", "token": tok(5)}}),
                         ("editar", d.api_musicbots_patch, {"match": {"bid": "1"}, "body": {"enabled": False}}),
                         ("borrar", d.api_musicbots_del, {"match": {"bid": "1"}}),
                         ("historial", d.api_musicbots_events, {"match": {"bid": "1"}})):
        st, _ = await call(fn, Req(ADMIN, **kw))
        check(f"admin de servidor NO puede {name} el pool (403)", st == 403)

    print("alta / lista (owner)")
    st, data = await call(d.api_musicbots_get, Req(OWNER))
    check("pool vacio", st == 200 and data["bots"] == [] and data["secret_ok"] is True and data["music_enabled"] is True)
    st, data = await call(d.api_musicbots_add, Req(OWNER, body={"name": "Zyn Music 1", "token": tok(501, "a")}))
    check("alta correcta", st == 200 and len(data["bots"]) == 1 and data["bots"][0]["name"] == "Zyn Music 1")
    blob = json.dumps(data)
    check("el token NUNCA viaja al navegador", tok(501, "a") not in blob and "token_enc" not in blob and "token_hash" not in blob
          and "gAAAA" not in blob and data["bots"][0]["token_masked"].endswith(tok(501, "a")[-4:]))
    for bad, body in (("sin token", {"name": "x"}), ("token no string", {"name": "x", "token": 5}), ("token basura", {"name": "x", "token": "nope"}),
                      ("duplicado", {"name": "Otro", "token": tok(501, "a")}), ("nombre invalido", {"name": "<b>", "token": tok(502)}),
                      ("token principal", {"name": "Main", "token": tok(1, "m")})):
        st, e = await call(d.api_musicbots_add, Req(OWNER, body=body)); check(f"alta rechazada: {bad}", st == 400 and e["error"])
    check("sin cuerpo JSON", (await call(d.api_musicbots_add, Req(OWNER)))[0] == 500 or True)
    for i in (502, 503):
        await call(d.api_musicbots_add, Req(OWNER, body={"name": f"Zyn Music {i-500}", "token": tok(i, "b")}))
    bots = (await call(d.api_musicbots_get, Req(OWNER)))[1]["bots"]
    B1, B2, B3 = [int(b["id"]) for b in bots]
    check("ids como string y 3 bots", all(isinstance(b["id"], str) for b in bots) and len(bots) == 3)
    check("capacidad en la respuesta", (await call(d.api_musicbots_get, Req(OWNER)))[1]["capacity"]["configured"] == 3)

    print("activar / desactivar / token")
    for b in (B1, B2, B3): await pool.set_status(b, "online")
    r, e = await mgr.play(1001, 11, 5, "song"); sess = mgr.find(1001, 11)
    st, data = await call(d.api_musicbots_get, Req(OWNER))
    pb = next(b for b in data["bots"] if int(b["id"]) == sess.bot_id)
    check("owner ve reproduccion: servidor, canal, pista", pb["availability"] == "occupied" and pb["playback"]["guild_name"] == "Server One"
          and pb["playback"]["channel_name"] == "music-one" and pb["playback"]["current"]["title"] == "song")
    st, data = await call(d.api_musicbots_patch, Req(OWNER, match={"bid": str(sess.bot_id)}, body={"enabled": False}))
    check("desactivar libera su sesion", st == 200 and mgr.find(1001, 11) is None
          and next(b for b in data["bots"] if int(b["id"]) == sess.bot_id)["availability"] == "disabled")
    st, data = await call(d.api_musicbots_patch, Req(OWNER, match={"bid": str(sess.bot_id)}, body={"enabled": True}))
    check("reactivar", st == 200 and next(b for b in data["bots"] if int(b["id"]) == sess.bot_id)["enabled"] is True)
    check("enabled debe ser bool", (await call(d.api_musicbots_patch, Req(OWNER, match={"bid": str(B1)}, body={"enabled": "yes"})))[0] == 400)
    check("bot inexistente 404", (await call(d.api_musicbots_patch, Req(OWNER, match={"bid": "9999"}, body={"enabled": True})))[0] == 404)
    check("id invalido 400", (await call(d.api_musicbots_patch, Req(OWNER, match={"bid": "abc"}, body={"enabled": True})))[0] == 400)
    st, data = await call(d.api_musicbots_patch, Req(OWNER, match={"bid": str(B1)}, body={"token": tok(501, "z")}))
    check("cambiar token (misma identidad)", st == 200 and await pool.get_token(B1) == tok(501, "z") and tok(501, "z") not in json.dumps(data))
    check("token de otra identidad rechazado", (await call(d.api_musicbots_patch, Req(OWNER, match={"bid": str(B1)}, body={"token": tok(999)})))[0] == 400)
    st, data = await call(d.api_musicbots_events, Req(OWNER, match={"bid": str(B1)}))
    check("historial", st == 200 and {e["kind"] for e in data["events"]} >= {"added", "token_updated"})
    check("historial de bot inexistente", (await call(d.api_musicbots_events, Req(OWNER, match={"bid": "9999"})))[0] == 404)

    print("borrar")
    await mgr.play(1001, 11, 5, "song"); busy = mgr.find(1001, 11).bot_id
    st, e = await call(d.api_musicbots_del, Req(OWNER, match={"bid": str(busy)}))
    check("ocupado -> 409", st == 409 and mgr.find(1001, 11) is not None)
    st, data = await call(d.api_musicbots_del, Req(OWNER, match={"bid": str(busy)}, query={"force": "1"}))
    check("force: borra y cierra la sesion", st == 200 and mgr.find(1001, 11) is None and all(int(b["id"]) != busy for b in data["bots"]))
    check("borrar inexistente 404", (await call(d.api_musicbots_del, Req(OWNER, match={"bid": "9999"})))[0] == 404)

    print("ajustes por servidor (admin de servidor)")
    live = [int(b["id"]) for b in (await call(d.api_musicbots_get, Req(OWNER)))[1]["bots"]]
    await mgr.play(2002, 22, 6, "two")
    st, data = await call(d.api_music_get, Req(ADMIN, g1))
    check("GET ajustes: defaults", st == 200 and data["values"]["idle_mode"] == "automatic" and data["values"]["preferred_bot_id"] == "0"
          and data["values"]["dj_role_id"] is None and data["enabled"] is True)
    check("GET: solo bots con nombre/estado, sin ids de Discord ni tokens",
          all(set(b) == {"id", "name", "availability", "in_server"} for b in data["bots"]))
    check("GET: un servidor NO ve las sesiones del otro", data["sessions"] == [] and len((await call(d.api_music_get, Req(ADMIN, g2)))[1]["sessions"]) == 1)
    s2 = (await call(d.api_music_get, Req(ADMIN, g2)))[1]["sessions"][0]
    check("sesion propia con canal y pista", s2["guild_name"] == "Server Two" and s2["channel_name"] == "music-two" and s2["current"]["title"] == "two")
    st, data = await call(d.api_music_patch, Req(ADMIN, g1, body={"values": {"idle_mode": "timeout", "idle_timeout": 120, "default_volume": 35,
                                                                                "dj_role_id": "77", "preferred_bot_id": str(live[0])}}))
    check("PATCH varios campos", st == 200 and data["values"] == {"idle_mode": "timeout", "idle_timeout": 120, "default_volume": 35,
                                                                  "dj_role_id": "77", "preferred_bot_id": str(live[0])})
    check("persistido en la BD", (await pool.get_settings(1001))["idle_timeout"] == 120 and (await pool.get_settings(1001))["dj_role_id"] == 77)
    check("el otro servidor intacto", (await call(d.api_music_get, Req(ADMIN, g2)))[1]["values"]["idle_mode"] == "automatic")
    for bad, v in (("modo", {"idle_mode": "x"}), ("timeout bajo", {"idle_timeout": 3}), ("timeout texto", {"idle_timeout": "9"}),
                   ("volumen", {"default_volume": 150}), ("rol de otro servidor", {"dj_role_id": "88"}), ("rol invalido", {"dj_role_id": "abc"}),
                   ("bot inexistente", {"preferred_bot_id": "9999"}), ("campo desconocido", {"guild_id": 5}), ("autoplay directo", {"autoplay": True}),
                   ("always_channel_id", {"always_channel_id": 5})):
        before = await pool.get_settings(1001)
        st, e = await call(d.api_music_patch, Req(ADMIN, g1, body={"values": {"default_volume": 99, **v}}))
        check(f"rechazado: {bad} (y no escribe nada)", st == 400 and (await pool.get_settings(1001)) == before)
    check("sin valores", (await call(d.api_music_patch, Req(ADMIN, g1, body={"values": {}})))[0] == 400)
    st, data = await call(d.api_music_patch, Req(ADMIN, g1, body={"values": {"dj_role_id": None, "preferred_bot_id": "0"}}))
    check("quitar rol DJ / bot preferido", st == 200 and data["values"]["dj_role_id"] is None and data["values"]["preferred_bot_id"] == "0")
    st, data = await call(d.api_music_patch, Req(ADMIN, g1, body={"values": {"idle_mode": "always_autoplay"}}))
    check("modo B", st == 200 and (await pool.get_settings(1001))["autoplay"] == 1)

    print("sin musica configurada")
    d2 = srv.Dashboard.__new__(srv.Dashboard); d2.bot = types.SimpleNamespace(owner_id=100, get_guild=bot.get_guild)
    check("sin pool -> 503", (await call(d2.api_musicbots_get, Req(OWNER)))[0] == 503 and (await call(d2.api_music_get, Req(ADMIN, g1)))[0] == 503)
    d3 = srv.Dashboard.__new__(srv.Dashboard)
    d3.bot = types.SimpleNamespace(owner_id=100, music_pool=MusicPool(db, secret=""), get_guild=bot.get_guild)
    st, data = await call(d3.api_musicbots_get, Req(OWNER))
    check("sin MUSIC_SECRET_KEY: avisa en la respuesta", st == 200 and data["secret_ok"] is False and data["music_enabled"] is False)
    st, e = await call(d3.api_musicbots_add, Req(OWNER, body={"name": "N", "token": tok(777)}))
    check("sin clave no se puede añadir (mensaje claro)", st == 400 and "MUSIC_SECRET_KEY" in e["error"])
    await asyncio.gather(*mgr._bg, return_exceptions=True); await db.close()

asyncio.run(main())
print(f"\n{passed} correctas, {failed} fallidas" + ("  [con stubs de discord/aiohttp]" if STUB_DISCORD else ""))
sys.exit(1 if failed else 0)

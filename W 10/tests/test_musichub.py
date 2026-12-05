"""Zyn Music Stage 5 tests: live hub (fan-out, scoping, slow clients) + WebSocket endpoint logic (fake aiohttp).
Run:  python tests/test_musichub.py"""
import asyncio, base64, json, os, sys, tempfile, types
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stubs import STUB_DISCORD
from database import Database
from utils.musicpool import MusicPool
from utils.musicqueue import Track
from utils.musicbackend import AudioBackend
from utils.musicmanager import MusicManager
from utils.musichub import MusicHub, QUEUE_LIMIT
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
    async def search(self, q, requester_id=0): return [Track(q, f"u/{q}", 1000), Track(q + "2", f"u/{q}2", 1000)]
    async def connect(self, b, g, c): pass
    async def play(self, b, g, t, v): pass
    async def stop(self, b, g): pass
    async def pause(self, b, g, p): pass
    async def set_volume(self, b, g, v): pass
    async def disconnect(self, b, g): pass

class WS:
    def __init__(self, block=False, die=False):
        self.msgs, self.block, self.die, self.closed, self.code = [], block, die, False, None
    async def send_json(self, m):
        if self.die: raise ConnectionError("gone")
        if self.block: await asyncio.sleep(3600)
        self.msgs.append(m)
    async def close(self, code=1000): self.closed, self.code = True, code
    def events(self): return [m["event"] for m in self.msgs if m.get("type") == "event"]

async def settle(): await asyncio.sleep(0.05)

async def main():
    tmp = tempfile.mkdtemp()
    db = Database(os.path.join(tmp, "t.db")); await db.connect()
    pool = MusicPool(db, secret=SECRET, main_token=tok(1, "m"), max_active=9)
    mgr = MusicManager(pool, Fake()); hub = MusicHub(pool)
    G1, G2, C1, C2 = 1001, 2002, 11, 22
    P, A1, A2 = WS(), WS(), WS()
    cp = hub.add(P, "pool", None, 100); c1 = hub.add(A1, "guild", G1, 200); c2 = hub.add(A2, "guild", G2, 300)
    bots = [(await pool.add_bot(f"Bot {i}", tok(600 + i, "a")))[0] for i in (1, 2)]
    await settle()
    check("alta de bot llega al pool; los servidores solo 'bots_changed'",
          "bot_added" in P.events() and set(A1.events()) <= {"bots_changed"} and "bots_changed" in A1.events())

    print("eventos de bot")
    for m in (P, A1, A2): m.msgs.clear()
    await pool.set_status(bots[0]["id"], "online"); await pool.set_status(bots[1]["id"], "online"); await settle()
    ev = [m for m in P.msgs if m["event"] == "bot_status"]
    check("bot se conecta -> bot_status online (pool)", len(ev) == 2 and ev[0]["status"] == "online" and ev[0]["bot_id"] == str(bots[0]["id"]))
    check("servidores no ven ids ni estados de bots", all(set(m) == {"type", "event", "seq", "ts"} for m in A1.msgs + A2.msgs))
    for m in (P, A1, A2): m.msgs.clear()
    await pool.set_status(bots[0]["id"], "error", "gateway closed"); await settle()
    check("desconexion con error -> bot_status (pool) sin filtrar el texto del error a servidores",
          P.msgs[-1]["status"] == "error" and "gateway" not in json.dumps(A1.msgs + A2.msgs))
    await pool.set_status(bots[0]["id"], "online")

    print("sesion en G1")
    for m in (P, A1, A2): m.msgs.clear()
    r, e = await mgr.play(G1, C1, 5, "Secret Song"); s = mgr.find(G1, C1); await settle()
    check("entra a voz + empieza + cola -> eventos en pool y G1", {"session_started", "track_started", "queue_updated"} <= set(P.events()) & set(A1.events()))
    check("el pool ve guild, bot y titulo", any(m["event"] == "track_started" and m["guild_id"] == str(G1) and m["track"] == "Secret Song" and m["bot_id"] == str(s.bot_id) for m in P.msgs))
    check("G2 solo recibe 'bots_changed' (disponibilidad)", set(A2.events()) == {"bots_changed"})
    blob2 = json.dumps(A2.msgs)
    check("G2 jamas ve guild id, canal, titulo ni bot de G1 (solo type/event/seq/ts)",
          all(set(m) == {"type", "event", "seq", "ts"} for m in A2.msgs) and str(G1) not in blob2 and "Secret" not in blob2)
    for m in (P, A1, A2): m.msgs.clear()
    await mgr.skip(s.id, G1); await settle()
    check("cambio de pista -> track_started", "track_started" in P.events() and "track_started" in A1.events())
    for m in (P, A1, A2): m.msgs.clear()
    await mgr.pause(s.id, G1, True); await settle()
    check("pausa -> playback_paused", "playback_paused" in P.events())
    await mgr.pause(s.id, G1, False)
    for m in (P, A1, A2): m.msgs.clear()
    await mgr.set_volume(s.id, G1, 20); await settle()
    check("cambio de volumen -> queue_updated", "queue_updated" in P.events())
    await pool.update_settings(G1, idle_mode="always"); await mgr.stop(s.id, G1); await settle()
    check("stop en 24/7 -> playback_stopped", "playback_stopped" in P.events())
    for m in (P, A1, A2): m.msgs.clear()
    await mgr.end_session(s.id, G1, "test"); await settle()
    check("sale de voz -> session_ended (pool y G1), G2 solo bots_changed", "session_ended" in P.events() and "session_ended" in A1.events() and set(A2.events()) == {"bots_changed"})

    print("ajustes (modo idle)")
    for m in (P, A1, A2): m.msgs.clear()
    await pool.update_settings(G1, idle_mode="timeout", idle_timeout=60); await settle()
    check("cambio de modo -> settings_changed a pool y G1", "settings_changed" in P.events() and "settings_changed" in A1.events())
    check("G2 NO recibe nada de los ajustes de G1", A2.msgs == [])
    check("settings_changed no lleva los ajustes (solo aviso)", all("settings" not in m and "idle_mode" not in m for m in P.msgs))

    print("orden / secretos")
    seqs = [m["seq"] for m in P.msgs]
    check("seq creciente", seqs == sorted(seqs) and len(set(seqs)) == len(seqs))
    allmsg = json.dumps(P.msgs + A1.msgs + A2.msgs)
    check("ningun token ni cifrado en ningun mensaje", "TOKEN" not in allmsg and "gAAAA" not in allmsg and tok(601, "a") not in allmsg)

    print("clientes lentos / muertos / limites")
    slow = WS(block=True); cs = hub.add(slow, "pool", None, 101); ok = WS(); hub.add(ok, "pool", None, 102)
    for i in range(QUEUE_LIMIT + 30):
        hub._on_event("queue_updated", {"guild_id": str(G1), "bot_id": 1, "queue": {}}); await asyncio.sleep(0)   # real events arrive spread over time
    await settle()
    check("cliente lento se desconecta (1013) sin frenar a los demas", slow.closed and slow.code == 1013 and cs not in hub.clients and len(ok.msgs) >= QUEUE_LIMIT)
    dead = WS(die=True); cd = hub.add(dead, "pool", None, 103)
    hub._on_event("queue_updated", {"guild_id": str(G1), "bot_id": 1, "queue": {}}); await settle()
    check("socket muerto se olvida solo", cd not in hub.clients)
    hub.remove(cp); P.msgs.clear(); hub._on_event("queue_updated", {"guild_id": str(G1), "bot_id": 1, "queue": {}}); await settle()
    check("tras remove ya no recibe", P.msgs == [])
    check("evento desconocido ignorado", hub.shape("nope", {})[0] == {})
    h2 = MusicHub(pool); n = 0
    for i in range(MusicHub.MAX_PER_USER): h2.add(WS(), "pool", None, 7)
    check("limite por usuario", h2.can_accept(7) is not None and h2.can_accept(8) is None)
    await h2.close_all(); check("close_all cierra todo", not h2.clients)

    print("endpoint WebSocket (aiohttp simulado)")
    created = []
    class FWS(WS):
        def __init__(self, **kw): super().__init__(); created.append(self); self.prepared = False
        async def prepare(self, request): self.prepared = True
        def __aiter__(self): return self
        async def __anext__(self):
            await asyncio.sleep(0.01); raise StopAsyncIteration
    srv.web.WebSocketResponse = FWS
    class Req:
        def __init__(self, user, query, origin=None, host="dash.example.com"):
            self.q = {"session": {"user_id": user, "name": "u"}}; self.query = query; self.host = host
            self.headers = {"Origin": origin} if origin else {}
        def __getitem__(self, k): return self.q[k]
    d = srv.Dashboard.__new__(srv.Dashboard)
    d.bot = types.SimpleNamespace(owner_id=100, music_pool=pool, music_hub=MusicHub(pool)); d.base_url = "https://dash.example.com"
    async def authorize(sess, gid):
        if sess["user_id"] == 666: raise srv.ApiError(403, "no")
        return types.SimpleNamespace(id=int(gid))
    d._authorize = authorize
    async def call(req):
        try: return 200, await d.api_music_ws(req)
        except srv.ApiError as e: return e.status, e.message
    check("origen ajeno -> 403", (await call(Req(100, {"scope": "pool"}, origin="https://evil.example")))[0] == 403 and not created)
    check("origen propio (base_url) permitido", (await call(Req(100, {"scope": "pool"}, origin="https://dash.example.com")))[0] == 200)
    check("sin Origin (cliente no navegador) permitido", (await call(Req(100, {"scope": "pool"})))[0] == 200)
    check("hello enviado y limpieza al cerrar", created[0].msgs[0] == {"type": "hello", "scope": "pool"} and not d.bot.music_hub.clients)
    check("scope=pool para no-owner -> 403", (await call(Req(200, {"scope": "pool"})))[0] == 403)
    check("guild sin permiso -> 403 (mismo control que el resto)", (await call(Req(666, {"guild": "1001"})))[0] == 403)
    n0 = len(created); st, _ = await call(Req(200, {"guild": "1001"}))
    check("guild con permiso -> 200 y scope guild", st == 200 and created[n0].msgs[0]["scope"] == "guild")
    check("sin parametros -> 400", (await call(Req(100, {})))[0] == 400)
    hub3 = d.bot.music_hub
    for i in range(MusicHub.MAX_PER_USER): hub3.add(WS(), "pool", None, 100)
    check("demasiadas conexiones -> 429", (await call(Req(100, {"scope": "pool"})))[0] == 429)
    d4 = srv.Dashboard.__new__(srv.Dashboard); d4.bot = types.SimpleNamespace(owner_id=100); d4.base_url = "https://x"
    try: await d4.api_music_ws(Req(100, {"scope": "pool"})); st = 200
    except srv.ApiError as e: st = e.status
    check("sin musica configurada -> 503", st == 503)
    await hub3.close_all(); await hub.close_all(); await asyncio.gather(*mgr._bg, return_exceptions=True); await db.close()

asyncio.run(main())
print(f"\n{passed} correctas, {failed} fallidas" + ("  [con stubs de discord/aiohttp]" if STUB_DISCORD else ""))
sys.exit(1 if failed else 0)

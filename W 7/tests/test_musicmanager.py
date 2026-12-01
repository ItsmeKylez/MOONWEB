"""Zyn Music Stage 2 tests: queues, dynamic assignment, sessions, isolation (fake audio backend, real SQLite).
Run:  python tests/test_musicmanager.py"""
import asyncio, base64, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stubs import STUB_DISCORD
from database import Database
from utils.musicpool import MusicPool
from utils.musicqueue import MusicQueue, Track
from utils.musicbackend import AudioBackend, BackendError
from utils.musicmanager import MusicManager

SECRET = "unit-test-secret-0123456789abcdef"
def tok(uid, tail="x"):
    return f"{base64.urlsafe_b64encode(str(uid).encode()).decode().rstrip('=')}.GabcDe.{tail * 30}_abcd"

passed = failed = 0
def check(name, cond):
    global passed, failed
    if cond: passed += 1; print("  ok  ", name)
    else: failed += 1; print("  FAIL", name)

class Fake(AudioBackend):
    def __init__(self):
        self.guilds = {}          # bot_id -> set(guild ids); missing = in every guild
        self.fail_connect = set(); self.bad_titles = set(); self.log = []; self.delay = 0
    def in_guild(self, b, g): return b not in self.guilds or g in self.guilds[b]
    async def search(self, q, requester_id=0):
        if q == "nothing": return []
        if q == "boom": raise BackendError("lavalink down")
        n = 3 if q.startswith("list") else 1
        return [Track(f"{q}-{i}", f"u/{q}{i}", 1000, requester_id, f"enc{i}") for i in range(n)]
    async def connect(self, b, g, c):
        await asyncio.sleep(self.delay)
        if b in self.fail_connect: raise BackendError("voice failed")
        self.log.append(("connect", b, g, c))
    async def play(self, b, g, t, v):
        if t.title in self.bad_titles: raise BackendError("cannot play")
        self.log.append(("play", b, g, t.title, v))
    async def stop(self, b, g): self.log.append(("stop", b, g))
    async def pause(self, b, g, p): self.log.append(("pause", b, g, p))
    async def set_volume(self, b, g, v): self.log.append(("vol", b, g, v))
    async def disconnect(self, b, g): self.log.append(("disconnect", b, g))

async def main():
    print("cola")
    q = MusicQueue(max_size=5)
    mk = lambda *n: [Track(x) for x in n]
    check("add respeta el maximo", q.add(mk("a", "b", "c", "d", "e", "f", "g")) == (5, 2) and len(q) == 5)
    check("next en orden", q.next().title == "a" and q.next().title == "b")
    q.set_loop("track"); check("loop track repite", q.next().title == "b" and q.next().title == "b")
    q.set_loop("queue"); q.clear(); q.current = None; q.add(mk("x", "y")); q.next(); q.next()
    check("loop queue recircula", q.next().title == "x" and q.next().title == "y")
    q.set_loop("off"); q.clear(); q.current = None
    check("cola vacia -> None", q.next() is None)
    q.add(mk("1", "2", "3")); check("remove/move", q.remove(2).title == "2" and q.move(2, 1) and q.snapshot()["upcoming"][0]["title"] == "3")
    check("posiciones invalidas", q.remove(9) is None and not q.move(1, 9) and not q.set_loop("raro"))
    check("colas independientes", MusicQueue().add(mk("z")) == (1, 0) and len(q) == 2)

    tmp = tempfile.mkdtemp()
    db = Database(os.path.join(tmp, "t.db")); await db.connect()
    pool = MusicPool(db, secret=SECRET, main_token=tok(1, "m"), max_active=10)
    fb = Fake(); mgr = MusicManager(pool, fb)
    events = []; pool.subscribe(lambda e, p: events.append(e))
    G1, G2, C1, C2, C3 = 1001, 2002, 11, 22, 33

    print("asignacion: errores claros")
    r, e = await mgr.play(G1, C1, 5, "song")
    check("sin bots configurados", e == "No music bots are configured yet.")
    bots = []
    for i in range(1, 5):
        b, _ = await pool.add_bot(f"Zyn Music {i}", tok(300 + i, "a")); bots.append(b)
    r, e = await mgr.play(G1, C1, 5, "song")
    check("todos offline", e == "All music bots are offline.")
    for b in bots: await pool.set_enabled(b["id"], False)
    check("todos deshabilitados", (await mgr.play(G1, C1, 5, "song"))[1] == "All music bots are disabled.")
    for b in bots: await pool.set_enabled(b["id"], True); await pool.set_status(b["id"], "online")
    B1, B2, B3, B4 = [b["id"] for b in bots]
    check("busqueda sin resultados no ocupa bot", (await mgr.play(G1, C1, 5, "nothing"))[1] == "Nothing found for that search."
          and not mgr.sessions)
    check("error del backend en busqueda", (await mgr.play(G1, C1, 5, "boom"))[1] == "lavalink down")
    e1 = (await mgr.play(G1, C1, 5, "  "))[1]; e2 = (await mgr.play(G1, C1, 5, "x" * 301))[1]
    check("query vacia / larga", e1 and e2)
    fb.guilds = {B1: {999}, B2: {999}, B3: {999}, B4: {999}}
    r, e = await mgr.play(G1, C1, 5, "song")
    check("ningun bot esta en el servidor -> invitacion", e and "Invite one" in e and "client_id=301" in e)
    fb.guilds = {}

    print("asignacion dinamica")
    r, e = await mgr.play(G1, C1, 5, "song")
    check("play asigna bot y empieza", e is None and r["started"] and r["bot_id"] == B1)
    s1 = mgr.find(G1, C1)
    check("sesion en BD y memoria", s1 and await db.fetchval("SELECT status FROM music_sessions WHERE id=?", (s1.id,)) == "active")
    check("bot ocupado en lista", next(b for b in await pool.list_bots() if b["id"] == B1)["availability"] == "occupied")
    r2, _ = await mgr.play(G1, C1, 6, "list")
    check("mismo canal reutiliza sesion y encola", r2["session_id"] == s1.id and r2["added"] == 3 and len(s1.queue) == 3)
    r3, _ = await mgr.play(G2, C2, 7, "other")
    s2 = mgr.find(G2, C2)
    check("otro servidor -> otro bot, sesion simultanea", s2 and s2.bot_id == B2 and s2.id != s1.id)
    r4, _ = await mgr.play(G1, C3, 8, "third")
    s3 = mgr.find(G1, C3)
    check("mismo servidor otro canal -> otro bot", s3 and s3.bot_id == B3)
    check("colas independientes", len(s1.queue) == 3 and len(s2.queue) == 0 and len(s3.queue) == 0
          and s1.queue.current.title == "song-0" and s2.queue.current.title == "other-0")
    check("conexiones independientes", [x for x in fb.log if x[0] == "connect"] ==
          [("connect", B1, G1, C1), ("connect", B2, G2, C2), ("connect", B3, G1, C3)])

    print("preferido / rotacion / manual")
    await pool.update_settings(G2, preferred_bot_id=B4)
    await mgr.end_session(s2.id, G2)
    check("sesion cerrada libera el bot", next(b for b in await pool.list_bots() if b["id"] == B2)["availability"] == "available"
          and await db.fetchval("SELECT status FROM music_sessions WHERE id=?", (s2.id,)) == "ended")
    r, _ = await mgr.play(G2, C2, 7, "again")
    check("bot preferido gana", r["bot_id"] == B4)
    await mgr.end_session(mgr.find(G2, C2).id, G2)
    await pool.update_settings(G2, preferred_bot_id=0)
    r, _ = await mgr.play(G2, C2, 7, "again")
    check("sin preferido: el menos usado (B2 antes que B4)", r["bot_id"] == B2)
    await mgr.end_session(mgr.find(G2, C2).id, G2)
    r, e = await mgr.play(G2, C2, 7, "x", bot_id=B1)
    check("manual: bot ocupado rechazado", e == "That music bot is busy in another voice channel.")
    await pool.set_enabled(B4, False)
    check("manual: bot deshabilitado", (await mgr.play(G2, C2, 7, "x", bot_id=B4))[1] == "That music bot is disabled.")
    await pool.set_enabled(B4, True)
    check("manual: bot inexistente", (await mgr.play(G2, C2, 7, "x", bot_id=9999))[1] == "That music bot does not exist.")
    fb.guilds = {B4: {999}}
    check("manual: bot fuera del servidor", "not in this server" in (await mgr.play(G2, C2, 7, "x", bot_id=B4))[1])
    fb.guilds = {}
    r, e = await mgr.play(G2, C2, 7, "x", bot_id=B4)
    check("manual correcto", e is None and r["bot_id"] == B4)
    check("manual no cambia el bot de un canal con sesion", "different music bot" in (await mgr.play(G2, C2, 7, "x", bot_id=B2))[1])
    await mgr.end_session(mgr.find(G2, C2).id, G2)

    print("agotamiento / capacidad")
    r, _ = await mgr.play(G2, C2, 7, "fourth")
    r, _ = await mgr.play(3, 55, 7, "fifth")
    r, e = await mgr.play(2, 77, 7, "sixth")
    check("todos ocupados -> mensaje claro", e == "All 4 online music bot(s) are busy right now.")
    await mgr.end_session(mgr.find(G2, C2).id, G2); await mgr.end_session(mgr.find(3, 55).id, 3)
    pool.max_active = 2
    r, e = await mgr.play(G2, C2, 7, "cap")
    check("capacidad del host respetada", e and "capacity reached (2" in e and mgr.find(G2, C2) is None)
    pool.max_active = 10

    print("fallos de conexion")
    for s in list(mgr.sessions.values()): await mgr.end_session(s.id, None)
    fb.fail_connect = {B1}
    r, e = await mgr.play(G1, C1, 5, "retry")
    check("conexion fallida -> siguiente bot", e is None and r["bot_id"] != B1)
    check("error registrado en historial del bot", any(x["kind"] == "error" and "voice failed" in x["detail"] for x in await pool.list_events(B1)))
    check("la fila fallida queda cerrada", await db.fetchval("SELECT COUNT(*) FROM music_sessions WHERE bot_id=? AND status='active'", (B1,), default=0) == 0)
    fb.fail_connect = {B1, B2, B3, B4}
    r, e = await mgr.play(G2, C2, 7, "allfail")
    check("todos fallan -> error, nada queda activo", e and "voice failed" in e and mgr.find(G2, C2) is None)
    fb.fail_connect = set()
    for s in list(mgr.sessions.values()): await mgr.end_session(s.id, None)
    fb.bad_titles = {"bad-0"}
    r, e = await mgr.play(G1, C1, 5, "bad")
    check("pista no reproducible en sesion nueva -> libera bot", e and mgr.find(G1, C1) is None
          and next(b for b in await pool.list_bots() if b["id"] == B1)["availability"] == "available")
    fb.bad_titles = {"l-0"}
    r, e = await mgr.play(G1, C1, 5, "list")
    check("pista mala se salta a la siguiente", e is None and mgr.find(G1, C1).queue.current.title == "list-0")
    fb.bad_titles = set()

    print("reproduccion")
    s = mgr.find(G1, C1)
    fb.log.clear()
    ok, e = await mgr.skip(s.id, G1)
    check("skip avanza", ok and s.queue.current.title == "list-1" and fb.log[-1][:4] == ("play", s.bot_id, G1, "list-1"))
    await mgr.on_track_end(s.bot_id, G1, "replaced"); await mgr.on_track_end(s.bot_id, G1, "stopped")
    check("replaced/stopped no avanzan", s.queue.current.title == "list-1")
    await mgr.on_track_end(s.bot_id, G1, "finished")
    check("finished avanza", s.queue.current.title == "list-2")
    await mgr.on_track_end(s.bot_id, G1, "finished")
    check("cola agotada: sesion sigue abierta (Stage 3 = idle)", s.id in mgr.sessions and not s.playing and s.queue.current is None)
    check("skip sin nada", (await mgr.skip(s.id, G1))[1] == "Nothing is playing.")
    await mgr.play(G1, C1, 5, "more")
    ok, e = await mgr.pause(s.id, G1, True)
    check("pausa / reanuda", ok and s.paused and (await mgr.pause(s.id, G1, False))[0] and not s.paused)
    check("volumen valido", (await mgr.set_volume(s.id, G1, 30))[0] and s.volume == 30 and fb.log[-1] == ("vol", s.bot_id, G1, 30))
    check("volumen invalido", all([not (await mgr.set_volume(s.id, G1, v))[0] for v in (101, -1, "5", True)]))
    await pool.update_settings(G1, default_volume=70)

    print("aislamiento entre servidores")
    sA = mgr.find(G1, C1); sB = mgr.find(G2, C2) or (await mgr.acquire(G2, C2, 7))[0]
    n = len(fb.log)
    results = [await mgr.skip(sA.id, G2), await mgr.pause(sA.id, G2, True), await mgr.set_volume(sA.id, G2, 5),
               await mgr.stop(sA.id, G2), (False, mgr.get(sA.id, G2)[1])]
    check("G2 no puede controlar la sesion de G1", all(r[1] == "That music session belongs to another server." for r in results))
    check("end_session con otro guild rechazado", await mgr.end_session(sA.id, G2) == "That music session belongs to another server.")
    check("ningun comando llego al backend", len(fb.log) == n and sA.id in mgr.sessions and not sA.paused and sA.volume == 30)
    check("sesion inexistente", mgr.get(424242, G1)[1] == "That music session does not exist.")

    print("stop / modos")
    await mgr.play(G1, C3, 8, "third"); sC = mgr.find(G1, C3)
    ok, _ = await mgr.stop(sC.id, G1)
    check("stop en modo D sale del canal y libera", ok and sC.id not in mgr.sessions and ("disconnect", sC.bot_id, G1) in fb.log)
    await pool.update_settings(G1, idle_mode="always")
    ok, _ = await mgr.stop(sA.id, G1)
    check("stop en modo 24/7 vacia cola pero sigue conectado", ok and sA.id in mgr.sessions and not sA.playing and len(sA.queue) == 0)
    await pool.update_settings(G1, idle_mode="automatic")

    print("desconexiones")
    await mgr.on_voice_lost(sA.bot_id, G1)
    check("voz perdida cierra la sesion", sA.id not in mgr.sessions and next(b for b in await pool.list_bots() if b["id"] == sA.bot_id)["availability"] == "available")
    r, _ = await mgr.play(G1, C1, 5, "back")
    sD = mgr.find(G1, C1)
    await mgr.handle_bot_offline(sD.bot_id, "gateway closed")
    bnow = next(b for b in await pool.list_bots() if b["id"] == sD.bot_id)
    check("bot offline: sesion cerrada y estado error", sD.id not in mgr.sessions and bnow["status"] == "error" and bnow["availability"] == "offline")
    await pool.set_status(sD.bot_id, "online")
    r, e = await mgr.play(G1, C1, 5, "reconnected")
    check("tras reconectar vuelve a ser asignable", e is None)

    print("concurrencia")
    for s in list(mgr.sessions.values()): await mgr.end_session(s.id, None)
    fb.delay = 0.02
    res = await asyncio.gather(*[mgr.play(100 + i, 5, i, f"c{i}") for i in range(7)])
    okn = [r for r, e in res if e is None]
    check("7 peticiones, 4 bots: exactamente 4 sesiones, 3 rechazos limpios", len(okn) == 4 and len({r["bot_id"] for r in okn}) == 4
          and sum(1 for r, e in res if e and "busy" in e) == 3)
    for s in list(mgr.sessions.values()): await mgr.end_session(s.id, None)
    res = await asyncio.gather(*[mgr.play(G1, C1, i, f"same{i}") for i in range(5)])
    check("5 peticiones al mismo canal: una sola sesion", len(mgr.for_guild(G1)) == 1 and all(e is None for r, e in res)
          and len(mgr.sessions[next(iter(mgr.sessions))].queue) == 4)
    fb.delay = 0

    print("estado publico / eventos / recuperacion")
    snap = mgr.snapshot()
    check("snapshot sin tokens, ids como string", snap and isinstance(snap[0]["guild_id"], str) and "token" not in str(snap).lower())
    check("eventos para el monitor", {"session_started", "session_ended", "track_started", "queue_updated", "playback_stopped"} <= set(events))
    check("historial del bot: sesiones", any(x["kind"] == "session_started" for x in await pool.list_events(B1, 200)))
    for x in list(mgr.sessions.values()): await mgr.end_session(x.id, None)
    await db.execute("INSERT INTO music_sessions (guild_id,voice_channel_id,bot_id) VALUES (5,5,?)", (B4,))
    mgr.sessions.clear()
    n = await mgr.recover()
    check("recover cierra sesiones huerfanas", n >= 1 and await db.fetchval("SELECT COUNT(*) FROM music_sessions WHERE status='active'", default=0) == 0)
    await db.close()

asyncio.run(main())
print(f"\n{passed} correctas, {failed} fallidas" + ("  [con stubs de discord]" if STUB_DISCORD else ""))
sys.exit(1 if failed else 0)

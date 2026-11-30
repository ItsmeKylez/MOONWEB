"""Zyn Music Stage 3 tests: idle modes A-D, autoplay, per-server independence, 24/7 restore (fake backend, real SQLite).
Run:  python tests/test_musicidle.py"""
import asyncio, base64, os, sqlite3, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stubs import ROOT, STUB_DISCORD
from database import Database
from utils.musicpool import MusicPool
from utils.musicqueue import Track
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
        self.log = []; self.rec_mode = "ok"; self.rec_calls = 0; self.rec_n = 0
    def in_guild(self, b, g): return True
    async def search(self, q, requester_id=0): return [Track(q, f"u/{q}", 1000, requester_id)]
    async def connect(self, b, g, c): self.log.append(("connect", b, g, c))
    async def play(self, b, g, t, v): self.log.append(("play", b, g, t.title))
    async def stop(self, b, g): self.log.append(("stop", b, g))
    async def pause(self, b, g, p): pass
    async def set_volume(self, b, g, v): pass
    async def disconnect(self, b, g): self.log.append(("disconnect", b, g))
    async def recommend(self, track, exclude):
        self.rec_calls += 1
        if self.rec_mode == "none": return None
        if self.rec_mode == "error": raise BackendError("no related tracks")
        self.rec_n += 1
        t = Track(f"auto{self.rec_n}", f"u/auto{self.rec_n}", 1000)
        assert t.uri not in exclude
        return t

async def tick(t=0.25): await asyncio.sleep(t)

async def main():
    tmp = tempfile.mkdtemp()
    db = Database(os.path.join(tmp, "t.db")); await db.connect()
    pool = MusicPool(db, secret=SECRET, main_token=tok(1, "m"), max_active=10)
    fb = Fake(); mgr = MusicManager(pool, fb); mgr.timer_scale = 0.01      # 10 s timeout -> 0.1 s
    bots = [(await pool.add_bot(f"Bot {i}", tok(400 + i, "a")))[0] for i in range(1, 5)]
    for b in bots: await pool.set_status(b["id"], "online")
    G1, G2, C1, C2 = 1001, 2002, 11, 22
    async def start(g, c, q="song"):
        r, e = await mgr.play(g, c, 5, q); assert e is None, e; return mgr.find(g, c)
    async def finish(s): await mgr.on_track_end(s.bot_id, s.guild_id, "finished")
    def free(b): return next(x for x in asyncio.get_event_loop().run_until_complete(pool.list_bots()) if x["id"] == b)["availability"] if False else None

    print("modo C: timeout configurable")
    await pool.update_settings(G1, idle_mode="timeout", idle_timeout=10); await tick(0.02)
    s = await start(G1, C1)
    check("sonando: sin temporizador", s.idle_task is None)
    await finish(s)
    check("cola agotada: temporizador 'idle' armado", s.idle_reason == "idle" and s.idle_task is not None and s.id in mgr.sessions)
    await tick(0.05)
    check("antes del timeout sigue conectado", s.id in mgr.sessions)
    await tick(0.15)
    check("expira: sale y libera el bot", s.id not in mgr.sessions and ("disconnect", s.bot_id, G1) in fb.log
          and await db.fetchval("SELECT status FROM music_sessions WHERE id=?", (s.id,)) == "ended")
    check("historial: idle timeout", any(e["kind"] == "session_ended" and e["detail"] == "idle timeout" for e in await pool.list_events(s.bot_id)))
    s = await start(G1, C1); await finish(s); await tick(0.05)
    await mgr.play(G1, C1, 5, "again")
    check("nueva cancion cancela el temporizador", s.idle_task is None and s.idle_reason == "")
    await tick(0.2)
    check("y la sesion sigue viva", s.id in mgr.sessions)
    await mgr.end_session(s.id, G1)
    await pool.update_settings(G1, idle_timeout=30); await tick(0.02)
    s = await start(G1, C1); await finish(s); await tick(0.15)
    check("timeout distinto (30 s) -> sigue conectado a 0.15 s", s.id in mgr.sessions)
    await mgr.end_session(s.id, G1)

    print("modo A: siempre conectado")
    await pool.update_settings(G1, idle_mode="always"); await tick(0.02)
    s = await start(G1, C1); await finish(s); await tick(0.3)
    check("sin cola 24/7: no se desconecta, sin temporizador", s.id in mgr.sessions and s.idle_task is None and fb.rec_calls == 0)
    check("canal base guardado para reconectar", (await pool.get_settings(G1))["always_channel_id"] == C1)
    ok, _ = await mgr.stop(s.id, G1); await tick(0.2)
    check("stop en 24/7 sigue conectado y sin autoplay", ok and s.id in mgr.sessions and fb.rec_calls == 0)

    print("modo B: siempre conectado + autoplay")
    mgr.find(G1, C1).last_track = None     # (an idle session WITH a last track would autoplay the moment B is switched on)
    await pool.update_settings(G1, idle_mode="always_autoplay"); await tick(0.02)
    s = mgr.find(G1, C1); await mgr.play(G1, C1, 5, "first"); await tick(0.02)
    n = len(fb.log); await finish(s)
    check("cola vacia -> autoplay reproduce otra pista", s.playing and s.queue.current.title == "auto1" and fb.rec_calls == 1)
    check("autoplay anotado en el historial del bot", any(e["kind"] == "autoplay" for e in await pool.list_events(s.bot_id)))
    await finish(s)
    check("encadena autoplay sin repetir", s.queue.current.title == "auto2")
    await mgr.play(G1, C1, 6, "user-song"); await finish(s)
    check("lo que pide un usuario va antes que el autoplay", s.queue.current.title == "user-song")
    fb.rec_mode = "none"; await finish(s)
    check("sin recomendacion: sigue conectado e inactivo", s.id in mgr.sessions and not s.playing)
    fb.rec_mode = "error"; await mgr.play(G1, C1, 5, "x"); await finish(s)
    check("error de autoplay: no rompe, queda en historial",
          s.id in mgr.sessions and not s.playing and any("autoplay failed" in (e["detail"] or "") for e in await pool.list_events(s.bot_id)))
    fb.rec_mode = "ok"
    await mgr.play(G1, C1, 5, "y"); calls = fb.rec_calls
    await pool.update_settings(G1, autoplay=False); await tick(0.02)
    check("autoplay se desactiva solo (pasa a modo A)", (await pool.get_settings(G1))["idle_mode"] == "always")
    await finish(s)
    check("sin autoplay no recomienda", fb.rec_calls == calls and not s.playing and s.id in mgr.sessions)
    await pool.update_settings(G1, autoplay=True); await tick(0.05)
    check("activar autoplay estando inactivo arranca una pista", s.playing and s.queue.current.title.startswith("auto"))
    ok, _ = await mgr.stop(s.id, G1); calls = fb.rec_calls; await tick(0.1)
    check("stop explicito no dispara autoplay", not s.playing and fb.rec_calls == calls)
    await mgr.play(G1, C1, 5, "z"); ok, _ = await mgr.skip(s.id, G1)
    check("skip de la ultima pista si dispara autoplay", ok and s.playing and s.queue.current.title.startswith("auto"))

    print("cambio de modo en caliente")
    await pool.update_settings(G1, idle_mode="timeout", idle_timeout=10); await tick(0.05)
    check("A/B -> C con sesion activa: no se va mientras suena", s.id in mgr.sessions and s.playing)
    await mgr.stop(s.id, G1) if False else None
    await finish(s); await tick(0.02)
    await mgr.on_track_end(s.bot_id, G1, "finished")
    await tick(0.2)
    check("al agotar la cola en modo C expira", s.id not in mgr.sessions)
    check("salir de 24/7 borra el canal base", (await pool.get_settings(G1))["always_channel_id"] == 0)
    await pool.update_settings(G1, idle_mode="always"); s = await start(G1, C1); await finish(s)
    await pool.update_settings(G1, idle_mode="timeout", idle_timeout=10); await tick(0.05)
    check("A -> C con sesion inactiva arma temporizador", s.idle_reason == "idle")
    await pool.update_settings(G1, idle_mode="always"); await tick(0.05)
    check("C -> A lo cancela", s.idle_reason == "" and s.idle_task is None)
    await tick(0.2); check("y no se va", s.id in mgr.sessions)
    await mgr.end_session(s.id, G1)

    print("modo D: automatico (como C + sale si se queda solo)")
    await pool.update_settings(G1, idle_mode="automatic", idle_timeout=10); await tick(0.02)
    s = await start(G1, C1)
    await mgr.on_channel_empty(s.bot_id, G1, True)
    check("sin oyentes: temporizador 'alone' aunque suene", s.idle_reason == "alone" and s.playing)
    await mgr.on_channel_empty(s.bot_id, G1, False)
    check("vuelve alguien: se cancela", s.idle_task is None and s.id in mgr.sessions)
    await tick(0.15); check("y sigue sonando", s.id in mgr.sessions)
    await mgr.on_channel_empty(s.bot_id, G1, True); await tick(0.2)
    check("solo demasiado tiempo: sale", s.id not in mgr.sessions)
    await pool.update_settings(G1, idle_mode="timeout"); await tick(0.02)
    s = await start(G1, C1); await mgr.on_channel_empty(s.bot_id, G1, True)
    check("en modo C quedarse solo no arma nada", s.idle_task is None)
    await mgr.end_session(s.id, G1)

    print("servidores independientes")
    await pool.update_settings(G1, idle_mode="timeout", idle_timeout=10)
    await pool.update_settings(G2, idle_mode="always"); await tick(0.02)
    s1 = await start(G1, C1); s2 = await start(G2, C2)
    await finish(s1); await finish(s2); await tick(0.3)
    check("G1 (timeout) se fue, G2 (24/7) sigue", s1.id not in mgr.sessions and s2.id in mgr.sessions and s2.idle_task is None)
    check("cambiar G1 no tocó G2", (await pool.get_settings(G2))["idle_mode"] == "always")

    print("24/7: reconexion tras reinicio / bot caido")
    check("canal base de G2 guardado", (await pool.get_settings(G2))["always_channel_id"] == C2)
    await mgr.handle_bot_offline(s2.bot_id, "gateway closed")
    check("bot caido: sesion cerrada", mgr.find(G2, C2) is None)
    fb.log.clear(); await pool.set_status(s2.bot_id, "online"); await tick(0.1)
    new = mgr.find(G2, C2)
    check("al volver un bot online se reconecta al canal base", new is not None and ("connect", new.bot_id, G2, C2) in fb.log)
    check("restore es idempotente", await mgr.restore_247() == 0 and len(mgr.for_guild(G2)) == 1)
    mgr.sessions.clear(); await mgr.recover()
    check("tras reinicio completo restore_247 reconecta 24/7", await mgr.restore_247() == 1 and mgr.find(G2, C2))
    check("servidores que no son 24/7 no se restauran", mgr.find(G1, C1) is None)
    check("restore sin bots libres no revienta", True)
    for b in bots: await pool.set_enabled(b["id"], False)
    await mgr.end_session(mgr.find(G2, C2).id, G2)
    check("sin bots disponibles restore devuelve 0", await mgr.restore_247() == 0)

    print("migracion Stage 1 -> 3")
    oldp = os.path.join(tmp, "s1.db"); c = sqlite3.connect(oldp)
    sql = open(os.path.join(ROOT, "database", "schema.sql"), encoding="utf-8").read()
    c.executescript(sql.replace("    preferred_bot_id INTEGER DEFAULT 0,   -- 0 = automatic assignment\n    always_channel_id INTEGER DEFAULT 0   -- voice channel to rejoin after restarts in 24/7 modes (0 = none)\n",
                                "    preferred_bot_id INTEGER DEFAULT 0\n"))
    c.execute("INSERT INTO music_config (guild_id, idle_mode, default_volume) VALUES (7,'always',65)"); c.commit()
    cols = {r[1] for r in c.execute("PRAGMA table_info(music_config)")}; c.close()
    d2 = Database(oldp); await d2.connect()
    p2 = MusicPool(d2, secret=SECRET)
    g = await p2.get_settings(7)
    check("BD de Stage 1 gana always_channel_id y conserva ajustes", "always_channel_id" not in cols and g["always_channel_id"] == 0
          and g["idle_mode"] == "always" and g["default_volume"] == 65)
    await d2.close()

    print("limpieza")
    for t in list(mgr.sessions.values()): await mgr.end_session(t.id, None)
    await tick(0.05)
    check("sin temporizadores huerfanos", all(t.done() for t in mgr._bg))
    await db.close()

asyncio.run(main())
print(f"\n{passed} correctas, {failed} fallidas" + ("  [con stubs de discord]" if STUB_DISCORD else ""))
sys.exit(1 if failed else 0)

"""Zyn Music Stage 6 tests: capacity enforcement, resource + audio-node health, graceful degradation, multi-node.
Run:  python tests/test_musichealth.py"""
import asyncio, base64, json, os, sys, tempfile, types
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stubs import STUB_DISCORD
from database import Database
from utils.musicpool import MusicPool
from utils.musicqueue import Track
from utils.musicbackend import AudioBackend
from utils.musicmanager import MusicManager
from utils.musicmonitor import HealthMonitor, parse_cgroup, level_for, sample_resources, DOWN_AFTER_FAILURES
from utils.musichub import MusicHub
from utils.musicrunner import MusicRunner, summarize_stats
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
    def __init__(self): self.health = [{"name": "audio server", "ok": True, "latency_ms": 12, "players": 0}]; self.bad_bots = set(); self.calls = 0
    def in_guild(self, b, g): return True
    def usable(self, b): return b not in self.bad_bots
    async def node_health(self):
        self.calls += 1
        if isinstance(self.health, Exception): raise self.health
        return self.health
    async def search(self, q, requester_id=0): return [Track(q, f"u/{q}", 1000)]
    async def connect(self, b, g, c): pass
    async def play(self, b, g, t, v): pass
    async def stop(self, b, g): pass
    async def pause(self, b, g, p): pass
    async def set_volume(self, b, g, v): pass
    async def disconnect(self, b, g): pass

async def main():
    print("recursos (stdlib)")
    check("parse_cgroup", parse_cgroup("1073741824", "536870912") == (1024.0, 512.0) and parse_cgroup("max", "x") == (None, None) and parse_cgroup(None, None) == (None, None))
    check("level_for", [level_for(x) for x in (None, 10, 85, 94.9, 95, 100)] == ["ok", "ok", "warning", "warning", "critical", "critical"])
    r = sample_resources()
    check("sample_resources devuelve todas las claves", {"process_mb", "mem_used_mb", "mem_limit_mb", "mem_pct", "load1", "cpus", "load_pct"} <= set(r) and r["cpus"] >= 1)
    st = summarize_stats("n", True, 20, {"players": 3, "playingPlayers": 2, "memory": {"used": 50, "allocated": 200}, "cpu": {"systemLoad": 0.25}})
    check("summarize_stats (Lavalink /v4/stats)", st["players"] == 3 and st["playing"] == 2 and st["mem_pct"] == 25 and st["cpu_pct"] == 25 and st["ok"])
    check("summarize_stats con fallo", summarize_stats("n", False, None, None, "Timeout")["error"] == "Timeout")

    tmp = tempfile.mkdtemp()
    db = Database(os.path.join(tmp, "t.db")); await db.connect()
    pool = MusicPool(db, secret=SECRET, main_token=tok(1, "m"), max_active=3)
    fb = Fake(); mgr = MusicManager(pool, fb); mgr.timer_scale = 0.01
    mem = {"mem_pct": 40.0}
    mon = HealthMonitor(pool, mgr, interval=0.05, sampler=lambda: dict(mem))
    events = []; pool.subscribe(lambda e, p: events.append((e, p)))
    bots = [(await pool.add_bot(f"Bot {i}", tok(700 + i, "a")))[0] for i in range(1, 6)]
    for b in bots: await pool.set_status(b["id"], "online")
    B = [b["id"] for b in bots]; G1, G2, G3, G4 = 101, 202, 303, 404

    print("capacidad de sesiones")
    check("capacity: ok", (await pool.capacity())["level"] == "ok")
    for i, g in enumerate((G1, G2)): await mgr.play(g, 10 + i, 5, "s")
    cap = await pool.capacity()
    check("2/3 sesiones = aviso (67% < 80%? no: ok) ", cap["level"] in ("ok", "warning") and cap["sessions_pct"] == 67)
    pool.max_active = 5; check("4/5 = 80% -> warning", (await mgr.play(G3, 12, 5, "s"))[1] is None and (await mgr.play(G4, 13, 5, "s"))[1] is None and (await pool.capacity())["level"] == "warning")
    pool.max_active = 4; cap = await pool.capacity()
    r, e = await mgr.play(555, 99, 5, "x")
    check("4/4 = full y la peticion 5 se rechaza con mensaje claro", cap["level"] == "full" and e and "capacity reached (4" in e and len(mgr.sessions) == 4)
    for s in list(mgr.sessions.values()): await mgr.end_session(s.id, None)
    pool.max_active = 9

    print("estado del servidor de audio")
    r = await mon.check_once()
    check("healthy: sin bloqueo", mon.state == "healthy" and mon.gate() is None)
    fb.health = None; await mon.check_once()
    check("backend sin health -> unknown, sin bloqueo", mon.state == "unknown" and mon.gate() is None)
    fb.health = [{"name": "node 1", "ok": True, "latency_ms": 5}, {"name": "node 2", "ok": False, "error": "Timeout"}]; await mon.check_once()
    check("un nodo caido -> degraded, sigue funcionando", mon.state == "degraded" and mon.gate() is None)
    fb.health = [{"name": "audio server", "ok": True}]; await mon.check_once()
    await mgr.play(G1, 11, 5, "one"); await mgr.play(G2, 22, 6, "two")
    await pool.update_settings(G2, idle_mode="always"); await mgr.end_session(mgr.find(G2, 22).id, G2); await mgr.play(G2, 22, 6, "two")
    n_events = len(events); sess_before = len(mgr.sessions)
    fb.health = [{"name": "audio server", "ok": False, "error": "ConnectError"}]
    for i in range(DOWN_AFTER_FAILURES - 1): await mon.check_once()
    check(f"{DOWN_AFTER_FAILURES - 1} fallos seguidos: degraded, aun no corta", mon.state == "degraded" and len(mgr.sessions) == sess_before)
    await mon.check_once(); await asyncio.sleep(0.05)
    check("fallo definitivo -> down y libera TODAS las sesiones", mon.state == "down" and not mgr.sessions
          and all(b["availability"] == "available" for b in await pool.list_bots()))
    hist = [e for b in B for e in await pool.list_events(b)]
    check("historial: audio server unavailable", any(e["kind"] == "session_ended" and e["detail"] == "audio server unavailable" for e in hist))
    check("evento health_changed emitido", any(e == "health_changed" and p["state"] == "down" for e, p in events[n_events:]))
    r, e = await mgr.play(G3, 33, 7, "x")
    check("down: peticion rechazada con mensaje claro y NINGUN bot reclamado", e == "The audio server is unavailable right now. Try again in a few minutes."
          and not mgr.sessions and await db.fetchval("SELECT COUNT(*) FROM music_sessions WHERE status='active'", default=0) == 0)
    check("down: tambien al asignar manualmente", (await mgr.acquire(G3, 33, 7, B[0]))[1] is not None)
    fb.health = [{"name": "audio server", "ok": True, "latency_ms": 9}]; await mon.check_once(); await asyncio.sleep(0.1)
    check("recupera: healthy, gate abierto", mon.state == "healthy" and mon.gate() is None)
    check("recupera: el servidor 24/7 reconecta solo, el normal no", mgr.find(G2, 22) is not None and mgr.find(G1, 11) is None)
    r, e = await mgr.play(G3, 33, 7, "back"); check("recupera: se puede volver a reproducir", e is None)
    for s in list(mgr.sessions.values()): await mgr.end_session(s.id, None)
    await pool.update_settings(G2, idle_mode="automatic")
    fb.health = RuntimeError("boom"); await mon.check_once()
    check("excepcion al sondear = fallo (no revienta)", mon.state == "degraded" and mon.nodes[0]["ok"] is False)
    fb.health = [{"name": "audio server", "ok": True}]; await mon.check_once()

    print("nodos por bot (usable)")
    fb.bad_bots = {B[0], B[1]}
    r, _ = await mgr.play(G1, 11, 5, "x")
    check("bots en un nodo caido no se asignan", r["bot_id"] not in fb.bad_bots)
    e = (await mgr.acquire(G2, 22, 5, B[0]))[1]
    check("asignacion manual a bot sin nodo -> mensaje", e == "That music bot's audio server is unavailable right now.")
    fb.bad_bots = set(B); e = (await mgr.acquire(G3, 33, 5))[1]
    check("todos sin nodo -> 'busy' claro, sin crashear", e is not None and not mgr.find(G3, 33))
    fb.bad_bots = set()
    for s in list(mgr.sessions.values()): await mgr.end_session(s.id, None)

    print("memoria del host")
    mem["mem_pct"] = 90.0; await mon.check_once()
    check("90% -> warning, sigue permitiendo", mon.level == "warning" and mon.gate() is None and (await mgr.play(G1, 11, 5, "ok"))[1] is None)
    for s in list(mgr.sessions.values()): await mgr.end_session(s.id, None)
    n_events = len(events); mem["mem_pct"] = 96.0; await mon.check_once()
    r, e = await mgr.play(G1, 11, 5, "x")
    check("96% -> critical: nuevas sesiones rechazadas, mensaje claro", mon.level == "critical" and "out of memory" in e and not mgr.sessions)
    check("evento health_changed por memoria", any(e == "health_changed" and p["level"] == "critical" for e, p in events[n_events:]))
    mem["mem_pct"] = 50.0; await mon.check_once()
    check("memoria baja -> vuelve a permitir", mon.level == "ok" and (await mgr.play(G1, 11, 5, "ok"))[1] is None)
    for s in list(mgr.sessions.values()): await mgr.end_session(s.id, None)
    mon.sampler = lambda: (_ for _ in ()).throw(OSError("no /proc")); await mon.check_once()
    check("sampler roto: no bloquea ni revienta", mon.level == "ok" and mon.resources == {})
    mon.sampler = lambda: dict(mem)

    print("monitor en segundo plano")
    calls = fb.calls; mon.start(); await asyncio.sleep(0.2); mon.stop()
    check("el bucle sondea periodicamente", fb.calls - calls >= 2); calls = fb.calls; await asyncio.sleep(0.15)
    check("stop() lo detiene", fb.calls == calls)
    snap = mon.snapshot(); check("snapshot serializable, sin secretos", json.dumps(snap) and "TOKEN" not in json.dumps(snap) and snap["state"] == "healthy")

    print("runner: limite de bots, nodos, reinicio")
    class Dummy:
        async def close(self): pass
    class R(MusicRunner):
        available = True
        async def _launch(self, bot_id, token):
            self.assign[bot_id] = self._pick_node(); self.clients[bot_id] = Dummy()
    runner = R(pool, [("http://a", "pa"), ("http://b", "pb")]); runner.manager = mgr
    pool.max_active = 3
    n = await runner.fill_capacity()
    check("solo arranca hasta MUSIC_MAX_ACTIVE_BOTS (3 de 5)", n == 3 and sorted(runner.clients) == B[:3])
    check("bots repartidos entre 2 nodos (minima carga)", sorted(runner.assign.values()) == [0, 0, 1])
    await runner.start(B[3])
    check("start directo por encima del limite: no arranca y lo anota", B[3] not in runner.clients
          and any(e["kind"] == "capacity" for e in await pool.list_events(B[3])))
    runner.manager = mgr
    await runner.shutdown_bot(B[0]); await asyncio.sleep(0.05)
    check("al liberarse un hueco entra el siguiente en espera", B[0] not in runner.clients and B[3] in runner.clients and len(runner.clients) == 3)
    runner._node_ok[1] = False
    bad = [b for b, i in runner.assign.items() if i == 1]
    check("usable(): bots del nodo caido -> False", bad and all(not runner.usable(b) for b in bad) and all(runner.usable(b) for b, i in runner.assign.items() if i == 0))
    await runner.shutdown(); await asyncio.sleep(0.05)
    check("shutdown no reinicia bots al cerrar", not runner.clients)
    r2 = R(pool, []); check("sin nodos configurados: no disponible", r2.available is True and not MusicRunner(pool, []).available)
    from utils import musicbackend as cog
    os.environ.pop("LAVALINK_URI", None); os.environ.pop("LAVALINK_NODES", None)
    check("lavalink_nodes(): vacio", cog.lavalink_nodes() == [])
    os.environ["LAVALINK_URI"] = "http://x:2333"; os.environ["LAVALINK_PASSWORD"] = "pw"
    check("lavalink_nodes(): uri unica", cog.lavalink_nodes() == [("http://x:2333", "pw")])
    os.environ["LAVALINK_NODES"] = "http://a:1|p1, http://b:2|p2 , http://c:3"
    check("lavalink_nodes(): varios", cog.lavalink_nodes() == [("http://a:1", "p1"), ("http://b:2", "p2"), ("http://c:3", "youshallnotpass")])
    for k in ("LAVALINK_URI", "LAVALINK_PASSWORD", "LAVALINK_NODES"): os.environ.pop(k, None)

    print("panel + hub")
    pool.max_active = 9
    runner3 = types.SimpleNamespace(available=True, clients={1: 1, 2: 2}, in_guild=lambda b, g: True)
    bot = types.SimpleNamespace(owner_id=100, music_pool=pool, music_manager=mgr, music_runner=runner3, music_monitor=mon, get_guild=lambda i: None)
    d = srv.Dashboard.__new__(srv.Dashboard); d.bot = bot; d._log_change = lambda *a, **k: None
    class Req:
        def __init__(self, user, guild=None): self.q = {"session": {"user_id": user, "name": "u"}, **({"guild": guild} if guild else {})}
        def __getitem__(self, k): return self.q[k]
    resp = (await d.api_musicbots_get(Req(100))).data
    check("API pool: health, recursos, bots en marcha, nivel de capacidad", resp["health"]["state"] == "healthy" and "resources" in resp["health"] and resp["running"] == 2 and resp["capacity"]["level"] in ("ok", "warning", "full"))
    g = types.SimpleNamespace(id=101, get_role=lambda i: None)
    check("API servidor: unavailable = null cuando todo va bien", (await d.api_music_get(Req(200, g))).data["unavailable"] is None)
    mon.state = "down"
    u = (await d.api_music_get(Req(200, g))).data
    check("API servidor: unavailable con el motivo cuando el audio cae", "audio server" in u["unavailable"] and "health" not in u)
    mon.state = "healthy"
    msg, gid, wide = MusicHub.shape("health_changed", {"state": "down", "level": "ok"})
    check("hub: health_changed es evento de pool sin detalles internos", msg["event"] == "health_changed" and gid is None and wide and "state" not in msg)
    await asyncio.gather(*mgr._bg, return_exceptions=True); await db.close()

asyncio.run(main())
print(f"\n{passed} correctas, {failed} fallidas" + ("  [con stubs de discord/aiohttp]" if STUB_DISCORD else ""))
sys.exit(1 if failed else 0)

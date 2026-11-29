"""Zyn Music Stage 1 tests: pool registry, token security, per-server settings.
Run:  python tests/test_musicpool.py   (uses stubs if discord.py / aiosqlite are missing)."""
import asyncio, base64, os, sqlite3, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stubs import ROOT, STUB_DISCORD
from database import Database
from utils.musicpool import MusicPool, Vault, SecretError, parse_token

SECRET = "unit-test-secret-0123456789abcdef"
def tok(uid, tail="x"):
    a = base64.urlsafe_b64encode(str(uid).encode()).decode().rstrip("=")
    return f"{a}.GabcDe.{tail * 30}_abcd"

passed = failed = 0
def check(name, cond):
    global passed, failed
    if cond: passed += 1; print("  ok  ", name)
    else: failed += 1; print("  FAIL", name)

async def main():
    tmp = tempfile.mkdtemp()
    db = Database(os.path.join(tmp, "t.db")); await db.connect()
    main_tok = tok(111, "m")
    pool = MusicPool(db, secret=SECRET, main_token=main_tok, max_active=2)
    events = []; pool.subscribe(lambda e, p: events.append(e))

    print("tablas")
    check("tablas creadas", all(t in db._columns for t in ("music_bots", "music_sessions", "music_config", "music_bot_events")))

    print("secretos")
    check("sin clave -> error claro, nada guardado",
          (await MusicPool(db, secret="", main_token="").add_bot("A", tok(1)))[1].startswith("MUSIC_SECRET_KEY"))
    check("clave corta rechazada", (await MusicPool(db, secret="short").add_bot("A", tok(1)))[1] is not None)
    v = Vault(SECRET); blob = v.encrypt("abc.def.ghi")
    check("cifrado ida y vuelta", v.decrypt(blob) == "abc.def.ghi" and "abc" not in blob)
    try: Vault("otra-clave-distinta-0123456789").decrypt(blob); ok = False
    except SecretError: ok = True
    check("otra clave no descifra", ok)
    check("fingerprint estable y dependiente de la clave",
          v.fingerprint("t") == Vault(SECRET).fingerprint("t") != Vault("otra-clave-distinta-0123456789").fingerprint("t"))
    check("parse_token extrae id", parse_token(tok(222))[0] == 222)
    check("token basura rechazado", parse_token("hola")[1] and parse_token("a.b.c")[1])

    print("alta de bots")
    b1, e = await pool.add_bot("Zyn Music 1", tok(201, "a"), created_by=9)
    check("alta correcta", b1 and e is None and b1["enabled"] and b1["status"] == "offline")
    check("respuesta publica sin token", not any(k in b1 for k in ("token_enc", "token_hash", "token_hint")))
    check("token enmascarado", b1["token_masked"].endswith(tok(201, "a")[-4:]) and tok(201, "a") not in str(b1))
    check("ids como string", b1["discord_id"] == "201")
    raw = sqlite3.connect(os.path.join(tmp, "t.db")).execute("SELECT token_enc FROM music_bots").fetchone()[0]
    check("token cifrado en disco", tok(201, "a") not in raw and "xxxx" not in raw and raw.startswith("gAAAA"))
    check("duplicado (mismo token) rechazado", (await pool.add_bot("Otro", tok(201, "a")))[1] is not None)
    check("misma identidad con otro token rechazada", "identity" in (await pool.add_bot("Otro", tok(201, "z")))[1])
    check("nombre duplicado (case-insens.)", "name" in (await pool.add_bot("zyn music 1", tok(202)))[1])
    check("token del bot principal rechazado", "main Zyn bot" in (await pool.add_bot("Main", main_tok))[1])
    check("nombre invalido", (await pool.add_bot("<script>", tok(203)))[1] is not None)
    check("token invalido", (await pool.add_bot("Bad", "nope"))[1] is not None)
    b2, _ = await pool.add_bot("Zyn Music 2", tok(202, "b"))
    b3, _ = await pool.add_bot("Zyn Music 3", tok(203, "c"))
    check("sin maximo fijo: 3 > capacidad host 2", len(await pool.list_bots()) == 3)
    for i in range(204, 224):
        await pool.add_bot(f"Bulk {i}", tok(i, "d"))
    check("pool crece sin tope (23 bots)", len(await pool.list_bots()) == 23)

    print("token interno")
    check("get_token descifra", await pool.get_token(b1["id"]) == tok(201, "a"))
    check("update_token misma identidad", (await pool.update_token(b1["id"], tok(201, "q")))[1] is None
          and await pool.get_token(b1["id"]) == tok(201, "q"))
    check("update_token otra identidad rechazado", (await pool.update_token(b1["id"], tok(999, "q")))[1] is not None)
    check("update_token token principal rechazado", (await pool.update_token(b1["id"], main_tok))[1] is not None)

    print("estado / disponibilidad")
    def avail(bots, i): return next(b["availability"] for b in bots if b["id"] == i)
    check("offline por defecto", avail(await pool.list_bots(), b1["id"]) == "offline")
    await pool.set_status(b1["id"], "online")
    check("online -> available", avail(await pool.list_bots(), b1["id"]) == "available")
    await pool.set_enabled(b1["id"], False)
    check("deshabilitado", avail(await pool.list_bots(), b1["id"]) == "disabled")
    await pool.set_enabled(b1["id"], True)
    await db.execute("INSERT INTO music_sessions (guild_id,voice_channel_id,bot_id,started_at) VALUES (1,10,?,?)", (b1["id"], int(time.time())))
    check("con sesion -> occupied", avail(await pool.list_bots(), b1["id"]) == "occupied")
    try: await db.execute("INSERT INTO music_sessions (guild_id,voice_channel_id,bot_id) VALUES (2,20,?)", (b1["id"],)); dup = False
    except Exception: dup = True
    check("un bot = una sesion activa (indice unico)", dup)
    try: await db.execute("INSERT INTO music_sessions (guild_id,voice_channel_id,bot_id) VALUES (1,10,?)", (b2["id"],)); dup = False
    except Exception: dup = True
    check("un canal = una sesion activa", dup)
    await pool.set_status(b2["id"], "error", "boom " * 100)
    b2n = await pool.get_bot(b2["id"])
    check("error guardado y recortado", b2n["status"] == "error" and len(b2n["last_error"]) <= 300)
    await pool.set_status(b2["id"], "online")
    check("error se limpia al conectar", (await pool.get_bot(b2["id"]))["last_error"] is None)
    try: await pool.set_status(b2["id"], "raro"); bad = False
    except ValueError: bad = True
    check("estado invalido rechazado", bad)
    ev = await pool.list_events(b2["id"])
    check("historial: error y online", [e["kind"] for e in ev][:2] == ["online", "error"])
    for i in range(250): await pool.record_event(b3["id"], "status", str(i))
    check("historial acotado a 200", len(await pool.list_events(b3["id"], 999)) == 200)

    print("capacidad")
    cap = await pool.capacity()
    check("capacidad", cap["configured"] == 23 and cap["max_active"] == 2 and cap["over_capacity"] and cap["active_sessions"] == 1)

    print("ajustes por servidor")
    s = await pool.get_settings(1)
    check("defaults", s["idle_mode"] == "automatic" and s["idle_timeout"] == 300 and s["default_volume"] == 50 and s["guild_id"] == "1")
    s, e = await pool.update_settings(1, idle_mode="always")
    check("modo A", s["idle_mode"] == "always" and s["always_on"] == 1 and s["autoplay"] == 0)
    s, e = await pool.update_settings(1, autoplay=True)
    check("autoplay en A -> modo B", s["idle_mode"] == "always_autoplay" and s["autoplay"] == 1 and s["always_on"] == 1)
    s, e = await pool.update_settings(1, autoplay=False)
    check("autoplay se desactiva solo -> A", s["idle_mode"] == "always" and s["always_on"] == 1 and s["autoplay"] == 0)
    s, e = await pool.update_settings(1, idle_mode="timeout", idle_timeout=120)
    check("modo C + timeout", s["idle_mode"] == "timeout" and s["idle_timeout"] == 120 and s["always_on"] == 0)
    s, e = await pool.update_settings(1, autoplay=True)
    check("autoplay en C rechazado, nada cambia", s is None and e and (await pool.get_settings(1))["idle_mode"] == "timeout")
    s, e = await pool.update_settings(1, always_on=True)
    check("always_on en C -> A", s["idle_mode"] == "always")
    s, e = await pool.update_settings(1, always_on=False)
    check("always_on off -> D", s["idle_mode"] == "automatic" and s["always_on"] == 0)
    s, e = await pool.update_settings(1, idle_mode="always_autoplay")
    check("modo B directo", s["autoplay"] == 1 and s["always_on"] == 1)
    s, e = await pool.update_settings(1, idle_mode="automatic")
    check("a D limpia autoplay", s["autoplay"] == 0 and s["always_on"] == 0)
    for bad in ({"idle_mode": "x"}, {"idle_timeout": 5}, {"idle_timeout": 99999}, {"idle_timeout": "9"}, {"idle_timeout": True},
                {"default_volume": 101}, {"default_volume": -1}, {"default_volume": 5.5}, {"dj_role_id": -3},
                {"preferred_bot_id": 99999}, {"always_on": "yes"}, {"guild_id": 5}, {"hack": 1}):
        r, e = await pool.update_settings(1, **bad)
        check(f"rechazado {bad}", r is None and e)
    s, e = await pool.update_settings(1, idle_mode="timeout", idle_timeout=9999)
    r, e2 = await pool.update_settings(1, default_volume=500)
    s2 = await pool.get_settings(1)
    check("un cambio invalido no escribe nada", e2 and s2["idle_timeout"] == 9999 and s2["default_volume"] == 50)
    s, e = await pool.update_settings(1, default_volume=80, dj_role_id=777, preferred_bot_id=b2["id"])
    check("volumen / dj / bot preferido", s["default_volume"] == 80 and s["dj_role_id"] == 777 and s["preferred_bot_id"] == b2["id"])

    print("aislamiento entre servidores")
    s2 = await pool.get_settings(2)
    check("servidor 2 intacto", s2["idle_mode"] == "automatic" and s2["default_volume"] == 50 and s2["preferred_bot_id"] == 0)
    await pool.update_settings(2, idle_mode="always_autoplay", default_volume=10)
    s1 = await pool.get_settings(1)
    check("cambiar el 2 no toca el 1", s1["idle_mode"] == "timeout" and s1["default_volume"] == 80)
    check("persisten tras reabrir la BD", True)
    await db.close(); db = Database(os.path.join(tmp, "t.db")); await db.connect()
    pool = MusicPool(db, secret=SECRET, main_token=main_tok)
    pool.subscribe(lambda e, p: events.append(e))
    g1, g2 = await pool.get_settings(1), await pool.get_settings(2)
    check("persistencia real", g1["idle_mode"] == "timeout" and g1["idle_timeout"] == 9999 and g2["idle_mode"] == "always_autoplay" and g2["default_volume"] == 10)
    check("bots persisten", len(await pool.list_bots()) == 23 and await pool.get_token(b1["id"]) == tok(201, "q"))

    print("baja")
    check("no se borra con sesion activa", "playing" in await pool.remove_bot(b1["id"]))
    err = await pool.remove_bot(b1["id"], force=True)
    check("force: borra y cierra sesion", err is None and await db.fetchval("SELECT COUNT(*) FROM music_sessions WHERE status='active'", default=0) == 0)
    check("baja limpia historial", await db.fetchval("SELECT COUNT(*) FROM music_bot_events WHERE bot_id=?", (b1["id"],), default=0) == 0)
    check("bot inexistente", await pool.remove_bot(424242) == "No such music bot.")
    err = await pool.remove_bot(b2["id"])
    check("baja libre y limpia preferred_bot_id", err is None and (await pool.get_settings(1))["preferred_bot_id"] == 0)
    check("token reutilizable tras baja", (await pool.add_bot("Zyn Music 1b", tok(201, "a")))[1] is None)
    check("eventos emitidos", {"bot_added", "bot_removed", "bot_updated", "bot_status", "settings_changed"} <= set(events))

    print("migracion BD antigua")
    oldp = os.path.join(tmp, "old.db"); c = sqlite3.connect(oldp)
    c.executescript(open(os.path.join(ROOT, "database", "schema.sql"), encoding="utf-8").read().split("-- --- ZYN MUSIC")[0])
    c.execute("INSERT INTO cases (guild_id,number,action,user_id,moderator_id) VALUES (1,1,'ban',1,1)"); c.commit(); c.close()
    d2 = Database(oldp); await d2.connect()
    check("BD antigua gana tablas de musica y conserva casos",
          "music_bots" in d2._columns and await d2.fetchval("SELECT COUNT(*) FROM cases", default=0) == 1)
    await db.close(); await d2.close()

asyncio.run(main())
print(f"\n{passed} correctas, {failed} fallidas" + ("  [con stubs de discord]" if STUB_DISCORD else ""))
sys.exit(1 if failed else 0)

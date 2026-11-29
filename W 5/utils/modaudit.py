"""Quien hizo que: atribucion de acciones de moderacion con el audit log.

Discord no dice en el evento (`on_member_remove`, `on_member_ban`...) quien lo
provoco; solo el audit log lo sabe, y llega con un pequeño retraso. Este modulo:

  * busca la entrada correcta del audit log (mismo objetivo, reciente, misma
    accion) y NUNCA inventa un autor: si no la encuentra el autor es
    'Unknown / unavailable';
  * distingue expulsion de salida voluntaria, y desconexion forzada de voz de
    una salida normal o un movimiento entre canales;
  * crea el caso (utils/modlog.create_case) sin duplicar lo que Zyn Bot ya
    registro por su cuenta (comandos, anti-spam, escalada, panel web...).

Regla anti-duplicados: toda accion que Zyn Bot hace via API aparece en el audit
log con el propio bot como autor, y Zyn ya crea su caso. Si el autor es el bot
no se crea nada mas. Sin audit log se mira si hay un caso reciente del mismo
tipo sobre ese usuario.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone

import discord

import config
from . import embeds, helpers, modlog

log = logging.getLogger("bot.modaudit")

# Esperas (s) antes de cada consulta al audit log. El audit log tarda ~1 s.
AUDIT_DELAYS = (1.5, 2.0)
SETTLE = 1.5            # espera cuando no hay permiso de audit log, para no adelantarnos al caso de Zyn
RECENT = 30             # una entrada vale si tiene <= 30 s respecto al evento
FALLBACK_WINDOW = 90    # sin audit log: caso del bot de hace <= 90 s = mismo evento
VOICE_NEW_WINDOW = 15   # desconexion: entrada creada hasta 15 s antes del evento
VOICE_BATCH_WINDOW = 90 # entrada ya usada y con contador mayor (varias a la vez)
_MISSING = object()

_locks: dict[int, asyncio.Lock] = {}
# (guild_id, 'member_disconnect' | 'member_move') -> {entry_id: (veces atribuidas, ultimo uso)}
_used: dict[tuple[int, str], dict[int, tuple[int, float]]] = {}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _lock(guild_id: int) -> asyncio.Lock:
    return _locks.setdefault(guild_id, asyncio.Lock())


def _action(name: str):
    return getattr(discord.AuditLogAction, name)


def _target_id(entry) -> int | None:
    target = getattr(entry, "target", None)
    return getattr(target, "id", target)


def _age(entry, event_time: datetime) -> float:
    return (event_time - entry.created_at).total_seconds()


# ---------------------------------------------------------------------------
#  Resultados
# ---------------------------------------------------------------------------
@dataclass
class Outcome:
    """Que ha pasado con un evento.

    kind: 'recorded'   caso nuevo creado a partir del audit log
          'zyn'        lo hizo Zyn Bot (o ya habia un caso suyo): no se crea nada
          'duplicate'  esa entrada del audit log ya estaba registrada
          'left'       no hay accion de moderacion (p. ej. salida voluntaria)
          'unverified' no se pudo comprobar (falta permiso / error de Discord)
          'expired'    el timeout caduco solo
    """
    kind: str
    actor: object | None = None
    reason: str | None = None
    case_number: int | None = None
    case: dict | None = None
    audit_status: str = "found"
    detail: str = ""


@dataclass
class Lookup:
    entry: object | None
    status: str          # 'found' | 'not_found' | 'no_permission' | 'error'


async def audit_lookup(guild: discord.Guild, action: str, match, *,
                       delays=None, limit: int = 10) -> Lookup:
    """Busca una entrada del audit log que cumpla `match(entry)`.

    Distingue 'no hay entrada' de 'no puedo mirar' para poder decirlo."""
    me = getattr(guild, "me", None)
    if me is None or not me.guild_permissions.view_audit_log:
        return Lookup(None, "no_permission")
    status = "not_found"
    for delay in (AUDIT_DELAYS if delays is None else delays):
        if delay:
            await asyncio.sleep(delay)
        try:
            async for entry in guild.audit_logs(limit=limit, action=_action(action)):
                if match(entry):
                    return Lookup(entry, "found")
        except discord.Forbidden:
            return Lookup(None, "no_permission")
        except discord.HTTPException:
            status = "error"
    return Lookup(None, status)


# ---------------------------------------------------------------------------
#  Registro (sin duplicados)
# ---------------------------------------------------------------------------
async def _recent_case(db, guild_id: int, user_id: int, actions: tuple[str, ...],
                       window: int = FALLBACK_WINDOW) -> dict | None:
    marks = ",".join("?" * len(actions))
    return await db.fetchone(
        f"SELECT * FROM cases WHERE guild_id=? AND user_id=? AND action IN ({marks}) "
        f"AND created_at>=? ORDER BY id DESC LIMIT 1",
        (guild_id, user_id, *actions, int(time.time()) - window))


async def record(bot, guild: discord.Guild, action: str, target, entry, *,
                 reason: str | None, same_actions: tuple[str, ...],
                 duration: int | None = None, ends_at: int | None = None,
                 channel=None, audit_status: str = "found") -> Outcome:
    """Crea el caso de una accion detectada, salvo que ya este registrada."""
    async with _lock(guild.id):
        if entry is not None and channel is None:
            seen = await bot.db.fetchone(
                "SELECT * FROM cases WHERE guild_id=? AND audit_entry_id=?",
                (guild.id, entry.id))
            if seen:
                return Outcome("duplicate", case=seen, case_number=seen["number"],
                               reason=seen["reason"], audit_status=audit_status)
        actor = getattr(entry, "user", None) if entry is not None else None
        bot_id = bot.user.id if getattr(bot, "user", None) else None

        if actor is not None and actor.id == bot_id and channel is None:
            case = await _recent_case(bot.db, guild.id, target.id, same_actions, 300)
            return Outcome("zyn", actor=None, case=case,
                           case_number=case["number"] if case else None,
                           reason=case["reason"] if case else getattr(entry, "reason", None),
                           audit_status=audit_status)
        if actor is None and channel is None:
            if audit_status == "no_permission":
                await asyncio.sleep(SETTLE)       # dejar que Zyn termine de crear su caso
            case = await _recent_case(bot.db, guild.id, target.id, same_actions)
            if case:
                return Outcome("zyn", case=case, case_number=case["number"],
                               reason=case["reason"], audit_status=audit_status)

        number = await modlog.create_case(
            bot, guild, action, target, actor, reason, duration, notify=False,
            source="audit", ends_at=ends_at,
            audit_entry_id=entry.id if (entry is not None and channel is None) else None,
            channel=channel)
        return Outcome("recorded", actor=actor, reason=reason, case_number=number,
                       audit_status=audit_status)


# ---------------------------------------------------------------------------
#  Expulsiones
# ---------------------------------------------------------------------------
async def handle_kick(bot, guild: discord.Guild, member, *, delays=None) -> Outcome:
    """`on_member_remove`: solo es expulsion si el audit log lo confirma."""
    event_time = _now()
    lk = await audit_lookup(
        guild, "kick", lambda e: _target_id(e) == member.id and -5 <= _age(e, event_time) <= RECENT,
        delays=delays)
    if lk.entry is None:
        kind = "unverified" if lk.status in ("no_permission", "error") else "left"
        return Outcome(kind, audit_status=lk.status)
    return await record(bot, guild, "kick", member, lk.entry, reason=lk.entry.reason,
                        same_actions=("kick",))


# ---------------------------------------------------------------------------
#  Baneos / desbaneos
# ---------------------------------------------------------------------------
async def handle_ban(bot, guild: discord.Guild, user, *, delays=None) -> Outcome:
    event_time = _now()
    lk = await audit_lookup(
        guild, "ban", lambda e: _target_id(e) == user.id and -5 <= _age(e, event_time) <= RECENT,
        delays=delays)
    reason = lk.entry.reason if lk.entry is not None else None
    if lk.entry is None:
        try:                                   # el motivo del ban se puede leer sin audit log
            ban = await guild.fetch_ban(discord.Object(id=user.id))
            reason = ban.reason
        except (discord.Forbidden, discord.NotFound, discord.HTTPException):
            pass
    return await record(bot, guild, "ban", user, lk.entry, reason=reason,
                        same_actions=("ban", "tempban", "softban"), audit_status=lk.status)


async def handle_unban(bot, guild: discord.Guild, user, *, delays=None) -> Outcome:
    event_time = _now()
    lk = await audit_lookup(
        guild, "unban", lambda e: _target_id(e) == user.id and -5 <= _age(e, event_time) <= RECENT,
        delays=delays)
    reason = lk.entry.reason if lk.entry is not None else None
    return await record(bot, guild, "unban", user, lk.entry, reason=reason,
                        same_actions=("unban", "softban"), audit_status=lk.status)


# ---------------------------------------------------------------------------
#  Timeouts
# ---------------------------------------------------------------------------
def snap_duration(seconds: float) -> int:
    """Duracion real aproximada: los timeouts de la interfaz de Discord son
    multiplos de 1 min; el audit log llega con unos segundos de retraso."""
    secs = max(0, int(round(seconds)))
    nearest = int(round(secs / 60.0)) * 60
    return nearest if nearest and abs(secs - nearest) <= 5 else secs


def timeout_change(entry) -> tuple:
    """(valor_antes, valor_despues) de communication_disabled_until en una
    entrada member_update; _MISSING si la entrada no toca el timeout. Cuando el
    timeout se quita, Discord omite el valor nuevo (queda _MISSING)."""
    return (getattr(entry.before, "timed_out_until", _MISSING),
            getattr(entry.after, "timed_out_until", _MISSING))


def _is_apply(entry, until: datetime) -> bool:
    _, new = timeout_change(entry)
    return isinstance(new, datetime) and abs((new - until).total_seconds()) <= 2


def _is_removal(entry) -> bool:
    old, new = timeout_change(entry)
    return isinstance(old, datetime) and (new is _MISSING or new is None)


async def handle_timeout(bot, guild: discord.Guild, before, after, *, delays=None) -> Outcome | None:
    """`on_member_update`: aplica / quita timeout. None si no cambia el timeout."""
    old, new = before.timed_out_until, after.timed_out_until
    if old == new:
        return None
    event_time = _now()

    if new is not None and new > event_time:                       # aplicado o cambiado
        lk = await audit_lookup(
            guild, "member_update",
            lambda e: _target_id(e) == after.id and -5 <= _age(e, event_time) <= RECENT
            and _is_apply(e, new), delays=delays)
        started = lk.entry.created_at if lk.entry is not None else event_time
        duration = snap_duration((new - started).total_seconds())
        return await record(
            bot, guild, "timeout", after, lk.entry,
            reason=lk.entry.reason if lk.entry is not None else None,
            same_actions=("timeout",), duration=duration or None,
            ends_at=int(new.timestamp()), audit_status=lk.status)

    if old is not None and new is None:                            # retirado
        if old <= event_time:                                      # ya habia caducado
            return Outcome("expired")
        lk = await audit_lookup(
            guild, "member_update",
            lambda e: _target_id(e) == after.id and -5 <= _age(e, event_time) <= RECENT
            and _is_removal(e), delays=delays)
        return await record(
            bot, guild, "untimeout", after, lk.entry,
            reason=lk.entry.reason if lk.entry is not None else None,
            same_actions=("untimeout",), audit_status=lk.status)
    return None


async def sweep_expired_timeouts(bot) -> int:
    """Cierra los timeouts cuyo tiempo ya paso. Discord no manda ningun evento
    cuando un timeout caduca, y no lo hizo ningun moderador: no se atribuye."""
    now = int(time.time())
    rows = await bot.db.fetchall(
        "SELECT guild_id, number, user_id, ends_at, target_name FROM cases "
        "WHERE action='timeout' AND status='active' AND ends_at IS NOT NULL AND ends_at<=? "
        "ORDER BY id LIMIT 100", (now,))
    for row in rows:
        await bot.db.execute(
            "UPDATE cases SET status='expired', resolved_at=? "
            "WHERE guild_id=? AND number=? AND status='active'",
            (row["ends_at"], row["guild_id"], row["number"]))
        guild = bot.get_guild(row["guild_id"])
        if guild is None:
            continue
        embed = embeds.base(f"{config.E_OK} Aislamiento expirado · Caso #{row['number']}",
                            color=config.COLOR_OK)
        embed.add_field(name="Usuario", value=f"<@{row['user_id']}> (`{row['target_name'] or row['user_id']}`)",
                        inline=False)
        embed.add_field(name="Moderador", value="Ninguno: el aislamiento caduco por si solo", inline=False)
        embed.add_field(name="Termino", value=f"<t:{row['ends_at']}:F>", inline=False)
        await helpers.send_log(bot, guild, "moderacion", embed)
    return len(rows)


# ---------------------------------------------------------------------------
#  Voz
# ---------------------------------------------------------------------------
def claim(guild_id: int, kind: str, entries: list, event_time: datetime, *,
          member_id: int | None = None, channel_id: int | None = None):
    """Atribuye una salida/movimiento de voz a una entrada del audit log.

    Las entradas member_disconnect / member_move NO llevan al afectado: solo
    quien actuo y `extra.count`. Por eso se correlaciona por tiempo y contador:

      * una entrada recien creada (<= VOICE_NEW_WINDOW s) que aun no se haya
        usado vale para este evento;
      * una ya usada vale solo si su `count` es mayor que las veces usadas (Discord
        agrupa varias desconexiones seguidas en una entrada) y es reciente;
      * nunca se atribuyen mas eventos que `count`.
    Sincrono a proposito: comprobar y consumir ocurre sin `await` en medio, asi
    dos salidas simultaneas no pueden quedarse con la misma desconexion.
    """
    used = _used.setdefault((guild_id, kind), {})
    now_ts = time.time()
    for key in [k for k, (_, ts) in used.items() if now_ts - ts > 3600]:
        del used[key]                                 # la memoria no crece sin limite
    for entry in entries:
        actor = getattr(entry, "user", None)
        if actor is not None and member_id is not None and actor.id == member_id:
            continue                                # se desconecto el mismo: no es un moderador
        extra = getattr(entry, "extra", None)
        count = int(getattr(extra, "count", 1) or 1)
        if kind == "member_move" and channel_id is not None:
            dest = getattr(extra, "channel", None)
            if getattr(dest, "id", dest) != channel_id:
                continue
        already = used.get(entry.id, (0, 0.0))[0]
        if already >= count:
            continue
        age = _age(entry, event_time)
        limit = VOICE_BATCH_WINDOW if already else VOICE_NEW_WINDOW
        if not (-20 <= age <= limit):
            continue
        used[entry.id] = (already + 1, now_ts)
        return entry
    return None


async def _voice_entries(guild: discord.Guild, kind: str, limit: int = 10) -> list | None:
    try:
        return [e async for e in guild.audit_logs(limit=limit, action=_action(kind))]
    except discord.Forbidden:
        return None
    except discord.HTTPException:
        return []


@dataclass
class VoiceOutcome:
    """Clasificacion de un cambio de canal de voz.

    kind: 'join' | 'leave' | 'move' | 'forced_disconnect' | 'moved_by_moderator'
          | 'ignore'. En 'leave' y 'move' sin moderador, `audit_status` dice si
          se pudo comprobar ('not_found') o no ('no_permission').
    """
    kind: str
    actor: object | None = None
    reason: str | None = None
    case_number: int | None = None
    audit_status: str = "not_found"
    channel: object | None = None


async def handle_voice(bot, guild: discord.Guild, member, before, after, *,
                       delays=None) -> VoiceOutcome:
    """`on_voice_state_update`: separa salida voluntaria, desconexion forzada,
    movimiento propio y movimiento hecho por un moderador."""
    b, a = before.channel, after.channel
    if b is None and a is not None:
        return VoiceOutcome("join", channel=a)
    if b is None or b == a:
        return VoiceOutcome("ignore")

    event_time = _now()
    me = getattr(guild, "me", None)
    if me is None or not me.guild_permissions.view_audit_log:
        return VoiceOutcome("leave" if a is None else "move", audit_status="no_permission",
                            channel=b)
    kind = "member_disconnect" if a is None else "member_move"
    entry = None
    for delay in (AUDIT_DELAYS if delays is None else delays):
        if delay:
            await asyncio.sleep(delay)
        entries = await _voice_entries(guild, kind)
        if entries is None:
            return VoiceOutcome("leave" if a is None else "move", audit_status="no_permission",
                                channel=b)
        entry = claim(guild.id, kind, entries, event_time, member_id=member.id,
                      channel_id=a.id if a is not None else None)
        if entry is not None:
            break

    if entry is None:
        return VoiceOutcome("leave" if a is None else "move", audit_status="not_found", channel=b)
    actor = getattr(entry, "user", None)
    if a is not None:
        return VoiceOutcome("moved_by_moderator", actor=actor, reason=entry.reason, channel=b)
    out = await record(bot, guild, "voice_disconnect", member, entry, reason=entry.reason,
                       same_actions=("voice_disconnect",), channel=b)
    return VoiceOutcome("forced_disconnect", actor=actor, reason=entry.reason,
                        case_number=out.case_number, channel=b)


def actor_text(out) -> str:
    """Quien hizo la accion, para mostrarlo: el autor del audit log, el moderador
    del caso de Zyn Bot, o 'Unknown / unavailable'. Nunca se inventa."""
    if getattr(out, "actor", None) is not None:
        return helpers.fmt_actor(out.actor)
    case = getattr(out, "case", None)
    if case and case.get("moderator_id"):
        return f"<@{case['moderator_id']}> (`{case.get('moderator_name') or case['moderator_id']}` · `{case['moderator_id']}`)"
    return helpers.UNKNOWN_ACTOR


async def same_destination(bot, guild: discord.Guild, category_a: str, category_b: str) -> bool:
    """True si dos categorias de log acaban en el mismo canal (para no publicar
    dos embeds casi iguales en el mismo sitio)."""
    channels = await bot.db.get_log_channels(guild.id)
    a = helpers.log_channel_candidates(channels, category_a)
    b = helpers.log_channel_candidates(channels, category_b)
    return bool(a) and bool(b) and a[0] == b[0]


async def has_own_log_channel(bot, guild_id: int, category: str) -> bool:
    """True si la categoria tiene su propio canal (no hereda el de la categoria padre)."""
    channels = await bot.db.get_log_channels(guild_id)
    return bool(channels.get(category))

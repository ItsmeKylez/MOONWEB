"""Acciones de moderacion reversibles compartidas por los comandos y el panel web.

Un solo sitio (`revoke_ban` / `revoke_timeout`) hace el desbaneo y el retirar
aislamiento, tanto si los pide `/unban` `/untimeout` como el boton del panel
web. Asi la logica (permisos, jerarquia, caso, estado) no se duplica.

Tambien contiene las consultas de la pagina "Cases" del panel (filtros,
busqueda, estado efectivo) para que se puedan probar sin aiohttp.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone

import discord

from . import helpers, modlog

log = logging.getLogger("bot.modactions")

# Accion del caso -> accion de reversion que ofrece el panel.
REVERT_FOR = {"ban": "unban", "tempban": "unban", "timeout": "untimeout"}
FILTER_ACTIONS = ("ban", "tempban", "softban", "unban", "kick", "timeout", "untimeout",
                  "warn", "unwarn", "quarantine", "strip", "purge", "voice_disconnect")
STATUSES = ("active", "expired", "reverted", "ended")
PAGE_SIZE = 25
MAX_REASON = 500


# ---------------------------------------------------------------------------
#  Resultado de una accion
# ---------------------------------------------------------------------------
@dataclass
class Result:
    ok: bool
    code: str                 # 'ok' | 'not_active' | 'busy' | 'forbidden' | ...
    message: str
    http: int = 200
    case_number: int | None = None
    extra: dict = field(default_factory=dict)


# Codigo de rechazo -> estado HTTP (lo usa la capa web).
HTTP_FOR = {"ok": 200, "not_found": 404, "invalid": 400, "unsupported": 400,
            "denied": 403, "bot_perms": 403, "hierarchy": 403,
            "not_active": 409, "busy": 409, "not_in_server": 409,
            "discord_error": 502, "error": 500}

HIERARCHY_EN = {
    "self": "You can't remove your own punishment.",
    "owner": "You can't act on the server owner.",
    "bot": "That is the bot itself.",
    "actor_rank": "That member's highest role is equal to or above yours.",
    "bot_rank": "The bot's role is below that member's highest role. Move the bot role up in Server Settings → Roles.",
}


def _fail(code: str, message: str, **extra) -> Result:
    return Result(False, code, message, HTTP_FOR.get(code, 400), None, extra)


# Evita que dos pulsaciones (o dos pestañas) hagan la misma accion a la vez.
_inflight: set[tuple[int, int, str]] = set()


def _audit_reason(moderator, reason: str | None, source: str) -> str:
    who = f"{moderator} ({moderator.id})"
    prefix = f"Panel web: {who}" if source == "dashboard" else str(moderator)
    return f"{prefix} · {reason or 'sin motivo'}"[:512]


def clean_reason(value) -> tuple[str | None, str | None]:
    """(motivo, error). Acepta None / texto; recorta y limita a 500 caracteres."""
    if value is None:
        return None, None
    if not isinstance(value, str):
        return None, "The reason must be text."
    value = value.strip()
    if len(value) > MAX_REASON:
        return None, f"The reason can't be longer than {MAX_REASON} characters."
    return (value or None), None


async def _resolve_user(bot, user_id: int):
    user = bot.get_user(user_id)
    if user is None:
        try:
            user = await bot.fetch_user(user_id)
        except discord.HTTPException:
            user = None
    return user


# ---------------------------------------------------------------------------
#  Reversiones
# ---------------------------------------------------------------------------
async def revoke_ban(bot, guild: discord.Guild, user_id: int,
                     moderator: discord.abc.User, reason: str | None = None, *,
                     source: str = "bot") -> Result:
    """Desbanea en Discord, limpia la tabla de bans temporales y crea el caso `unban`."""
    key = (guild.id, user_id, "ban")
    if key in _inflight:
        return _fail("busy", "That unban is already being processed.")
    _inflight.add(key)
    try:
        if not guild.me.guild_permissions.ban_members:
            return _fail("bot_perms", "The bot is missing the Ban Members permission.")
        try:
            await guild.unban(discord.Object(id=user_id),
                              reason=_audit_reason(moderator, reason, source))
        except discord.NotFound:
            # Ya no estaba baneado: dejamos el historial coherente.
            await modlog.mark_resolved(bot, guild.id, user_id, ("ban", "tempban"), "ended")
            await bot.db.execute(
                "DELETE FROM temp_actions WHERE guild_id=? AND user_id=? AND action='ban'",
                (guild.id, user_id))
            return _fail("not_active", "That user is not banned any more (already unbanned).")
        except discord.Forbidden:
            return _fail("bot_perms", "Discord refused the unban: the bot lacks permission.")
        except discord.HTTPException as exc:
            log.warning("unban fallo en %s/%s: %s", guild.id, user_id, exc)
            return _fail("discord_error", f"Discord returned an error: {exc}")

        await bot.db.execute(
            "DELETE FROM temp_actions WHERE guild_id=? AND user_id=? AND action='ban'",
            (guild.id, user_id))
        target = await _resolve_user(bot, user_id) or discord.Object(id=user_id)
        number = await _case(bot, guild, "unban", target, moderator, reason, source,
                             notify=False)
        return Result(True, "ok", "User unbanned.", 200, number)
    finally:
        _inflight.discard(key)


async def revoke_timeout(bot, guild: discord.Guild, member: discord.Member,
                         moderator: discord.abc.User, reason: str | None = None, *,
                         source: str = "bot", check_hierarchy: bool = False,
                         notify: bool = True) -> Result:
    """Quita el aislamiento en Discord y crea el caso `untimeout`."""
    key = (guild.id, member.id, "timeout")
    if key in _inflight:
        return _fail("busy", "That timeout removal is already being processed.")
    _inflight.add(key)
    try:
        now = datetime.now(timezone.utc)
        until = member.timed_out_until
        if until is None or until <= now:
            await modlog.mark_resolved(bot, guild.id, member.id, ("timeout",), "ended")
            return _fail("not_active", "That member is not timed out any more.")
        if not guild.me.guild_permissions.moderate_members:
            return _fail("bot_perms", "The bot is missing the Timeout Members permission.")
        if check_hierarchy and isinstance(moderator, discord.Member):
            problem = helpers.hierarchy_problem(guild, moderator, member)
            if problem:
                return _fail("hierarchy", HIERARCHY_EN[problem])
        try:
            await member.timeout(None, reason=_audit_reason(moderator, reason, source))
        except discord.Forbidden:
            return _fail("bot_perms", "Discord refused the change: the bot's role is too low or it lacks permission.")
        except discord.HTTPException as exc:
            log.warning("untimeout fallo en %s/%s: %s", guild.id, member.id, exc)
            return _fail("discord_error", f"Discord returned an error: {exc}")
        number = await _case(bot, guild, "untimeout", member, moderator, reason, source,
                             notify=notify)
        return Result(True, "ok", "Timeout removed.", 200, number)
    finally:
        _inflight.discard(key)


async def _case(bot, guild, action, target, moderator, reason, source, *, notify) -> int:
    return await modlog.create_case(bot, guild, action, target, moderator, reason,
                                    notify=notify, source=source)


# ---------------------------------------------------------------------------
#  Estado efectivo (lo que ve el panel)
# ---------------------------------------------------------------------------
def effective_status(row: dict, now: int, member=None) -> str | None:
    """Estado que se muestra para un caso.

    Solo bans y timeouts tienen estado. Un timeout vivo cuyo `ends_at` ya paso
    se muestra como 'expired' aunque el barrido aun no lo haya cerrado; y si el
    miembro esta en la cache y ya no tiene timeout, 'ended'.
    """
    action, status = row.get("action"), row.get("status")
    if action not in modlog.STATEFUL:
        return None
    if status is None:
        status = "active"
    if status == "active":
        ends = row.get("ends_at")
        if ends and ends <= now:
            return "expired"
        if action == "timeout" and member is not None:
            until = getattr(member, "timed_out_until", None)
            if until is None or until.timestamp() <= now:
                return "ended"
    return status


def quick_action(row: dict, status: str | None) -> str | None:
    """Boton que corresponde a un caso: solo si la sancion sigue activa."""
    if status == "active":
        return REVERT_FOR.get(row.get("action"))
    return None


# ---------------------------------------------------------------------------
#  Consulta de la pagina Cases
# ---------------------------------------------------------------------------
def _like(text: str) -> str:
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def build_filters(guild_id: int, *, user_id=None, moderator_id=None, unknown_moderator=False,
                  action=None, status=None, since=None, until=None, text=None,
                  name_ids=(), member_text=None, member_ids=(), now=None) -> tuple[str, list]:
    """WHERE + parametros para la lista de casos. Todo parametrizado."""
    now = int(now if now is not None else time.time())
    where, params = ["guild_id=?"], [guild_id]
    if user_id is not None:
        where.append("user_id=?"); params.append(user_id)
    if unknown_moderator:
        where.append("moderator_id=0")
    elif moderator_id is not None:
        where.append("moderator_id=?"); params.append(moderator_id)
    if action:
        where.append("action=?"); params.append(action)
    if status == "active":
        where.append("status='active' AND (ends_at IS NULL OR ends_at>?)"); params.append(now)
    elif status == "expired":
        where.append("(status='expired' OR (status='active' AND ends_at IS NOT NULL AND ends_at<=?))")
        params.append(now)
    elif status in ("reverted", "ended"):
        where.append("status=?"); params.append(status)
    if since is not None:
        where.append("created_at>=?"); params.append(since)
    if until is not None:
        where.append("created_at<?"); params.append(until)
    if text:
        text = text.strip()[:100]
        ors = ["reason LIKE ? ESCAPE '\\'", "target_name LIKE ? ESCAPE '\\'",
               "moderator_name LIKE ? ESCAPE '\\'", "channel_name LIKE ? ESCAPE '\\'"]
        params += [_like(text)] * 4
        if text.isdigit() and len(text) <= 19:
            n = int(text)
            ors += ["number=?", "user_id=?", "moderator_id=?"]
            params += [n, n, n]
        ids = [int(i) for i in list(name_ids)[:50]]
        if ids:
            marks = ",".join("?" * len(ids))
            ors += [f"user_id IN ({marks})", f"moderator_id IN ({marks})"]
            params += ids + ids
        where.append("(" + " OR ".join(ors) + ")")
    if member_text:
        member_text = member_text.strip()[:100]
        ors, extra = ["target_name LIKE ? ESCAPE '\\'"], [_like(member_text)]
        ids = [int(i) for i in list(member_ids)[:50]]
        if ids:
            ors.append(f"user_id IN ({','.join('?' * len(ids))})")
            extra += ids
        where.append("(" + " OR ".join(ors) + ")")
        params += extra
    return " AND ".join(where), params


async def list_cases(db, guild_id: int, page: int = 1, size: int = PAGE_SIZE,
                     **filters) -> tuple[list[dict], int]:
    clause, params = build_filters(guild_id, **filters)
    total = await db.fetchval(f"SELECT COUNT(*) FROM cases WHERE {clause}", params, 0)
    rows = await db.fetchall(
        f"SELECT number, action, user_id, moderator_id, reason, duration, created_at, "
        f"source, status, ends_at, resolved_at, resolved_by_case, target_name, "
        f"moderator_name, channel_id, channel_name, voided_at FROM cases WHERE {clause} "
        f"ORDER BY id DESC LIMIT ? OFFSET ?", (*params, size, (max(1, page) - 1) * size))
    return rows, total


# ---------------------------------------------------------------------------
#  Accion desde el panel web
# ---------------------------------------------------------------------------
async def _log_web_action(bot, guild_id, actor_id, actor_name, action, target_id,
                          case_number, result: Result) -> None:
    detail = result.message if not result.ok else None
    try:
        await bot.db.execute(
            "INSERT INTO web_actions (guild_id, actor_id, actor_name, action, target_id, "
            "case_number, new_case, result, detail, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (guild_id, actor_id, (actor_name or "")[:100], action, target_id, case_number,
             result.case_number, result.code, detail, int(time.time())))
    except Exception:                                    # nunca romper la accion por el registro
        log.exception("No se pudo guardar web_actions")
    log.info("web action %s by %s (%s) on case #%s in %s -> %s", action, actor_name, actor_id,
             case_number, guild_id, result.code)


async def resolve_actor(bot, guild: discord.Guild, user_id: int):
    """(actor, error). Vuelve a comprobar permisos con datos frescos de Discord."""
    member = guild.get_member(user_id)
    if member is None:
        try:
            member = await guild.fetch_member(user_id)
        except discord.HTTPException:
            member = None
    if member is not None:
        if await helpers.is_admin(bot, member):
            return member, None
        return None, "You don't have permission to do that in this server."
    # El dueño del bot puede usar el panel aunque no este en el servidor.
    if bot.owner_id and user_id == bot.owner_id:
        user = await _resolve_user(bot, user_id)
        if user is not None:
            return user, None
    return None, "You don't have permission to do that in this server."


async def revoke_from_dashboard(bot, guild: discord.Guild, case_number: int,
                                actor_id: int, actor_name: str,
                                reason_raw=None) -> Result:
    """Deshace desde el panel la sancion de un caso (unban / quitar timeout).

    El objetivo se saca SIEMPRE del caso guardado en la base de datos, nunca
    de lo que mande el navegador. Todo intento queda en `web_actions`.
    """
    reason, problem = clean_reason(reason_raw)
    if problem:
        return _fail("invalid", problem)
    case = await bot.db.fetchone(
        "SELECT * FROM cases WHERE guild_id=? AND number=?", (guild.id, case_number))
    if case is None:
        return _fail("not_found", "That case doesn't exist in this server.")
    revert = REVERT_FOR.get(case["action"])
    kind = revert or "none"

    async def done(res: Result) -> Result:
        await _log_web_action(bot, guild.id, actor_id, actor_name, kind, case["user_id"],
                              case_number, res)
        return res

    actor, err = await resolve_actor(bot, guild, actor_id)
    if actor is None:
        return await done(_fail("denied", err))
    if revert is None:
        why = ("A kick can't be undone: the member can rejoin with a new invite."
               if case["action"] == "kick" else "That kind of case has nothing to undo.")
        return await done(_fail("unsupported", why))

    member = guild.get_member(case["user_id"]) if revert == "untimeout" else None
    status = effective_status(case, int(time.time()), member)
    if quick_action(case, status) is None:
        # Si la base de datos creia que seguia activa pero ya no lo esta, se
        # limpia el estado para que el panel deje de ofrecer el boton.
        if status in ("expired", "ended") and case["status"] in (None, "active"):
            await modlog.mark_resolved(bot, guild.id, case["user_id"],
                                       (case["action"],), status)
        return await done(_fail("not_active", f"That punishment is no longer active ({status or 'n/a'})."))

    if revert == "unban":
        res = await revoke_ban(bot, guild, case["user_id"], actor, reason, source="dashboard")
    else:
        if member is None:
            try:
                member = await guild.fetch_member(case["user_id"])
            except discord.NotFound:
                await modlog.mark_resolved(bot, guild.id, case["user_id"], ("timeout",), "ended")
                return await done(_fail("not_in_server", "That member is no longer in the server, so there is no timeout to remove."))
            except discord.HTTPException as exc:
                return await done(_fail("discord_error", f"Discord returned an error: {exc}"))
        res = await revoke_timeout(bot, guild, member, actor, reason, source="dashboard",
                                   check_hierarchy=isinstance(actor, discord.Member))
    return await done(res)

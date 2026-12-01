"""Delete / purge logged messages with evidence preserved first (Moderation V2, Phase 4).

Flow: resolve the selection from the message log (never from the browser's word) -> plan (dry run, no writes) ->
execute: re-resolve, check the stale-preview count, PRESERVE the text, delete in Discord, mark rows, audit.
Only messages the bot has in its log can be selected. Per-message verdicts are returned; nothing is claimed done
unless Discord accepted it. Hierarchy between staff and authors is NOT applied (Discord's Manage Messages doesn't
either); the dashboard tier (`messages.delete`) is the gate.
"""
from __future__ import annotations

import logging

import discord

from utils import modauditlog, msglog

log = logging.getLogger("bot.msgmanage")


def _channel(guild, channel_id: int):
    getter = getattr(guild, "get_channel_or_thread", None) or guild.get_channel
    return getter(channel_id)


def judge(guild, row: dict) -> str | None:
    """Why this message can't be deleted by the bot, or None if it can."""
    ch = _channel(guild, row["channel_id"])
    if ch is None:
        return "The channel no longer exists or the bot can't see it."
    me = getattr(guild, "me", None)
    if me is None:
        return "The bot's member could not be found."
    perms = ch.permissions_for(me)
    if not getattr(perms, "view_channel", False):
        return f"The bot can't see #{getattr(ch, 'name', '?')}."
    if not (getattr(perms, "manage_messages", False) or getattr(perms, "administrator", False)):
        return f"The bot lacks Manage Messages in #{getattr(ch, 'name', '?')}."
    return None


async def build_plan(bot, guild, *, ids=None, flt=None) -> dict:
    rows, truncated = await msglog.resolve_selection(bot.db, guild.id, ids=ids, flt=flt)
    deletable, skipped, chans, users = [], [], {}, {}
    for r in rows:
        why = judge(guild, r)
        c = chans.setdefault(r["channel_id"], {"id": str(r["channel_id"]), "name": None, "count": 0, "problem": why})
        ch = _channel(guild, r["channel_id"])
        c["name"] = getattr(ch, "name", None)
        c["count"] += 1
        users[r["user_id"]] = users.get(r["user_id"], 0) + 1
        (skipped if why else deletable).append((r, why))
    return {"rows": rows, "truncated": truncated, "count": len(rows), "deletable": [r for r, _ in deletable],
            "skipped": [{"message_id": str(r["message_id"]), "reason": w} for r, w in skipped],
            "channels": list(chans.values()), "user_ids": list(users), "by_user": {str(k): v for k, v in users.items()}}


def plan_out(plan: dict) -> dict:
    return {"count": plan["count"], "deletable": len(plan["deletable"]), "truncated": plan["truncated"],
            "limit": msglog.MAX_SELECTION, "skipped": plan["skipped"][:20], "skipped_count": len(plan["skipped"]),
            "channels": plan["channels"], "by_user": plan["by_user"],
            "sample": [msglog.shape(r) for r in plan["rows"][:5]]}


async def execute(bot, guild, actor_id: int, actor_name: str | None, *, ids=None, flt=None, reason: str,
                  case_number: int | None, confirm_count: int | None) -> dict:
    """Returns {code, ...}. code: ok | partial | nothing | stale."""
    plan = await build_plan(bot, guild, ids=ids, flt=flt)
    if not plan["count"]:
        return {"code": "nothing", "message": "No recorded messages match (already deleted, expired, or not in the log)."}
    if confirm_count != plan["count"]:
        return {"code": "stale", "message": f"The selection changed ({plan['count']} messages now, you confirmed {confirm_count}). Preview again.",
                "count": plan["count"]}
    todo = plan["deletable"]
    results = {str(r["message_id"]): "skipped" for r in plan["rows"]}
    why_skipped = {s["message_id"]: s["reason"] for s in plan["skipped"]}
    if not todo:
        return {"code": "nothing", "message": "None of these messages can be deleted by the bot.", "skipped": plan["skipped"][:20]}

    # 1) evidence first: the text must survive even if Discord or the retention job removes the original
    await msglog.preserve(bot.db, guild.id, [r["message_id"] for r in todo], actor_id, case_number, reason)

    # 2) delete in Discord, one by one (per-message verdicts; discord.py handles rate limits)
    gone = []
    for r in todo:
        key = str(r["message_id"])
        ch = _channel(guild, r["channel_id"])
        try:
            await ch.get_partial_message(r["message_id"]).delete()
            results[key] = "deleted"; gone.append(r["message_id"])
        except discord.NotFound:
            results[key] = "already_gone"; gone.append(r["message_id"])
        except discord.Forbidden:
            results[key] = "forbidden"
        except discord.HTTPException:
            log.exception("delete failed for %s", key)
            results[key] = "failed"
    await msglog.mark_deleted(bot.db, guild.id, gone, by=actor_id)

    deleted = sum(1 for v in results.values() if v == "deleted")
    already = sum(1 for v in results.values() if v == "already_gone")
    failed = sum(1 for v in results.values() if v in ("forbidden", "failed"))
    skipped = sum(1 for v in results.values() if v == "skipped")

    # 3) audit (append-only)
    same = {r["user_id"] for r in todo}
    try:
        await modauditlog.record(
            bot.db, guild.id, actor_id, "message_delete" if len(todo) == 1 else "bulk_delete", actor_name=actor_name,
            target_id=next(iter(same)) if len(same) == 1 else None, case_number=case_number, reason=reason,
            new={"deleted": deleted, "already_gone": already, "failed": failed, "skipped": skipped,
                 "channels": [c["id"] for c in plan["channels"]][:20], "message_ids": [str(r["message_id"]) for r in todo][:50],
                 "preserved": True})
    except Exception:
        log.exception("audit write failed")
    code = "ok" if not failed and not skipped else "partial"
    parts = [f"{deleted} deleted"] + ([f"{already} already gone"] if already else []) + \
            ([f"{failed} failed"] if failed else []) + ([f"{skipped} skipped"] if skipped else [])
    return {"code": code, "message": ", ".join(parts) + ". The text of the deleted messages was saved as evidence.",
            "deleted": deleted, "already_gone": already, "failed": failed, "skipped": skipped,
            "results": results, "skipped_reasons": why_skipped if why_skipped else None,
            "truncated": plan["truncated"]}

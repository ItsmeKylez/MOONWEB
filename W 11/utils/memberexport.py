"""CSV export of read-only member lists (Feature 4, stage 4D-b).

Only lists made of MEMBER STATE (who is in the server now) can be exported; lists built from cases, invites or leave records cannot.
Bots are never exported. Only whitelisted columns leave the server: no cases, notes, invites or message data.
Discord names are chosen by strangers, so every text cell goes through a spreadsheet formula-injection guard.
"""
from __future__ import annotations

import csv
import io
from datetime import datetime, timezone

from . import memberintel

EXPORT_FILTERS = ("in_server", "recent", "new_accounts", "no_roles", "no_avatar", "unverified")
EXPORT_MAX = 20000
COLUMNS = ("user_id", "username", "display_name", "joined_at", "account_created", "roles", "default_avatar", "verified")
DAY = 86400


def _safe_cell(v):
    """A text that starts with = + - @ (or a tab / CR) would be run as a formula by a spreadsheet: show it literally."""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


def _iso(ts) -> str:
    try:
        return datetime.fromtimestamp(int(ts), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if ts else ""
    except Exception:
        return ""


def _joined(m) -> int | None:
    try:
        dt = getattr(m, "joined_at", None)
        return int(dt.timestamp()) if dt else None
    except Exception:
        return None


def select(guild, flt: str, now: int, verify_role_id: int | None) -> list:
    """Members (never bots) of the server NOW that belong to the list `flt`. Newest join first, unknown join date last."""
    out = []
    for m in guild.members:
        if getattr(m, "bot", False):
            continue
        roles = [r for r in getattr(m, "roles", []) if not r.is_default()]
        if flt == "recent":
            j = _joined(m)
            if j is None or j < now - memberintel.RECENT_DAYS * DAY:
                continue
        elif flt == "new_accounts":
            if memberintel.account_created(m.id) < now - memberintel.NEW_ACCOUNT_DAYS * DAY:
                continue
        elif flt == "no_roles":
            if roles:
                continue
        elif flt == "no_avatar":
            if getattr(m, "avatar", None) is not None:
                continue
        elif flt == "unverified":
            if verify_role_id in [r.id for r in roles]:
                continue
        out.append(m)
    out.sort(key=lambda m: (_joined(m) is None, -(_joined(m) or 0), m.id))
    return out


def build_csv(guild, members: list, verify_role_id: int | None) -> str:
    """UTF-8 text with a BOM so Excel reads accents correctly. Capped at EXPORT_MAX rows."""
    buf = io.StringIO()
    buf.write("﻿")
    w = csv.writer(buf)
    w.writerow(COLUMNS)
    for m in members[:EXPORT_MAX]:
        roles = [r for r in getattr(m, "roles", []) if not r.is_default()]
        verified = "" if verify_role_id is None else ("yes" if verify_role_id in [r.id for r in roles] else "no")
        w.writerow([_safe_cell(x) for x in (
            str(m.id), getattr(m, "name", "") or "", getattr(m, "display_name", "") or "", _iso(_joined(m)), _iso(memberintel.account_created(m.id)),
            " | ".join(r.name for r in roles), "yes" if getattr(m, "avatar", None) is None else "no", verified)])
    return buf.getvalue()

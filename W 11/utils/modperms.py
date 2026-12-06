"""Staff permission tiers for Moderation V2 (Phase 1).

Tiers (low -> high): readonly < trial < moderator < senior < admin < owner.
  * owner / admin are NOT configurable: they come from Discord (server owner or bot owner = owner;
    Discord Administrator or the configured admin role = admin), the same rule the dashboard
    already used (`helpers.is_admin`).
  * senior / moderator / trial / readonly are assigned to Discord roles in `mod_perms`.
    As a fallback only, the existing `staff_role` setting counts as "moderator" when that role has no
    explicit mapping.
Every capability has a default minimum tier (`CAPS`); a server can change it
(`mod_perm_overrides`). The pure functions here have no Discord dependency so they are easy to test.
The web layer calls `require()` on every sensitive endpoint: the browser is never trusted.
"""
from __future__ import annotations

TIERS = ("readonly", "trial", "moderator", "senior", "admin", "owner")
RANK = {t: i for i, t in enumerate(TIERS)}
ASSIGNABLE = ("senior", "moderator", "trial", "readonly")
TIER_LABELS = {"readonly": "Read-only staff", "trial": "Trial moderator", "moderator": "Moderator",
               "senior": "Senior moderator", "admin": "Administrator", "owner": "Server owner"}

# capability -> (default minimum tier, label)
CAPS: dict[str, tuple[str, str]] = {
    "overview.view":     ("readonly",  "See the moderation overview"),
    "members.view":      ("readonly",  "Investigate members"),
    "activity.view":     ("readonly",  "See the Server Activity Feed"),
    "cases.view":        ("readonly",  "View cases"),
    "cases.edit":        ("senior",    "Edit cases, add evidence and case notes"),
    "cases.export":      ("senior",    "Export cases to CSV / JSON"),
    "cases.void":        ("admin",     "Void and restore cases"),
    "evidence.view":     ("trial",     "View evidence"),
    "actions.low":       ("trial",     "Warn, timeout, nickname reset, voice actions"),
    "actions.high":      ("senior",    "Kick, ban, softban, quarantine, role removal, bulk actions"),
    "warnings.remove":   ("moderator", "Remove a warning from a member's record"),
    "escalation.manage": ("admin",     "Change automatic escalation and warning expiry"),
    "notes.view":        ("trial",     "Read staff notes"),
    "notes.write":       ("moderator", "Write staff notes"),
    "notes.manage":      ("senior",    "Edit or delete staff notes written by other people"),
    "messages.view":     ("trial",     "Search recorded messages"),
    "messages.delete":   ("moderator", "Delete / purge messages"),
    "messages.preserve": ("trial",     "Save recorded messages as evidence"),
    "messages.settings": ("admin",     "Turn the message log on or off and set how long it keeps messages"),
    "reports.view":      ("trial",     "View reports"),
    "reports.handle":    ("moderator", "Assign and resolve reports"),
    "appeals.view":      ("trial",     "View appeals"),
    "appeals.decide":    ("senior",    "Accept or reject appeals"),
    "audit.view":        ("senior",    "Read the moderator audit log"),
    "automod.manage":    ("admin",     "Change AutoMod rules"),
    "lockdown.use":      ("senior",    "Lockdown / unlock channels and the server, change slowmode"),
    "raid.manage":       ("admin",     "Change the new-member restriction"),
    "permissions.manage": ("admin",    "Change staff tiers and capability levels"),
    "members.export":    ("admin",     "Download member lists as CSV"),
    "members.import":    ("admin",     "Import old join history from a join-log channel"),
    "requests.handle":   ("moderator", "Answer member requests from the Self-Service panel"),
    "announcements.view":     ("moderator", "See announcements and drafts"),
    "announcements.manage":   ("senior",    "Write, edit, schedule, send and delete announcements"),
    "announcements.everyone": ("admin",     "Use @everyone / @here in an announcement"),
    "panels.view":            ("moderator", "See the Self-Service role panels"),
    "panels.manage":          ("admin",     "Create, edit, publish and delete Self-Service role panels"),
    "roles.view":             ("moderator", "See the role overview and role risk audit"),
    "onboarding.view":        ("moderator", "See the onboarding roles (join, verification)"),
    "onboarding.manage":      ("admin",     "Change the onboarding roles (join, after verification)"),
    "automations.view":       ("moderator", "See automation rules and their run history"),
    "automations.manage":     ("admin",     "Create, edit, turn on/off and delete automation rules"),
}
# These can never be lowered below admin, whatever an override says.
LOCKED_CAPS = {"permissions.manage", "automod.manage", "escalation.manage", "messages.settings", "members.import", "members.export", "raid.manage", "announcements.everyone", "panels.manage", "onboarding.manage", "automations.manage"}


def valid_tier(t) -> bool:
    return t in RANK


def max_tier(tiers) -> str | None:
    best = None
    for t in tiers:
        if t in RANK and (best is None or RANK[t] > RANK[best]):
            best = t
    return best


def min_tier_for(cap: str, overrides: dict[str, str] | None = None) -> str:
    if cap not in CAPS:
        raise KeyError(cap)
    default = CAPS[cap][0]
    if cap in LOCKED_CAPS:
        return default
    o = (overrides or {}).get(cap)
    return o if o in RANK else default


def allowed(tier: str | None, cap: str, overrides: dict[str, str] | None = None) -> bool:
    """Unknown tier or unknown capability = denied."""
    if tier not in RANK or cap not in CAPS:
        return False
    return RANK[tier] >= RANK[min_tier_for(cap, overrides)]


def capabilities(tier: str | None, overrides: dict[str, str] | None = None) -> list[str]:
    return [c for c in CAPS if allowed(tier, c, overrides)]


# --- database helpers ---------------------------------------------------------
async def get_role_map(db, guild_id: int) -> dict[int, str]:
    rows = await db.fetchall("SELECT role_id, tier FROM mod_perms WHERE guild_id=?", (guild_id,))
    return {r["role_id"]: r["tier"] for r in rows if r["tier"] in ASSIGNABLE}


async def get_overrides(db, guild_id: int) -> dict[str, str]:
    rows = await db.fetchall("SELECT cap, min_tier FROM mod_perm_overrides WHERE guild_id=?", (guild_id,))
    return {r["cap"]: r["min_tier"] for r in rows if r["cap"] in CAPS and r["min_tier"] in RANK}


async def tier_for(bot, member, *, user_id: int | None = None) -> str | None:
    """Tier of a guild member (None = no staff access). `member` may be None for the bot owner."""
    uid = user_id if user_id is not None else getattr(member, "id", None)
    if uid and getattr(bot, "owner_id", None) and uid == bot.owner_id:
        return "owner"
    if member is None:
        return None
    guild = member.guild
    if member.id == guild.owner_id:
        return "owner"
    from utils import helpers          # imported here: pure helpers above stay importable alone
    if await helpers.is_admin(bot, member):
        return "admin"
    role_ids = {r.id for r in member.roles}
    mapped = await get_role_map(bot.db, guild.id)
    tiers = [t for rid, t in mapped.items() if rid in role_ids]
    cfg = await bot.db.get("guild_config", guild.id)
    staff_role = cfg.get("staff_role")
    if staff_role and staff_role in role_ids and staff_role not in mapped:
        tiers.append("moderator")
    return max_tier(tiers)


async def set_role_map(db, guild_id: int, mapping: dict[int, str | None], by: int) -> None:
    """mapping: role_id -> tier, or None to remove that role's tier."""
    import time
    for rid, tier in mapping.items():
        if tier is None:
            await db.execute("DELETE FROM mod_perms WHERE guild_id=? AND role_id=?", (guild_id, rid))
        elif tier in ASSIGNABLE:
            await db.execute(
                "INSERT INTO mod_perms (guild_id, role_id, tier, set_by, set_at) VALUES (?,?,?,?,?) "
                "ON CONFLICT(guild_id, role_id) DO UPDATE SET tier=excluded.tier, set_by=excluded.set_by, "
                "set_at=excluded.set_at", (guild_id, rid, tier, by, int(time.time())))
        else:
            raise ValueError(f"bad tier {tier!r}")


async def set_override(db, guild_id: int, cap: str, tier: str | None) -> None:
    if cap not in CAPS or cap in LOCKED_CAPS:
        raise ValueError("capability can't be changed")
    if tier is None or tier == CAPS[cap][0]:
        await db.execute("DELETE FROM mod_perm_overrides WHERE guild_id=? AND cap=?", (guild_id, cap))
    elif tier in RANK and tier != "owner":
        await db.execute(
            "INSERT INTO mod_perm_overrides (guild_id, cap, min_tier) VALUES (?,?,?) "
            "ON CONFLICT(guild_id, cap) DO UPDATE SET min_tier=excluded.min_tier", (guild_id, cap, tier))
    else:
        raise ValueError(f"bad tier {tier!r}")

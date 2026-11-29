"""Constantes globales.

Everything "aesthetic" or a default value lives here, so you don't have to
hunt for it scattered across the cogs when you want to change a color or an
emoji.  Settings that change PER SERVER are not here: they live in the
database and are edited with /config from Discord.
"""

# --- Colors ----------------------------------------------------------------
COLOR_PRIMARY = 0x5865F2
COLOR_OK = 0x2ECC71
COLOR_WARN = 0xF1C40F
COLOR_ERROR = 0xE74C3C
COLOR_INFO = 0x3498DB
COLOR_MOD = 0xE67E22
COLOR_SECURITY = 0x992D22
COLOR_TICKET = 0x9B59B6
COLOR_MUTED = 0x2B2D31

# --- Emojis ----------------------------------------------------------------
E_OK = "✅"
E_ERROR = "❌"
E_WARN = "⚠️"
E_INFO = "ℹ️"
E_LOCK = "\U0001f512"
E_UNLOCK = "\U0001f513"
E_SHIELD = "\U0001f6e1️"
E_TICKET = "\U0001f3ab"
E_TRASH = "\U0001f5d1️"
E_HAMMER = "\U0001f528"
E_BOOT = "\U0001f462"
E_MUTE = "\U0001f507"
E_STAR = "⭐"
E_CLOCK = "⏰"
E_FIRE = "\U0001f525"
E_VOICE = "\U0001f50c"

# --- Log categories --------------------------------------------------------
# Internal key -> readable name.  Each category can have its own channel.
LOG_CATEGORIES = {
    "mensajes": "Message edits, deletions and purges",
    "miembros": "Joins, leaves, nicknames, roles and avatars",
    "servidor": "Channels, roles, emojis, webhooks and invites",
    "voz": "Voice channel activity",
    "moderacion": "Sanctions applied (cases)",
    "apelaciones": "Sanction appeals and their resolutions",
    "tickets": "Ticket opening and closing + transcripts",
    "seguridad": "Anti-nuke, anti-raid and anti-spam",
}

# Log subcategories (Stage 4B / Feature 02): key -> (parent category, description).
# A subcategory without its own channel uses its parent category's, so a
# server configured before this version keeps receiving everything where it always did.
LOG_SUBCATEGORIES = {
    "mensajes_borrados": ("mensajes", "Deleted messages and purges"),
    "mensajes_editados": ("mensajes", "Edited messages"),
    "entradas_salidas":  ("miembros", "Member joins and leaves"),
    "cambios_miembros":  ("miembros", "Nicknames, roles and avatars"),
    "canales":           ("servidor", "Channels and threads"),
    "roles":             ("servidor", "Roles created, edited and deleted"),
    "emojis_stickers":   ("servidor", "Emojis and stickers"),
    "invitaciones":      ("servidor", "Invites and webhooks"),
    "ajustes_servidor":  ("servidor", "Server settings, scheduled events and AutoMod rules"),
    "bans":              ("moderacion", "Native Discord bans and unbans"),
    "casos_gestion":     ("moderacion", "Case edits, warning expiry and escalations"),
    "antispam":          ("seguridad", "Anti-spam"),
    "antiraid":          ("seguridad", "Anti-raid"),
    "antinuke":          ("seguridad", "Anti-nuke"),
    "automod":           ("seguridad", "Discord AutoMod actions"),
}

# --- Ticket priorities -----------------------------------------------------
PRIORITIES = {
    "baja": ("\U0001f7e2", 0x2ECC71),
    "media": ("\U0001f7e1", 0xF1C40F),
    "alta": ("\U0001f7e0", 0xE67E22),
    "urgente": ("\U0001f534", 0xE74C3C),
}

# --- Permissions considered "dangerous" by anti-nuke -----------------------
DANGEROUS_PERMISSIONS = (
    "administrator",
    "manage_guild",
    "manage_roles",
    "manage_channels",
    "manage_webhooks",
    "ban_members",
    "kick_members",
    "mention_everyone",
    "manage_messages",
)

# --- Miscellaneous ---------------------------------------------------------
MAX_TRANSCRIPT_MESSAGES = 2000   # ceiling so we don't eat the memory
DB_BACKUP_KEEP = 14              # how many .db copies are kept
XP_COOLDOWN = 60                 # seconds between messages that give XP

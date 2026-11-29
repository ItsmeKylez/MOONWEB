"""Zyn Music - Stage 1: bot pool core (storage, secrets, per-server settings).

No Discord connections happen here (that is Stage 2). This module owns:
  * the registry of music bot identities (add / remove / enable / list / status),
  * secure token storage (encrypted at rest, never returned to callers by default),
  * connection / error history,
  * per-server music settings with validation (idle modes A-D),
  * a tiny event hook that the WebSocket monitor (Stage 5) will subscribe to.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import os
import re
import time
from typing import Any, Callable

try:  # declared in requirements.txt
    from cryptography.fernet import Fernet, InvalidToken
except ImportError:  # pragma: no cover
    Fernet = None
    InvalidToken = Exception

MODES = {
    "always": "A - Always connected",
    "always_autoplay": "B - Always connected + autoplay",
    "timeout": "C - Idle timeout",
    "automatic": "D - Automatic",
}
BOT_STATUSES = ("offline", "connecting", "online", "error")
MIN_TIMEOUT, MAX_TIMEOUT = 10, 86400
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.\-]{0,31}$")
TOKEN_RE = re.compile(r"^[A-Za-z0-9_\-]{2,}\.[A-Za-z0-9_\-]{4,}\.[A-Za-z0-9_\-]{20,}$")
DEFAULTS = {"idle_mode": "automatic", "always_on": 0, "autoplay": 0, "idle_timeout": 300,
            "default_volume": 50, "dj_role_id": 0, "preferred_bot_id": 0}


class SecretError(Exception):
    """MUSIC_SECRET_KEY missing / too short / cryptography not installed."""


class Vault:
    """Encrypts tokens (Fernet) and fingerprints them (keyed HMAC)."""

    def __init__(self, secret: str | None):
        secret = (secret or "").strip()
        if Fernet is None:
            raise SecretError("The 'cryptography' package is not installed.")
        if len(secret) < 16:
            raise SecretError("MUSIC_SECRET_KEY is missing or shorter than 16 characters.")
        master = hashlib.pbkdf2_hmac("sha256", secret.encode(), b"zyn-music-v1", 200_000, 64)
        self._fernet = Fernet(base64.urlsafe_b64encode(master[:32]))
        self._mac_key = master[32:]

    def encrypt(self, token: str) -> str:
        return self._fernet.encrypt(token.encode()).decode()

    def decrypt(self, blob: str) -> str:
        try:
            return self._fernet.decrypt(blob.encode()).decode()
        except InvalidToken as exc:
            raise SecretError("Cannot decrypt token: MUSIC_SECRET_KEY changed?") from exc

    def fingerprint(self, token: str) -> str:
        return hmac.new(self._mac_key, token.encode(), hashlib.sha256).hexdigest()


def parse_token(token: str) -> tuple[int | None, str | None]:
    """Format check only (we never call Discord here). Returns (bot_user_id, error)."""
    token = (token or "").strip()
    if not TOKEN_RE.match(token):
        return None, "That does not look like a Discord bot token."
    part = token.split(".")[0]
    try:
        uid = int(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)).decode())
    except (binascii.Error, ValueError, UnicodeDecodeError):
        return None, "That does not look like a Discord bot token."
    return uid, None


def invite_url(discord_id) -> str:
    """OAuth2 invite for a music bot (Connect + Speak + View Channel)."""
    return f"https://discord.com/oauth2/authorize?client_id={int(discord_id)}&scope=bot&permissions=3146752"


def _public(row: dict | None) -> dict | None:
    """Row -> dict that is safe to send to a browser (no token material at all)."""
    if not row:
        return None
    out = {k: v for k, v in row.items() if k not in ("token_enc", "token_hash", "token_hint")}
    out["token_masked"] = "\u2022" * 8 + (row.get("token_hint") or "")
    out["discord_id"] = str(row["discord_id"])  # ids travel as strings (JS precision)
    out["enabled"] = bool(row["enabled"])
    return out


class MusicPool:
    def __init__(self, db, secret: str | None = None, main_token: str | None = None,
                 max_active: int | None = None):
        self.db = db
        self._secret = secret if secret is not None else os.getenv("MUSIC_SECRET_KEY")
        self._vault: Vault | None = None
        self._main_hash_token = (main_token if main_token is not None
                                 else os.getenv("DISCORD_TOKEN") or "").strip()
        try:
            self.max_active = int(max_active if max_active is not None
                                  else os.getenv("MUSIC_MAX_ACTIVE_BOTS") or 5)
        except ValueError:
            self.max_active = 5
        self._listeners: list[Callable[[str, dict], Any]] = []

    # -- plumbing ------------------------------------------------------------
    @property
    def vault(self) -> Vault:
        if self._vault is None:
            self._vault = Vault(self._secret)  # raises SecretError with a clear message
        return self._vault

    def subscribe(self, callback: Callable[[str, dict], Any]) -> None:
        self._listeners.append(callback)

    def _emit(self, event: str, payload: dict) -> None:
        for cb in list(self._listeners):
            try:
                cb(event, payload)
            except Exception:  # a broken listener must never break the pool
                pass

    @staticmethod
    def invite_url(discord_id) -> str:
        return invite_url(discord_id)

    # -- bot registry --------------------------------------------------------
    async def add_bot(self, name: str, token: str, created_by: int = 0) -> tuple[dict | None, str | None]:
        name = (name or "").strip()
        if not NAME_RE.match(name):
            return None, "Name: 1-32 characters (letters, numbers, space, . _ -), must start with a letter or number."
        token = (token or "").strip()
        uid, err = parse_token(token)
        if err:
            return None, err
        try:
            vault = self.vault
        except SecretError as exc:
            return None, str(exc)
        if self._main_hash_token and hmac.compare_digest(token, self._main_hash_token):
            return None, "That is the main Zyn bot token. Every music bot needs its own Discord application."
        fp = vault.fingerprint(token)
        if await self.db.fetchone("SELECT 1 FROM music_bots WHERE token_hash=? OR discord_id=?", (fp, uid)):
            return None, "That bot identity is already in the pool. One token = one identity."
        if await self.db.fetchone("SELECT 1 FROM music_bots WHERE name=? COLLATE NOCASE", (name,)):
            return None, "A music bot with that name already exists."
        bot_id = await self.db.execute(
            "INSERT INTO music_bots (name, discord_id, token_enc, token_hash, token_hint, created_by, created_at)"
            " VALUES (?,?,?,?,?,?,?)",
            (name, uid, vault.encrypt(token), fp, token[-4:], int(created_by), int(time.time())))
        await self.record_event(bot_id, "added", f"by {created_by}")
        bot = await self.get_bot(bot_id)
        self._emit("bot_added", bot)
        return bot, None

    async def update_token(self, bot_id: int, token: str, by: int = 0) -> tuple[dict | None, str | None]:
        """Replace the token of an existing bot (e.g. after a reset). Must be the same identity."""
        row = await self.db.fetchone("SELECT * FROM music_bots WHERE id=?", (bot_id,))
        if not row:
            return None, "No such music bot."
        token = (token or "").strip()
        uid, err = parse_token(token)
        if err:
            return None, err
        try:
            vault = self.vault
        except SecretError as exc:
            return None, str(exc)
        if uid != row["discord_id"]:
            return None, "That token belongs to a different bot. Add it as a new bot instead."
        if self._main_hash_token and hmac.compare_digest(token, self._main_hash_token):
            return None, "That is the main Zyn bot token."
        await self.db.execute(
            "UPDATE music_bots SET token_enc=?, token_hash=?, token_hint=? WHERE id=?",
            (vault.encrypt(token), vault.fingerprint(token), token[-4:], bot_id))
        await self.record_event(bot_id, "token_updated", f"by {by}")
        bot = await self.get_bot(bot_id)
        self._emit("bot_updated", bot)
        return bot, None

    async def remove_bot(self, bot_id: int, force: bool = False, by: int = 0) -> str | None:
        row = await self.db.fetchone("SELECT * FROM music_bots WHERE id=?", (bot_id,))
        if not row:
            return "No such music bot."
        active = await self.db.fetchall(
            "SELECT id FROM music_sessions WHERE bot_id=? AND status='active'", (bot_id,))
        if active and not force:
            return "That bot is playing right now. End its session first or remove it with force."
        now = int(time.time())
        await self.db.execute(
            "UPDATE music_sessions SET status='ended', ended_at=? WHERE bot_id=? AND status='active'",
            (now, bot_id))
        await self.db.execute("DELETE FROM music_bot_events WHERE bot_id=?", (bot_id,))
        await self.db.execute("DELETE FROM music_bots WHERE id=?", (bot_id,))
        await self.db.execute("UPDATE music_config SET preferred_bot_id=0 WHERE preferred_bot_id=?", (bot_id,))
        self.db._cache["music_config"].clear()
        self._emit("bot_removed", {"id": bot_id, "name": row["name"], "ended_sessions": [r["id"] for r in active]})
        return None

    async def set_enabled(self, bot_id: int, enabled: bool, by: int = 0) -> tuple[dict | None, str | None]:
        if not await self.db.fetchone("SELECT 1 FROM music_bots WHERE id=?", (bot_id,)):
            return None, "No such music bot."
        await self.db.execute("UPDATE music_bots SET enabled=? WHERE id=?", (1 if enabled else 0, bot_id))
        await self.record_event(bot_id, "enabled" if enabled else "disabled", f"by {by}")
        bot = await self.get_bot(bot_id)
        self._emit("bot_updated", bot)
        return bot, None

    async def get_bot(self, bot_id: int) -> dict | None:
        return _public(await self.db.fetchone("SELECT * FROM music_bots WHERE id=?", (bot_id,)))

    async def list_bots(self) -> list[dict]:
        """Every bot with its availability: disabled | offline | available | occupied."""
        rows = await self.db.fetchall("SELECT * FROM music_bots ORDER BY id")
        sess = {r["bot_id"]: r for r in await self.db.fetchall(
            "SELECT * FROM music_sessions WHERE status='active'")}
        out = []
        for row in rows:
            b = _public(row)
            s = sess.get(row["id"])
            b["session"] = None if not s else {
                "id": s["id"], "guild_id": str(s["guild_id"]), "voice_channel_id": str(s["voice_channel_id"])}
            b["availability"] = self.availability(row, s is not None)
            out.append(b)
        return out

    @staticmethod
    def availability(row: dict, has_session: bool) -> str:
        if not row["enabled"]:
            return "disabled"
        if row["status"] != "online":
            return "offline"
        return "occupied" if has_session else "available"

    async def get_token(self, bot_id: int) -> str | None:
        """Decrypted token. INTERNAL ONLY (Stage 2 connections). Never send to the web layer."""
        row = await self.db.fetchone("SELECT token_enc FROM music_bots WHERE id=?", (bot_id,))
        return self.vault.decrypt(row["token_enc"]) if row else None

    async def set_status(self, bot_id: int, status: str, error: str | None = None, guild_id: int = 0) -> None:
        if status not in BOT_STATUSES:
            raise ValueError(status)
        row = await self.db.fetchone("SELECT status FROM music_bots WHERE id=?", (bot_id,))
        if not row:
            return
        now = int(time.time())
        err = (error or "")[:300] or None
        await self.db.execute(
            "UPDATE music_bots SET status=?, last_error=?, last_seen=CASE WHEN ?='online' THEN ? ELSE last_seen END"
            " WHERE id=?", (status, err if status == "error" else None, status, now, bot_id))
        if row["status"] != status or err:
            await self.record_event(bot_id, "error" if status == "error" else status, err, guild_id)
        self._emit("bot_status", {"id": bot_id, "status": status, "error": err})

    # -- history -------------------------------------------------------------
    async def record_event(self, bot_id: int, kind: str, detail: str | None = None, guild_id: int = 0) -> None:
        await self.db.execute(
            "INSERT INTO music_bot_events (bot_id, guild_id, kind, detail, created_at) VALUES (?,?,?,?,?)",
            (bot_id, int(guild_id), kind, (detail or "")[:300], int(time.time())))
        # keep the history bounded: newest 200 per bot
        await self.db.execute(
            "DELETE FROM music_bot_events WHERE bot_id=? AND id NOT IN "
            "(SELECT id FROM music_bot_events WHERE bot_id=? ORDER BY id DESC LIMIT 200)", (bot_id, bot_id))

    async def list_events(self, bot_id: int, limit: int = 50) -> list[dict]:
        limit = max(1, min(int(limit), 200))
        rows = await self.db.fetchall(
            "SELECT * FROM music_bot_events WHERE bot_id=? ORDER BY id DESC LIMIT ?", (bot_id, limit))
        for r in rows:
            r["guild_id"] = str(r["guild_id"])
        return rows

    # -- capacity (hosting limit is separate from how many bots are registered) --
    async def capacity(self) -> dict:
        configured = await self.db.fetchval("SELECT COUNT(*) FROM music_bots", default=0)
        enabled = await self.db.fetchval("SELECT COUNT(*) FROM music_bots WHERE enabled=1", default=0)
        online = await self.db.fetchval("SELECT COUNT(*) FROM music_bots WHERE enabled=1 AND status='online'", default=0)
        sessions = await self.db.fetchval("SELECT COUNT(*) FROM music_sessions WHERE status='active'", default=0)
        pct = round(sessions / self.max_active * 100) if self.max_active else 100
        level = "full" if sessions >= self.max_active else "warning" if pct >= 80 else "ok"
        return {"configured": configured, "enabled": enabled, "online": online,
                "active_sessions": sessions, "max_active": self.max_active, "sessions_pct": pct, "level": level,
                "over_capacity": enabled > self.max_active}

    # -- per-server settings ----------------------------------------------------
    async def get_settings(self, guild_id: int) -> dict:
        row = dict(await self.db.get("music_config", int(guild_id)))
        row["guild_id"] = str(row["guild_id"])
        row["preferred_bot_id"] = int(row.get("preferred_bot_id") or 0)
        row["always_channel_id"] = int(row.get("always_channel_id") or 0)
        return row

    async def update_settings(self, guild_id: int, /, **changes: Any) -> tuple[dict | None, str | None]:
        """Validate + apply changes for ONE guild. Returns (settings, error); on error nothing is written.

        Rules (idle_mode is the source of truth, always_on / autoplay are derived):
          idle_mode=always -> always_on=1, autoplay=0      idle_mode=always_autoplay -> always_on=1, autoplay=1
          idle_mode=timeout|automatic -> always_on=0, autoplay=0 (autoplay would defeat the idle timeout)
          autoplay=True/False  -> only in 24/7 modes: switches between A and B (rejected in C / D)
          always_on=True       -> C/D become A;  always_on=False -> A/B become D
        """
        guild_id = int(guild_id)
        cur = await self.get_settings(guild_id)
        mode = cur["idle_mode"] if cur["idle_mode"] in MODES else "automatic"
        unknown = set(changes) - {"idle_mode", "always_on", "autoplay", "idle_timeout",
                                  "default_volume", "dj_role_id", "preferred_bot_id"}
        if unknown:
            return None, f"Unknown setting: {sorted(unknown)[0]}"

        if "idle_mode" in changes:
            if changes["idle_mode"] not in MODES:
                return None, "idle_mode must be one of: " + ", ".join(MODES)
            mode = changes["idle_mode"]
        if "always_on" in changes:
            if not isinstance(changes["always_on"], bool):
                return None, "always_on must be true or false."
            if changes["always_on"] and mode in ("timeout", "automatic"):
                mode = "always"
            elif not changes["always_on"] and mode in ("always", "always_autoplay"):
                mode = "automatic"
        if "autoplay" in changes:
            if not isinstance(changes["autoplay"], bool):
                return None, "autoplay must be true or false."
            if mode in ("timeout", "automatic"):
                if changes["autoplay"]:
                    return None, "Autoplay needs a 24/7 mode (A or B); it would keep the bot from ever idling out."
            else:
                mode = "always_autoplay" if changes["autoplay"] else "always"

        new: dict[str, Any] = {
            "idle_mode": mode,
            "always_on": 1 if mode in ("always", "always_autoplay") else 0,
            "autoplay": 1 if mode == "always_autoplay" else 0,
        }
        if not new["always_on"]:
            new["always_channel_id"] = 0          # leaving 24/7: forget the home channel
        if "idle_timeout" in changes:
            v = changes["idle_timeout"]
            if isinstance(v, bool) or not isinstance(v, int) or not MIN_TIMEOUT <= v <= MAX_TIMEOUT:
                return None, f"idle_timeout must be a whole number of seconds ({MIN_TIMEOUT}-{MAX_TIMEOUT})."
            new["idle_timeout"] = v
        if "default_volume" in changes:
            v = changes["default_volume"]
            if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 100:
                return None, "default_volume must be a whole number from 0 to 100."
            new["default_volume"] = v
        if "dj_role_id" in changes:
            v = changes["dj_role_id"]
            if isinstance(v, bool) or not isinstance(v, int) or v < 0:
                return None, "dj_role_id must be a role id (0 = everyone)."
            new["dj_role_id"] = v
        if "preferred_bot_id" in changes:
            v = changes["preferred_bot_id"]
            if isinstance(v, bool) or not isinstance(v, int) or v < 0:
                return None, "preferred_bot_id must be a music bot id (0 = automatic)."
            if v and not await self.db.fetchone("SELECT 1 FROM music_bots WHERE id=?", (v,)):
                return None, "That music bot does not exist."
            new["preferred_bot_id"] = v

        await self.db.set("music_config", guild_id, **new)
        settings = await self.get_settings(guild_id)
        self._emit("settings_changed", {"guild_id": str(guild_id), "settings": settings})
        return settings, None

-- ===========================================================================
--  COMPLETE SCHEMA OF THE LOCAL DATABASE (SQLite)
--  It runs in full on every startup: everything is CREATE ... IF NOT EXISTS, so
--  it is safe and also works as a "migration" for old installations.
-- ===========================================================================

PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

-- --- General per-server configuration ---------------------------------------
CREATE TABLE IF NOT EXISTS guild_config (
    guild_id        INTEGER PRIMARY KEY,
    staff_role      INTEGER,
    admin_role      INTEGER,
    quarantine_role INTEGER,
    verified_role   INTEGER,
    autorole        INTEGER,
    embed_color     INTEGER DEFAULT 5793266,
    case_counter    INTEGER DEFAULT 0,
    ticket_counter  INTEGER DEFAULT 0,
    dm_on_punish    INTEGER DEFAULT 1,
    created_at      INTEGER DEFAULT 0
);

-- One log channel per category (see LOG_CATEGORIES in config.py)
CREATE TABLE IF NOT EXISTS log_channels (
    guild_id   INTEGER NOT NULL,
    category   TEXT    NOT NULL,
    channel_id INTEGER NOT NULL,
    PRIMARY KEY (guild_id, category)
);

-- Channels / roles / users that the modules must ignore
CREATE TABLE IF NOT EXISTS ignored (
    guild_id  INTEGER NOT NULL,
    kind      TEXT    NOT NULL,   -- 'channel' | 'role' | 'user'
    target_id INTEGER NOT NULL,
    PRIMARY KEY (guild_id, kind, target_id)
);

-- --- TICKETS ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS ticket_panels (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id    INTEGER NOT NULL,
    name        TEXT    NOT NULL,
    title       TEXT    DEFAULT 'Support',
    description TEXT    DEFAULT 'Press the button to open a ticket.',
    color       INTEGER DEFAULT 10181046,
    image       TEXT,
    thumbnail   TEXT,
    footer      TEXT,
    style       TEXT    DEFAULT 'buttons',   -- 'buttons' | 'select'
    channel_id  INTEGER,
    message_id  INTEGER
);

CREATE TABLE IF NOT EXISTS ticket_categories (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    panel_id     INTEGER NOT NULL,
    guild_id     INTEGER NOT NULL,
    label        TEXT    NOT NULL,
    emoji        TEXT,
    description  TEXT,
    category_id  INTEGER,          -- Discord category where the channel is created
    staff_role   INTEGER,
    open_message TEXT,
    use_threads  INTEGER DEFAULT 0,
    position     INTEGER DEFAULT 0,
    FOREIGN KEY (panel_id) REFERENCES ticket_panels(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS ticket_questions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    category_id INTEGER NOT NULL,
    label       TEXT    NOT NULL,
    placeholder TEXT,
    style       TEXT    DEFAULT 'short',   -- 'short' | 'long'
    required    INTEGER DEFAULT 1,
    position    INTEGER DEFAULT 0,
    FOREIGN KEY (category_id) REFERENCES ticket_categories(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS tickets (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id      INTEGER NOT NULL,
    number        INTEGER NOT NULL,
    channel_id    INTEGER,
    user_id       INTEGER NOT NULL,
    category_id   INTEGER,
    category_name TEXT,
    claimed_by    INTEGER,
    priority      TEXT    DEFAULT 'media',
    status        TEXT    DEFAULT 'open',   -- 'open' | 'closed' | 'deleted'
    opened_at     INTEGER DEFAULT 0,
    closed_at     INTEGER,
    closed_by     INTEGER,
    close_reason  TEXT,
    last_activity INTEGER DEFAULT 0,
    first_reply   INTEGER,
    rating        INTEGER,
    feedback      TEXT
);

CREATE TABLE IF NOT EXISTS ticket_blacklist (
    guild_id INTEGER NOT NULL,
    user_id  INTEGER NOT NULL,
    reason   TEXT,
    added_by INTEGER,
    PRIMARY KEY (guild_id, user_id)
);

-- Global ticket system settings, per server
CREATE TABLE IF NOT EXISTS ticket_config (
    guild_id        INTEGER PRIMARY KEY,
    max_open        INTEGER DEFAULT 2,
    transcript_dm   INTEGER DEFAULT 1,
    ask_rating      INTEGER DEFAULT 1,
    autoclose_hours INTEGER DEFAULT 0,     -- 0 = disabled
    archive_category INTEGER
);

-- --- MODERATION ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS cases (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id     INTEGER NOT NULL,
    number       INTEGER NOT NULL,
    action       TEXT    NOT NULL,
    user_id      INTEGER NOT NULL,
    moderator_id INTEGER NOT NULL,
    reason       TEXT,
    duration     INTEGER,
    created_at   INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS warns (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id     INTEGER NOT NULL,
    user_id      INTEGER NOT NULL,
    moderator_id INTEGER NOT NULL,
    reason       TEXT,
    created_at   INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS notes (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id   INTEGER NOT NULL,
    user_id    INTEGER NOT NULL,
    author_id  INTEGER NOT NULL,
    content    TEXT,
    created_at INTEGER DEFAULT 0
);

-- Temporary sanctions pending expiry (they survive a restart)
CREATE TABLE IF NOT EXISTS temp_actions (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id   INTEGER NOT NULL,
    user_id    INTEGER NOT NULL,
    action     TEXT    NOT NULL,   -- 'ban' | 'quarantine'
    expires_at INTEGER NOT NULL
);

-- --- SECURITY --------------------------------------------------------------
CREATE TABLE IF NOT EXISTS antinuke_config (
    guild_id              INTEGER PRIMARY KEY,
    enabled               INTEGER DEFAULT 0,
    punishment            TEXT    DEFAULT 'strip',  -- 'strip' | 'kick' | 'ban'
    window                INTEGER DEFAULT 60,
    alert_owner           INTEGER DEFAULT 1,
    restore               INTEGER DEFAULT 1,
    lim_channel_delete    INTEGER DEFAULT 3,
    lim_channel_create    INTEGER DEFAULT 5,
    lim_role_delete       INTEGER DEFAULT 3,
    lim_role_create       INTEGER DEFAULT 5,
    lim_ban               INTEGER DEFAULT 3,
    lim_kick              INTEGER DEFAULT 5,
    lim_webhook           INTEGER DEFAULT 2,
    lim_emoji_delete      INTEGER DEFAULT 5,
    lim_perm_update       INTEGER DEFAULT 4,
    block_dangerous_roles INTEGER DEFAULT 1,
    block_bots            INTEGER DEFAULT 1,
    block_guild_update    INTEGER DEFAULT 1
);

CREATE TABLE IF NOT EXISTS antiraid_config (
    guild_id         INTEGER PRIMARY KEY,
    enabled          INTEGER DEFAULT 0,
    join_count       INTEGER DEFAULT 8,
    join_window      INTEGER DEFAULT 10,
    min_age_days     INTEGER DEFAULT 7,
    age_action       TEXT    DEFAULT 'kick',       -- none|quarantine|kick|ban
    no_avatar_action TEXT    DEFAULT 'none',
    raid_action      TEXT    DEFAULT 'quarantine',
    lockdown         INTEGER DEFAULT 1,
    lockdown_minutes INTEGER DEFAULT 10,
    alert_role       INTEGER,
    panic            INTEGER DEFAULT 0,
    name_regex       TEXT
);

CREATE TABLE IF NOT EXISTS antispam_config (
    guild_id       INTEGER PRIMARY KEY,
    enabled        INTEGER DEFAULT 0,
    msg_rate       INTEGER DEFAULT 6,
    msg_window     INTEGER DEFAULT 5,
    dup_limit      INTEGER DEFAULT 4,
    mention_limit  INTEGER DEFAULT 6,
    caps_percent   INTEGER DEFAULT 75,
    caps_min_len   INTEGER DEFAULT 12,
    emoji_limit    INTEGER DEFAULT 10,
    newline_limit  INTEGER DEFAULT 15,
    attach_limit   INTEGER DEFAULT 5,
    block_invites  INTEGER DEFAULT 1,
    block_links    INTEGER DEFAULT 0,
    block_everyone INTEGER DEFAULT 1,
    block_zalgo    INTEGER DEFAULT 1,
    delete_message INTEGER DEFAULT 1,
    warn_at        INTEGER DEFAULT 3,
    mute_at        INTEGER DEFAULT 6,
    kick_at        INTEGER DEFAULT 12,
    ban_at         INTEGER DEFAULT 20,
    mute_minutes   INTEGER DEFAULT 10,
    decay          INTEGER DEFAULT 60
);

-- Users and bots immune to anti-nuke / anti-raid
CREATE TABLE IF NOT EXISTS whitelist (
    guild_id INTEGER NOT NULL,
    user_id  INTEGER NOT NULL,
    added_by INTEGER,
    PRIMARY KEY (guild_id, user_id)
);

CREATE TABLE IF NOT EXISTS filtered_words (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    word     TEXT    NOT NULL,
    is_regex INTEGER DEFAULT 0
);

-- --- WELCOME / VERIFICATION ------------------------------------------------
CREATE TABLE IF NOT EXISTS welcome_config (
    guild_id         INTEGER PRIMARY KEY,
    welcome_enabled  INTEGER DEFAULT 0,
    welcome_channel  INTEGER,
    welcome_message  TEXT DEFAULT 'Welcome {mention} to **{server}**. We are now {count} members.',
    welcome_image    INTEGER DEFAULT 1,
    goodbye_enabled  INTEGER DEFAULT 0,
    goodbye_channel  INTEGER,
    goodbye_message  TEXT DEFAULT '{user} has left the server.',
    dm_enabled       INTEGER DEFAULT 0,
    dm_message       TEXT
);

CREATE TABLE IF NOT EXISTS verification_panels (
    guild_id   INTEGER PRIMARY KEY,
    channel_id INTEGER,
    message_id INTEGER,
    role_id    INTEGER,
    captcha    INTEGER DEFAULT 1
);

-- --- EXTRAS ----------------------------------------------------------------
CREATE TABLE IF NOT EXISTS backups (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id   INTEGER NOT NULL,
    name       TEXT,
    data       TEXT NOT NULL,     -- JSON with roles, categories and channels
    created_at INTEGER DEFAULT 0,
    created_by INTEGER
);

CREATE TABLE IF NOT EXISTS levels (
    guild_id INTEGER NOT NULL,
    user_id  INTEGER NOT NULL,
    xp       INTEGER DEFAULT 0,
    level    INTEGER DEFAULT 0,
    last_msg INTEGER DEFAULT 0,
    PRIMARY KEY (guild_id, user_id)
);

CREATE TABLE IF NOT EXISTS level_config (
    guild_id      INTEGER PRIMARY KEY,
    enabled       INTEGER DEFAULT 0,
    announce      INTEGER DEFAULT 1,
    channel_id    INTEGER,
    xp_min        INTEGER DEFAULT 15,
    xp_max        INTEGER DEFAULT 25
);

CREATE TABLE IF NOT EXISTS level_rewards (
    guild_id INTEGER NOT NULL,
    level    INTEGER NOT NULL,
    role_id  INTEGER NOT NULL,
    PRIMARY KEY (guild_id, level)
);

CREATE TABLE IF NOT EXISTS role_menus (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id    INTEGER NOT NULL,
    channel_id  INTEGER,
    message_id  INTEGER,
    title       TEXT,
    description TEXT,
    max_roles   INTEGER DEFAULT 0    -- 0 = no limit
);

CREATE TABLE IF NOT EXISTS role_menu_options (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    menu_id     INTEGER NOT NULL,
    role_id     INTEGER NOT NULL,
    label       TEXT,
    emoji       TEXT,
    description TEXT,
    FOREIGN KEY (menu_id) REFERENCES role_menus(id) ON DELETE CASCADE
);

-- --- AUTOMATIC SANCTION ESCALATION (Stage 4A / Feature 01) -----------------
-- Per-server switch. Disabled by default: nobody is sanctioned
-- automatically until an administrator enables it and defines thresholds.
CREATE TABLE IF NOT EXISTS escalation_config (
    guild_id INTEGER PRIMARY KEY,
    enabled  INTEGER DEFAULT 0
);

-- A threshold = "on reaching N warnings, apply ACTION (with optional duration)"
CREATE TABLE IF NOT EXISTS escalation_rules (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id   INTEGER NOT NULL,
    threshold  INTEGER NOT NULL,
    action     TEXT    NOT NULL,   -- 'timeout' | 'kick' | 'ban'
    duration   INTEGER,            -- seconds; NULL = no duration (kick / permanent ban)
    created_by INTEGER,
    created_at INTEGER DEFAULT 0,
    UNIQUE (guild_id, threshold)
);

-- Escalation history. active=1 while the user remains above the
-- threshold; the partial unique index prevents applying the same threshold twice.
CREATE TABLE IF NOT EXISTS escalation_history (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id    INTEGER NOT NULL,
    user_id     INTEGER NOT NULL,
    threshold   INTEGER NOT NULL,
    action      TEXT    NOT NULL,
    duration    INTEGER,
    warn_count  INTEGER NOT NULL,
    warn_id     INTEGER,
    case_number INTEGER,
    status      TEXT    DEFAULT 'applied',   -- 'applied' | 'failed'
    detail      TEXT,
    active      INTEGER DEFAULT 1,
    created_at  INTEGER DEFAULT 0
);

-- --- CASE EVIDENCE (Stage 4A / Feature 02) ----------------------------------
-- Files are stored in data/evidence/ (Discord CDN URLs
-- expire); only the metadata goes here.
CREATE TABLE IF NOT EXISTS case_evidence (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id     INTEGER NOT NULL,
    case_number  INTEGER NOT NULL,
    filename     TEXT    NOT NULL,   -- original name (sanitized)
    stored_path  TEXT    NOT NULL,   -- relative path inside data/evidence/
    content_type TEXT,
    size         INTEGER DEFAULT 0,
    note         TEXT,
    added_by     INTEGER NOT NULL,
    added_at     INTEGER DEFAULT 0
);

-- --- APPEALS (Stage 4A / Feature 03) ---------------------------------------
-- Disabled by default. One appeal per case (UNIQUE): the staff
-- decision is final.
CREATE TABLE IF NOT EXISTS appeal_config (
    guild_id    INTEGER PRIMARY KEY,
    enabled     INTEGER DEFAULT 0,
    window_days INTEGER DEFAULT 30      -- 0 = no time limit
);

CREATE TABLE IF NOT EXISTS appeals (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id    INTEGER NOT NULL,
    case_number INTEGER NOT NULL,
    user_id     INTEGER NOT NULL,
    reason      TEXT    NOT NULL,
    status      TEXT    DEFAULT 'pending',   -- 'pending' | 'accepted' | 'denied'
    created_at  INTEGER DEFAULT 0,
    reviewed_by INTEGER,
    reviewed_at INTEGER,
    review_note TEXT,
    revert_note TEXT,                        -- what happened when the sanction was undone
    UNIQUE (guild_id, case_number)
);

-- --- Indices ---------------------------------------------------------------
CREATE INDEX IF NOT EXISTS idx_cases_guild_user   ON cases(guild_id, user_id);
CREATE INDEX IF NOT EXISTS idx_cases_number       ON cases(guild_id, number);
CREATE INDEX IF NOT EXISTS idx_warns_guild_user   ON warns(guild_id, user_id);
CREATE INDEX IF NOT EXISTS idx_notes_guild_user   ON notes(guild_id, user_id);
CREATE INDEX IF NOT EXISTS idx_temp_expires       ON temp_actions(expires_at);
CREATE INDEX IF NOT EXISTS idx_tickets_channel    ON tickets(channel_id);
CREATE INDEX IF NOT EXISTS idx_tickets_guild_user ON tickets(guild_id, user_id, status);
CREATE INDEX IF NOT EXISTS idx_tickets_status     ON tickets(status);
CREATE INDEX IF NOT EXISTS idx_tcat_panel         ON ticket_categories(panel_id);
CREATE INDEX IF NOT EXISTS idx_tq_category        ON ticket_questions(category_id);
CREATE INDEX IF NOT EXISTS idx_panels_guild       ON ticket_panels(guild_id);
CREATE INDEX IF NOT EXISTS idx_words_guild        ON filtered_words(guild_id);
CREATE INDEX IF NOT EXISTS idx_backups_guild      ON backups(guild_id);
CREATE INDEX IF NOT EXISTS idx_levels_guild_xp    ON levels(guild_id, xp);
CREATE INDEX IF NOT EXISTS idx_rmo_menu           ON role_menu_options(menu_id);
CREATE INDEX IF NOT EXISTS idx_esc_rules_guild     ON escalation_rules(guild_id, threshold);
CREATE INDEX IF NOT EXISTS idx_esc_hist_guild_user ON escalation_history(guild_id, user_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_esc_hist_active
    ON escalation_history(guild_id, user_id, threshold) WHERE active = 1;
CREATE INDEX IF NOT EXISTS idx_evidence_case ON case_evidence(guild_id, case_number);
CREATE INDEX IF NOT EXISTS idx_appeals_guild_status ON appeals(guild_id, status);
CREATE INDEX IF NOT EXISTS idx_appeals_user ON appeals(guild_id, user_id);

-- --- WARNING EXPIRY (Stage 4A / Feature 05) ---------------------------------
-- days=0 -> warnings never expire (default value). An expired warning is NOT
-- deleted: it is marked with warns.expired_at (column added by migration in
-- database/db.py) and stops counting for escalation and totals.
CREATE TABLE IF NOT EXISTS warn_expiry_config (
    guild_id INTEGER PRIMARY KEY,
    days     INTEGER DEFAULT 0,
    notify   INTEGER DEFAULT 1
);

-- --- CASE MANAGEMENT (Stage 4A / Feature 06) --------------------------------
-- cases gains (by migration in db.py) voided_at / voided_by / void_reason /
-- edited_at. Voiding a case is administrative only: it does NOT undo the sanction and
-- the case is not deleted. Every edit / voiding / restoration is recorded here.
CREATE TABLE IF NOT EXISTS case_audit (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id    INTEGER NOT NULL,
    case_number INTEGER NOT NULL,
    actor_id    INTEGER NOT NULL,
    action      TEXT    NOT NULL,   -- 'edit' | 'void' | 'restore'
    old_value   TEXT,
    new_value   TEXT,
    created_at  INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_case_audit_case ON case_audit(guild_id, case_number);

-- --- EVENT TRACKING (Stage 4B / Feature 01) ---------------------------------
-- Only stores changes from the default value of each new event
-- (see utils/eventtrack.EVENTS). No row = default value.
CREATE TABLE IF NOT EXISTS event_toggles (
    guild_id INTEGER NOT NULL,
    event    TEXT    NOT NULL,
    enabled  INTEGER NOT NULL,
    PRIMARY KEY (guild_id, event)
);


-- --- MODERATION LOG + PANEL ACTIONS (Moderation Audit Logs & Quick Actions) -----
-- cases gains (by migration in db.py) source / status / ends_at / resolved_at /
-- resolved_by_case / audit_entry_id / target_name / moderator_name / channel_id /
-- channel_name. moderator_id = 0 means "Unknown / unavailable": an author is
-- never invented. status is only held by ban, tempban and timeout
-- (active | expired | reverted | ended).
-- web_actions: each attempt to undo a sanction from the web panel, with
-- the Discord user who did it and the outcome (rejected ones too).
CREATE TABLE IF NOT EXISTS web_actions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id    INTEGER NOT NULL,
    actor_id    INTEGER NOT NULL,
    actor_name  TEXT,
    action      TEXT    NOT NULL,   -- 'unban' | 'untimeout' | 'none'
    target_id   INTEGER,
    case_number INTEGER,            -- case that was clicked
    new_case    INTEGER,            -- case created (unban / untimeout)
    result      TEXT    NOT NULL,   -- 'ok' | 'denied' | 'not_active' | ...
    detail      TEXT,
    created_at  INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_web_actions_guild ON web_actions(guild_id, created_at);


-- --- ZYN MUSIC / Stage 1: bot pool core ---------------------------------------
-- music_bots: one row per music bot identity (its own Discord application + token).
-- The token is stored ENCRYPTED (token_enc, Fernet). token_hash is a keyed HMAC of
-- the token so duplicates are detected without storing/decrypting anything.
-- discord_id is the bot user id taken from the token's first segment; UNIQUE, so one
-- identity can never be registered twice. Only the last 4 chars (token_hint) are shown.
CREATE TABLE IF NOT EXISTS music_bots (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT    NOT NULL COLLATE NOCASE UNIQUE,
    discord_id INTEGER NOT NULL UNIQUE,
    token_enc  TEXT    NOT NULL,
    token_hash TEXT    NOT NULL UNIQUE,
    token_hint TEXT    NOT NULL DEFAULT '',
    enabled    INTEGER NOT NULL DEFAULT 1,
    status     TEXT    NOT NULL DEFAULT 'offline',  -- offline | connecting | online | error
    last_error TEXT,
    last_seen  INTEGER DEFAULT 0,
    created_by INTEGER DEFAULT 0,
    created_at INTEGER DEFAULT 0
);

-- Connection / error history per bot (removed together with the bot).
CREATE TABLE IF NOT EXISTS music_bot_events (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    bot_id     INTEGER NOT NULL,
    guild_id   INTEGER DEFAULT 0,
    kind       TEXT    NOT NULL,
    detail     TEXT,
    created_at INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_music_events_bot ON music_bot_events(bot_id, id);

-- One row per player session. A bot can hold only ONE active session and a voice
-- channel can only have ONE active session (partial unique indexes below).
CREATE TABLE IF NOT EXISTS music_sessions (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id         INTEGER NOT NULL,
    voice_channel_id INTEGER NOT NULL,
    bot_id           INTEGER NOT NULL,
    status           TEXT    NOT NULL DEFAULT 'active',   -- active | ended
    requested_by     INTEGER DEFAULT 0,
    started_at       INTEGER DEFAULT 0,
    ended_at         INTEGER
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_music_session_bot
    ON music_sessions(bot_id) WHERE status='active';
CREATE UNIQUE INDEX IF NOT EXISTS uq_music_session_channel
    ON music_sessions(guild_id, voice_channel_id) WHERE status='active';
CREATE INDEX IF NOT EXISTS idx_music_sessions_guild ON music_sessions(guild_id, status);

-- Per-server music settings (one row per guild; never shared between guilds).
-- idle_mode is the source of truth; always_on / autoplay are kept in sync with it.
--   always           = Mode A  (24/7)
--   always_autoplay  = Mode B  (24/7 + autoplay)
--   timeout          = Mode C  (leave after idle_timeout seconds)
--   automatic        = Mode D  (join on request, leave after idle_timeout seconds)
CREATE TABLE IF NOT EXISTS music_config (
    guild_id         INTEGER PRIMARY KEY,
    idle_mode        TEXT    DEFAULT 'automatic',
    always_on        INTEGER DEFAULT 0,
    autoplay         INTEGER DEFAULT 0,
    idle_timeout     INTEGER DEFAULT 300,
    default_volume   INTEGER DEFAULT 50,
    dj_role_id       INTEGER DEFAULT 0,   -- 0 = everyone may control music
    preferred_bot_id INTEGER DEFAULT 0,   -- 0 = automatic assignment
    always_channel_id INTEGER DEFAULT 0   -- voice channel to rejoin after restarts in 24/7 modes (0 = none)
);


-- --- MODERATION V2 / PHASE 1: permissions + append-only audit log -------------
-- All additive. Rollback: these tables are not read by any pre-V2 code, so they can
-- be left alone or dropped (DROP TRIGGER first, then DROP TABLE) without touching old data.
-- mod_perms: Discord role -> staff tier (owner/admin are never stored: they come from Discord).
CREATE TABLE IF NOT EXISTS mod_perms (
    guild_id INTEGER NOT NULL,
    role_id  INTEGER NOT NULL,
    tier     TEXT    NOT NULL,   -- senior | moderator | trial | readonly
    set_by   INTEGER,
    set_at   INTEGER DEFAULT 0,
    PRIMARY KEY (guild_id, role_id)
);
-- mod_perm_overrides: per-server change of the minimum tier a capability needs.
CREATE TABLE IF NOT EXISTS mod_perm_overrides (
    guild_id INTEGER NOT NULL,
    cap      TEXT    NOT NULL,
    min_tier TEXT    NOT NULL,
    PRIMARY KEY (guild_id, cap)
);
-- mod_audit: every staff action done through the V2 dashboard (later phases also write
-- bot-side actions). APPEND-ONLY: the triggers below refuse UPDATE and DELETE, and no
-- API route exists to change it. previous_state / new_state are JSON text.
CREATE TABLE IF NOT EXISTS mod_audit (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id       INTEGER NOT NULL,
    actor_id       INTEGER NOT NULL,
    actor_name     TEXT,
    action         TEXT    NOT NULL,
    target_id      INTEGER,
    target_name    TEXT,
    case_number    INTEGER,
    reason         TEXT,
    previous_state TEXT,
    new_state      TEXT,
    source         TEXT    DEFAULT 'dashboard',   -- dashboard | bot | system
    created_at     INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_mod_audit_guild ON mod_audit(guild_id, id);
CREATE INDEX IF NOT EXISTS idx_mod_audit_actor ON mod_audit(guild_id, actor_id);
CREATE TRIGGER IF NOT EXISTS mod_audit_no_update BEFORE UPDATE ON mod_audit
BEGIN SELECT RAISE(ABORT, 'mod_audit is append-only'); END;
CREATE TRIGGER IF NOT EXISTS mod_audit_no_delete BEFORE DELETE ON mod_audit
BEGIN SELECT RAISE(ABORT, 'mod_audit is append-only'); END;


-- --- MODERATION V2 / PHASE 2a: persisted member events + invite attribution ---------
-- Additive. Rollback: old code never reads these tables; DROP TABLE is safe.
-- member_events: only what the bot actually saw, from the day this version runs (no back-fill).
-- Kicks, bans, unbans, warnings, timeouts live in `cases` and are merged into the timeline by the API.
-- kind: join | leave | role_add | role_remove | nickname | verified | voice_join | voice_leave |
--       voice_move | message_delete | message_edit.   data = small JSON (NEVER message text).
CREATE TABLE IF NOT EXISTS member_events (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id   INTEGER NOT NULL,
    user_id    INTEGER NOT NULL,
    kind       TEXT    NOT NULL,
    actor_id   INTEGER,              -- NULL = not known (audit log is not consulted for these)
    channel_id INTEGER,
    data       TEXT,
    created_at INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_member_events_user ON member_events(guild_id, user_id, id);
CREATE INDEX IF NOT EXISTS idx_member_events_kind ON member_events(guild_id, kind, created_at);
-- member_invites: one row per join the bot witnessed (a member who rejoins gets a new row).
-- confidence: exact | likely | ambiguous | unknown.  reason explains unknown/likely/ambiguous.
CREATE TABLE IF NOT EXISTS member_invites (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id   INTEGER NOT NULL,
    user_id    INTEGER NOT NULL,
    joined_at  INTEGER DEFAULT 0,
    code       TEXT,
    inviter_id INTEGER,
    confidence TEXT    NOT NULL DEFAULT 'unknown',
    reason     TEXT,
    candidates TEXT                  -- JSON list of invite codes when ambiguous
);
CREATE INDEX IF NOT EXISTS idx_member_invites_user ON member_invites(guild_id, user_id, id);
CREATE INDEX IF NOT EXISTS idx_member_invites_inviter ON member_invites(guild_id, inviter_id);
-- invite_codes: creation info for invites the bot has seen (kept after the invite is deleted).
CREATE TABLE IF NOT EXISTS invite_codes (
    guild_id   INTEGER NOT NULL,
    code       TEXT    NOT NULL,
    inviter_id INTEGER,
    channel_id INTEGER,
    created_at INTEGER,
    max_uses   INTEGER DEFAULT 0,
    uses       INTEGER DEFAULT 0,
    deleted_at INTEGER,
    PRIMARY KEY (guild_id, code)
);

-- --- MODERATION V2 / PHASE 3b: case notes (additive; old code never reads this) ---
-- Notes attached to ONE case (staff-only). Append-only from the dashboard: no edit, no delete.
-- Rollback: DROP TABLE case_notes.
CREATE TABLE IF NOT EXISTS case_notes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id    INTEGER NOT NULL,
    case_number INTEGER NOT NULL,
    author_id   INTEGER NOT NULL,
    author_name TEXT,
    content     TEXT    NOT NULL,
    created_at  INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_case_notes_case ON case_notes(guild_id, case_number);

-- --- MODERATION V2 / PHASE 4: opt-in message log (additive; old code never reads these) ---
-- msglog_settings: per server. enabled=0 (default) means NOTHING is recorded. retention_days 1..90 (default 14).
-- messages_log: message text kept only while enabled, only for retention_days, unless `preserved`
-- (staff saved it as evidence; it then stays until a staff member releases it). Attachment FILES are not
-- stored (CDN links expire and are not saved either): only name + size are kept in `attachments` (JSON).
-- `original` holds the first version of a message that was edited. Rollback: DROP TABLE for both.
CREATE TABLE IF NOT EXISTS msglog_settings (
    guild_id       INTEGER PRIMARY KEY,
    enabled        INTEGER NOT NULL DEFAULT 0,
    retention_days INTEGER NOT NULL DEFAULT 14,
    updated_by     INTEGER,
    updated_at     INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS messages_log (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id     INTEGER NOT NULL,
    channel_id   INTEGER NOT NULL,
    message_id   INTEGER NOT NULL,
    user_id      INTEGER NOT NULL,
    author_name  TEXT,
    content      TEXT,
    original     TEXT,
    attachments  TEXT,
    created_at   INTEGER DEFAULT 0,
    edited_at    INTEGER,
    deleted_at   INTEGER,
    deleted_by   INTEGER,             -- NULL = deleted by the author / someone the bot didn't see
    preserved    INTEGER NOT NULL DEFAULT 0,
    preserved_by INTEGER,
    preserved_at INTEGER,
    case_number  INTEGER,
    reason       TEXT,
    UNIQUE (guild_id, message_id)
);
CREATE INDEX IF NOT EXISTS idx_messages_log_user ON messages_log(guild_id, user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_messages_log_chan ON messages_log(guild_id, channel_id, created_at);
CREATE INDEX IF NOT EXISTS idx_messages_log_prune ON messages_log(guild_id, preserved, created_at);
CREATE INDEX IF NOT EXISTS idx_messages_log_case ON messages_log(guild_id, case_number);

-- --- APPEALS WORKFLOW (Moderation V2 / Phase 5) -----------------------------
-- Additive. The original `appeals` table is NOT changed: accepted/denied still live there.
-- A row here only exists once staff triage an appeal (under_review / awaiting_user / closed).
-- Rollback: DROP both tables; the old code never reads them.
CREATE TABLE IF NOT EXISTS appeal_workflow (
    appeal_id   INTEGER PRIMARY KEY,
    guild_id    INTEGER NOT NULL,
    state       TEXT    NOT NULL DEFAULT 'pending',  -- pending | under_review | awaiting_user | closed
    assigned_to INTEGER,
    updated_by  INTEGER,
    updated_at  INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS appeal_events (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id   INTEGER NOT NULL,
    appeal_id  INTEGER NOT NULL,
    actor_id   INTEGER,
    kind       TEXT    NOT NULL,                     -- state | assign | note | decision
    from_state TEXT,
    to_state   TEXT,
    note       TEXT,
    created_at INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_appeal_wf_guild ON appeal_workflow(guild_id, state);
CREATE INDEX IF NOT EXISTS idx_appeal_events ON appeal_events(guild_id, appeal_id, id);

-- --- STAFF NOTES HISTORY (Moderation V2 / Phase 6b) -------------------------
-- Additive. The original `notes` table is NOT changed. Every edit/delete made from the
-- dashboard keeps the previous text here (append-only: no update/delete code exists).
-- Rollback: DROP TABLE note_edits; old code never reads it.
CREATE TABLE IF NOT EXISTS note_edits (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id    INTEGER NOT NULL,
    note_id     INTEGER NOT NULL,
    user_id     INTEGER NOT NULL,            -- the member the note is about
    action      TEXT    NOT NULL,            -- edit | delete
    editor_id   INTEGER NOT NULL,
    old_content TEXT,
    new_content TEXT,
    reason      TEXT,
    created_at  INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_note_edits ON note_edits(guild_id, note_id, id);

-- --- AUTOMOD PER-RULE OVERRIDES (Moderation V2 / Phase 7a) -----------------------
-- Additive. `antispam_config` is NOT changed and stays the server-wide default. A row here overrides
-- ONE rule (rule = the engine's violation key, e.g. 'menciones'); NULL columns inherit the server-wide
-- value. No row = exactly today's behaviour. exempt_* are JSON arrays of role / channel(or category) IDs.
-- Rollback: DROP TABLE automod_rules; the old engine path never reads it.
CREATE TABLE IF NOT EXISTS automod_rules (
    guild_id        INTEGER NOT NULL,
    rule            TEXT    NOT NULL,
    enabled         INTEGER,                      -- NULL = inherit, 0 / 1 = forced
    threshold       INTEGER,                      -- NULL = inherit
    points          INTEGER,                      -- NULL = engine default for this rule
    action          TEXT    DEFAULT 'escalate',   -- escalate | delete | warn | timeout
    exempt_roles    TEXT    DEFAULT '[]',
    exempt_channels TEXT    DEFAULT '[]',
    log_channel_id  INTEGER,
    updated_by      INTEGER,
    updated_at      INTEGER DEFAULT 0,
    PRIMARY KEY (guild_id, rule)
);

-- --- LOCKDOWN SNAPSHOTS + NEW-MEMBER RESTRICTION (Moderation V2 / Phase 7b) --------
-- Additive. A lockdown_snapshots row exists ONLY while a channel is locked: it holds what @everyone's
-- send_messages was before the lock ('allow' | 'deny' | 'neutral') so unlock can put exactly that back.
-- Rollback: DROP TABLE lockdown_snapshots; DROP TABLE newmember_restriction; (old /lockdown code path keeps working).
CREATE TABLE IF NOT EXISTS lockdown_snapshots (
    guild_id   INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    prior      TEXT    NOT NULL,
    locked_at  INTEGER NOT NULL,
    locked_by  INTEGER,                           -- NULL = automatic (anti-raid)
    source     TEXT    DEFAULT 'command',         -- command | dashboard | antiraid | panic
    reason     TEXT    DEFAULT '',
    PRIMARY KEY (guild_id, channel_id)
);
-- New members get the server's quarantine role for `minutes` (timer = temp_actions row, action 'newmember').
CREATE TABLE IF NOT EXISTS newmember_restriction (
    guild_id   INTEGER PRIMARY KEY,
    enabled    INTEGER DEFAULT 0,
    minutes    INTEGER DEFAULT 10,
    updated_by INTEGER,
    updated_at INTEGER DEFAULT 0
);

-- --- SELF-SERVICE PANEL (Feature 1, additive) --------------------------------
-- Per-member preference (only settings that really change bot behaviour).
CREATE TABLE IF NOT EXISTS selfservice_prefs (
    guild_id   INTEGER NOT NULL,
    user_id    INTEGER NOT NULL,
    dm_updates INTEGER DEFAULT 1,       -- 1 = the bot may DM me when staff answer a request
    updated_at INTEGER DEFAULT 0,
    PRIMARY KEY (guild_id, user_id)
);
-- Requests a member sends to staff. kind: 'role' (role_id set) | 'other'.
-- status: pending | approved | rejected | completed | cancelled
CREATE TABLE IF NOT EXISTS member_requests (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id   INTEGER NOT NULL,
    user_id    INTEGER NOT NULL,
    kind       TEXT    NOT NULL DEFAULT 'other',
    role_id    INTEGER,
    subject    TEXT    NOT NULL,
    details    TEXT,
    status     TEXT    NOT NULL DEFAULT 'pending',
    created_at INTEGER DEFAULT 0,
    updated_at INTEGER DEFAULT 0,
    handled_by INTEGER,
    handled_at INTEGER,
    response   TEXT
);
CREATE INDEX IF NOT EXISTS idx_mreq_guild_status ON member_requests(guild_id, status);
CREATE INDEX IF NOT EXISTS idx_mreq_user         ON member_requests(guild_id, user_id);

-- --- SERVER ACTIVITY FEED (Feature 2, additive) ----------------------------------
-- Server-structure events that no other table keeps (channels, roles, invites). Everything else in the feed is read
-- from member_events / cases / tickets at query time. Names are stored at event time because deleted objects vanish.
-- actor_id stays NULL: the audit log is not consulted, so an author is never invented. Pruned after ACTIVITY_DAYS.
CREATE TABLE IF NOT EXISTS activity_events (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id     INTEGER NOT NULL,
    kind         TEXT    NOT NULL,
    subject_id   INTEGER,
    subject_name TEXT,
    actor_id     INTEGER,
    data         TEXT,
    created_at   INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_activity_guild_ts ON activity_events(guild_id, created_at);

-- --- ANNOUNCEMENT MANAGER (Feature 3, additive) ----------------------------------
-- One row per announcement (draft -> scheduled -> sending -> sent | failed). `claim` is a one-time token set when a sender
-- takes the row, so a scheduled send and a manual send can never both post it. Rollback: redeploy the previous ZIP
-- (the table stays, old code ignores it); DROP TABLE announcements only after removing this version.
CREATE TABLE IF NOT EXISTS announcements (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id     INTEGER NOT NULL,
    title        TEXT    NOT NULL DEFAULT '',
    body         TEXT    NOT NULL DEFAULT '',
    color        INTEGER NOT NULL DEFAULT 0,
    channel_id   INTEGER,
    mention      TEXT    NOT NULL DEFAULT 'none',
    role_id      INTEGER,
    image_url    TEXT,
    status       TEXT    NOT NULL DEFAULT 'draft',
    scheduled_at INTEGER,
    sent_at      INTEGER,
    message_id   INTEGER,
    last_error   TEXT,
    claim        TEXT,
    claimed_at   INTEGER,
    created_by   INTEGER,
    created_at   INTEGER DEFAULT 0,
    updated_by   INTEGER,
    updated_at   INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_ann_guild_status ON announcements(guild_id, status);
CREATE INDEX IF NOT EXISTS idx_ann_due          ON announcements(status, scheduled_at);

-- --- ANNOUNCEMENT TARGETS (Stage 3 gap-closing, additive) -------------------------
-- One row per (announcement, channel): per-channel delivery status. `announcements.channel_id` stays and mirrors the FIRST
-- channel (old rows, old code and rollback keep working). An announcement with NO rows here is a legacy single-channel row:
-- its rows are created lazily the first time it is sent. Rollback: redeploy the previous ZIP (table ignored by old code).
CREATE TABLE IF NOT EXISTS announcement_targets (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    announcement_id INTEGER NOT NULL,
    guild_id        INTEGER NOT NULL,
    channel_id      INTEGER NOT NULL,
    status          TEXT    NOT NULL DEFAULT 'pending',
    message_id      INTEGER,
    error           TEXT,
    sent_at         INTEGER,
    attempted_at    INTEGER,
    position        INTEGER NOT NULL DEFAULT 0,   -- order chosen by the staff member (first = announcements.channel_id)
    UNIQUE (announcement_id, channel_id)
);
CREATE INDEX IF NOT EXISTS idx_annt_ann ON announcement_targets(announcement_id);


-- Temporary roles (Feature 5, stage 5E): a role given from Moderation Actions with a duration is taken back by the expiry loop (survives a restart)
CREATE TABLE IF NOT EXISTS temp_roles (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id   INTEGER NOT NULL,
    user_id    INTEGER NOT NULL,
    role_id    INTEGER NOT NULL,
    expires_at INTEGER NOT NULL,
    created_by INTEGER,
    created_at INTEGER DEFAULT 0,
    UNIQUE (guild_id, user_id, role_id)
);
CREATE INDEX IF NOT EXISTS idx_temp_roles_expires ON temp_roles(expires_at);

-- Onboarding roles (Feature 4, stage 4A). The FIRST join role stays in guild_config.autorole (the old /autorole command keeps working);
-- this table holds EXTRA join roles ('join'), roles given only AFTER verification ('verified_add') and roles taken away after verification ('verified_remove').
-- Rollback: DROP TABLE onboarding_roles; (the old autorole + verification keep working).
CREATE TABLE IF NOT EXISTS onboarding_roles (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    kind     TEXT    NOT NULL,
    role_id  INTEGER NOT NULL,
    position INTEGER DEFAULT 0,
    UNIQUE (guild_id, kind, role_id)
);
CREATE INDEX IF NOT EXISTS idx_onboarding_roles_guild ON onboarding_roles(guild_id, kind);

-- Automations (Feature 6, stage 6A): fixed-vocabulary "when X happens, do Y" rules. definition_json is validated DATA, never executed.
-- Rules are saved DISABLED. Rollback: DROP TABLE automation_runs; DROP TABLE automations; (nothing else depends on them).
CREATE TABLE IF NOT EXISTS automations (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id             INTEGER NOT NULL,
    name                 TEXT    NOT NULL,
    enabled              INTEGER NOT NULL DEFAULT 0,
    definition_json      TEXT    NOT NULL,
    version              INTEGER NOT NULL DEFAULT 1,
    created_by           INTEGER,
    created_at           INTEGER DEFAULT 0,
    updated_at           INTEGER DEFAULT 0,
    consecutive_failures INTEGER NOT NULL DEFAULT 0,
    disabled_reason      TEXT
);
CREATE INDEX IF NOT EXISTS idx_automations_guild ON automations(guild_id, enabled);
CREATE TABLE IF NOT EXISTS automation_runs (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id      INTEGER NOT NULL,
    automation_id INTEGER NOT NULL,
    user_id       INTEGER,
    trigger       TEXT    NOT NULL,
    status        TEXT    NOT NULL,   -- ok | failed | rate_limited | duplicate
    detail        TEXT,
    dedupe_key    TEXT,
    created_at    INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_automation_runs_rule ON automation_runs(automation_id, created_at);
CREATE INDEX IF NOT EXISTS idx_automation_runs_guild ON automation_runs(guild_id, created_at);
CREATE UNIQUE INDEX IF NOT EXISTS idx_automation_runs_dedupe ON automation_runs(automation_id, dedupe_key) WHERE dedupe_key IS NOT NULL;

# HANDOFF

## Completed
- Stage 4A / Feature 01 — Automatic Punishment Escalation.
- Stage 4A / Feature 02 — Evidence attachments for moderation cases.
- Stage 4A / Feature 03 — Moderation appeal system.
- Stage 4A / Feature 04 — Moderator activity reports.
- Stage 4A / Feature 05 — Configurable warning expiration.
- Stage 4A / Feature 06 — Improved case history and management. (Stage 4A COMPLETE.)
- Stage 4B / Feature 01 — Expanded event tracking.
- Stage 4B / Feature 02 — Separate configurable logging channels (see CHANGELOG.md).
- Standalone feature — Moderation Audit Logs & Quick Actions (see CHANGELOG.md, FEATURE_STATUS.md, TEST_REPORT.md).

## Zyn Music — Stage 6 (capacity + health + report) — handoff
- ALL 6 STAGES DONE per the plan. Read `MUSIC_TEST_REPORT.md` first: it lists what is tested (fakes) and what still needs a live check.
- Suggested first live checks, in order: Lavalink reachable (`/v4/stats` in the dashboard health line) -> add 1 bot -> `/music play` in a test server -> idle modes -> 24/7 rejoin after restart.
- Tests: `test_musichealth.py` 47/47 (+ pool 75, manager 63, idle 45, dash 55, hub 34), `ui_smoke_music.py` 43/43; earlier suites unchanged.

## Zyn Music — Stage 5 (WebSocket monitor) — handoff
- Stages 1-5 DONE. Next: 6 capacity enforcement, node (Lavalink) health monitoring, resource monitoring, final test report. Do NOT start Stage 6 without approval.
- Hub: `utils/musichub.py`; endpoint `api_music_ws` in `web/server.py`; client `musicLive()` in `web/static/app.js`.
- Reverse proxies must pass WebSocket upgrades (Railway does). Without them the pages still work via Refresh.
- NOT tested with real aiohttp (not installable here): the endpoint was tested against a fake `WebSocketResponse`; the browser side against a fake `WebSocket`
  in real Chromium. First live check: open Music bots, start a song, watch the row change without refreshing.
- Tests: `test_musichub.py` 34/34, `ui_smoke_music.py` 41/41, plus all earlier suites.

## Zyn Music — Stage 4 (dashboard pages) — handoff
- Stages 1-4 DONE. Next: 5 WebSocket live monitor / 6 capacity enforcement, node health, final tests. Do NOT start Stage 5 without approval.
- Pool management is OWNER-ONLY on purpose (shared tokens + other servers' sessions). Set `OWNER_ID` (and optionally `MUSIC_ADMIN_IDS`) or nobody can open "Music bots".
- Pages: `PAGES.music` and `PAGES.musicbots` in `web/static/app.js`; API in `web/server.py` section "Zyn Music". Pool events (`pool.subscribe`) are ready for Stage 5.
- Tests: `test_musicdash.py` 55/55 (handlers with fakes), `ui_smoke_music.py` 27/27 (real Chromium, mocked API, desktop/tablet/phone), `ui_smoke_pages.py` 41/41 still passing.
- Not tested: real browser against the real server/OAuth session, real Discord/Lavalink.

## Zyn Music — Stage 3 (idle modes) — handoff
- Stages 1, 2, 3 DONE. Next: 4 management dashboard page / 5 WebSocket monitor / 6 capacity, node health, final tests. Do NOT start Stage 4 without approval.
- Idle engine lives in `utils/musicmanager.py` (section "idle behaviour"); read the rules there. `timer_scale` exists only so tests can shrink timeouts.
- Untested live: autoplay search (`MusicRunner.recommend`, YouTube mix then search), alone-in-channel detection (uses `voice_states`, no members intent needed;
  other pooled music bots are not counted as listeners, other bots/humans are).
- Behaviours to know: switching an idle server to mode B starts autoplay at once; changing the timeout restarts a running idle timer; with several sessions in one
  24/7 server only the newest channel is remembered as "home".
- Tests: `test_musicidle.py` 45/45, `test_musicmanager.py` 63/63, `test_musicpool.py` 75/75; earlier suites unchanged.

## Zyn Music — Stage 2 (assignment + playback) — handoff
- Stages: 1 pool core DONE / 2 assignment + playback DONE / 3 idle modes A-D behavior / 4 management dashboard page / 5 WebSocket monitor /
  6 capacity, node health, final tests. Do NOT start Stage 3 without approval.
- Where: `utils/musicmanager.py` (logic, fully tested with a fake backend), `utils/musicqueue.py`, `utils/musicbackend.py` (interface),
  `utils/musicrunner.py` (Discord clients + Lavalink/wavelink, UNTESTED), `cogs/music.py` (commands, UNTESTED).
- Needs to run: Lavalink v4 server, `LAVALINK_URI` / `LAVALINK_PASSWORD`, `pip install wavelink`, music bots invited to the server
  (permissions View Channel + Connect + Speak; `/music bots` prints status, `utils.musicpool.invite_url` builds the link), at least one bot added to the pool.
  There is no dashboard/command to ADD bots yet (Stage 4); until then add them from a Python shell with `bot.music_pool.add_bot(name, token)`.
- Known gaps: sessions whose queue ran dry stay open until `/music stop` (idle timeout / autoplay = Stage 3); capacity is checked at session start only;
  no node-health monitor (Stage 6); wavelink API usage (per-client Node, `Player(..., nodes=[node])`) is from documentation, not run - first thing to verify live.
- Tests: `python tests/test_musicmanager.py` 63/63, `test_musicpool.py` 75/75; earlier suites unchanged.

## Zyn Music — Stage 1 (pool core) — handoff
- Spec: ZYN MUSIC multi-bot architecture. Stages: 1 pool core (DONE) / 2 assignment + playback / 3 idle modes A-D behavior / 4 management dashboard page /
  5 WebSocket live monitor / 6 capacity, node health, final tests. Do NOT start the next stage without approval.
- Where: `utils/musicpool.py` (`MusicPool`, `Vault`), tables `music_bots`, `music_bot_events`, `music_sessions`, `music_config` in `schema.sql`.
- Needs: env `MUSIC_SECRET_KEY` (32+ random chars; losing it makes stored tokens undecryptable), optional `MUSIC_MAX_ACTIVE_BOTS` (default 5).
- Idle-mode rules: `idle_mode` is the source of truth; autoplay only exists in 24/7 modes (A<->B); C/D force autoplay off.
- Not done yet: no Discord connections, no commands, no dashboard routes/UI, no WebSocket, no Lavalink. Sessions table is unused until Stage 2.
- Tests: `python tests/test_musicpool.py` 75/75 (stubs, real SQLite). Earlier suites unchanged and passing. Not tested: live Discord, real bot tokens.

## Dashboard motion layer — handoff
- Where: `web/static/style.css` section "Premium interaction layer" (end of file) and `web/static/app.js` `star()` + the `FX` pointer
  controller (near the boot section). Stars are `span.star > span.star-idle > svg.star-art + i.star-sheen`, plus `i.star-hit`;
  `.star` keeps its old placement rules. Cards/panels get the class `is-hot` from `FX` (selector list `POP` in app.js and the
  matching selector list in the CSS). To add another container: add it to both lists.
- Tests (optional, need Playwright + Chromium, mocked API): `tests/ui_smoke_fx.py` (43), `tests/ui_smoke_pages.py` (41).
- Not verified: real GPUs / Safari / Firefox (only headless Chromium), real finger touch (emulated), long-session CPU on low-end hardware.

## Moderation Audit Logs & Quick Actions — handoff
- Where things live: `utils/modaudit.py` (audit-log attribution for kick/ban/unban/timeout/voice, no duplicates),
  `utils/modactions.py` (shared `revoke_ban` / `revoke_timeout` used by `/unban`, `/untimeout` AND the dashboard;
  case-list query; effective status), `utils/modlog.py` (`create_case` now stores source/status/ends_at/names/channel),
  `cogs/logs.py` (listeners), `cogs/tasks_cog.py` (60 s sweep: timeouts that ran out are marked `expired`, nobody blamed),
  `web/server.py` (`GET /cases` filters, `POST /cases/{n}/revoke`), `web/static/app.js|style.css` (Cases page).
- DB: additive migration in `database/db.py::_migrate_audit` (new `cases` columns, status backfill for old cases, unique
  index on `(guild_id, audit_entry_id)`), new table `web_actions` (every dashboard quick action, also denied ones).
- `moderator_id = 0` means "Unknown / unavailable" (never invented). Dashboard IDs travel as strings.
- Removed: the 4B-01 `timeout_removed` event (the untimeout case embed replaces it; `/eventos` now lists 11 events) and
  the legacy "Miembro aislado" embed. Legacy kick/ban/voice embeds are only posted when their log channel differs from
  the moderation channel (no double posts).
- Needs in Discord: bot permission **View Audit Log** (without it everything is logged as Unknown / unverified),
  **Ban Members** (unban), **Moderate Members** (timeouts). Bot role must be above the target for timeout removal.
- Live Discord was NOT tested (see TEST_REPORT.md). First thing to do after deploying: run the manual checklist there.

## Next feature (do NOT start without approval)
Stage 4B — Feature 03: Logging filters by role and channel (unchanged; waiting for explicit approval).

## Stage 4B Feature 02 tests
- py_compile on all files: pass. `python tests/test_logrouting.py`: 42/42 pass; all earlier suites still pass
  (40/33/33/38/36/57/34). Covers subcategory definitions, candidate resolution (own / inherit / muted / fallback),
  describe output, DB assignment, channel-permission check, real `send_log` with stub channels (inherit, own channel,
  deleted channel, no permission, muted, restored), and a scan that every literal `send_log` category is valid.
- NOT tested (needs live Discord): `/canaleslog` interactions and pagination, real channel permissions, which real
  gateway events reach which subcategory, command sync.
- Limitations: the web dashboard still edits only the 8 main categories (subcategories are Discord-only).
  `/setup` still creates one channel per main category. Muting only works for subcategories, not main ones (use
  `/config logs canal` with no channel to disable a main category). Logs from `tickets`, `apelaciones`, `voz` and
  case sanctions (`moderacion`) have no subcategories. No per-role/channel filters yet (Feature 4B-03).

## Stage 4B Feature 01 tests
- py_compile on all files: pass. `python tests/test_eventtrack.py`: 34/34 pass; earlier suites still 40/33/33/38/36/57.
  Covers event registry vs config.LOG_CATEGORIES, per-guild toggles (defaults, overrides, reset), emit routing and
  ignore handling, deduper, pure diff helpers (threads, scheduled events, voice server/stream).
- Static AST check: all listener names are valid discord.py events, none duplicated.
- NOT tested (needs live Discord): the listeners themselves (the cog is not importable with the discord stubs), real
  gateway payload shapes, audit-log attribution, `/eventos` interactions, command sync, embed rendering.
- Notes/limitations: AutoMod execution events are only delivered if the bot has Manage Server permission. Pins can
  not be told apart from unpins (Discord only sends the last pin time). Thread/scheduled-event edits compare
  before/after only when discord.py has them cached. Reaction add/remove individually are intentionally not logged
  (volume). Events are not stored anywhere searchable yet (Feature 4B-06). Still one shared channel per category
  (separate channels = Feature 4B-02).

## Feature 06 tests
- py_compile on all files: pass. `python tests/test_casemgmt.py`: 57/57 pass; Features 01-05 still 40/33/33/38/36.
  Real utils/casemgmt.py + db.py + schema.sql, stubbed discord.py/aiosqlite. Covers validation, migration of an old
  database, filters/pagination/server isolation, LIKE-wildcard and SQL-injection safety, edit permissions, audit trail,
  void/restore (admin only, double-void, concurrent voids -> one), log embed and log failure tolerance.
- Static AST check: describe/choices keys match command params.
- NOT tested (needs live Discord): `/casos` interactions, permission gating, embeds/pagination as rendered,
  updated `/caso` and `/historial` output, command sync.
- Limitations: voiding does not undo the punishment or delete a linked warn. Voided cases are still counted by
  `/modstats`, `/modreporte`, the dashboard and appeals (only `/userinfo`, `/historial` footer and `/casos` filters
  know about voiding). Only the reason is editable (not user/action/duration). Anti-spam/escalation cases can only be
  edited by admins. `/casos lista` shows the 200 most recent matches. No dashboard page.

## Feature 05 tests
- py_compile on all files: pass. `python tests/test_warnexpiry.py`: 36/36 pass; Features 01-04 still 40/33/33/38.
  Real utils/warnexpiry.py + utils/escalation.py + db.py + schema.sql, stubbed discord.py/aiosqlite. Covers
  validation, migration of an old database (column added, old warning intact/active, idempotent reconnect),
  off by default, expiry pass (per-user counts, per-server isolation, nothing deleted, idempotent), concurrent passes
  (each warning reported once), changing/disabling the period, escalation ignoring expired warnings (no punishment
  from expiry), log embed on/off, sweep_all without a cached guild.
- Static AST check: describe keys match command params.
- NOT tested (needs live Discord): `/expiracion` interactions and permission gating, `/warns` and `/warn` embeds as
  rendered (Discord timestamps), the 10-min task running in the real bot, log channel delivery, dashboard UI.
- Limitations: the period is global per server and applies retroactively to existing warnings (the command says how
  many are affected). Expiry is computed from the warning's creation date; there is no per-warning override.
  Expired warnings are still removed by `/clearwarns` / `/delwarn`. Anti-spam warns that create no `warns` row are
  unaffected (as before). Expiry creates no moderation case (only the optional log embed). Appeals that accept a
  warn case may still delete an already-expired warning. The dashboard JS does not yet display `expired_at`.

## Feature 04 tests
- py_compile on all files: pass. `python tests/test_modreports.py`: 38/38 pass; Features 01-03 still 40/33/33.
  Real utils/modreports.py + db.py + schema.sql, stubbed discord.py/aiosqlite. Covers period boundaries (1/30/365d),
  per-server isolation, bot-vs-human separation, appeals/evidence attribution, ranking, inactive staff, empty data,
  CSV structure and formula-injection escaping.
- Static AST check: describe keys match command params.
- NOT tested (needs live Discord): the embeds as rendered, `/modreporte` interactions and permission gating,
  CSV attachment upload, `role.members` for the inactive-staff list (needs the Members intent, already enabled).
- Limitations: counts come from the cases table, so punishments that never create a case (e.g. `/purge`, role
  commands) are not included; warns deleted later still count via their case. Inactive-staff list needs
  `/config staff` set and only considers members holding that role. Embed shows the top 10; the CSV has everyone.
  No dashboard page.

## Feature 03 tests
- py_compile on all files: pass. `python tests/test_appeals.py`: 33/33 pass; Features 01 (40) and 02 (33) still pass.
  Real utils/appeals.py, modlog.py, db.py, schema.sql with stubbed discord.py/aiosqlite. Covers validation, window,
  limits, ownership, duplicate/concurrent submit and resolve, accept->unban/untimeout/unwarn, deny, Forbidden/NotFound,
  DM button only on appealable actions when enabled, old-database migration.
- Static AST check: all describe/choices keys match command params.
- NOT tested (needs live Discord): the DM button -> modal -> submit flow, DynamicItem registration/persistence after
  restart, command sync, real unban/untimeout, DMs. The DM button relies on the same DynamicItem pattern as the
  existing ticket buttons.
- Limitations: warn-undo matches the warning by user + moderator + creation time (+-120s) because warns are not
  linked to case numbers; if none matches, the appeal is still accepted and says so. Appeals created before enabling
  have no button (use /apelar). Kicks/softbans are not appealable. No dashboard page. Escalation cases appear
  appealable like any other case.

## Feature 02 tests
- py_compile on all files: pass. `python tests/test_evidence.py`: 33/33 pass (real utils/evidence.py,
  db.py, schema.sql; stubbed discord.py/aiosqlite). `tests/test_escalation.py` still 40/40.
- Static AST check: every `describe/choices` key matches a real command parameter.
- NOT tested (needs live Discord): real attachment upload/download, `/evidencia` interactions,
  command sync with the new optional `evidencia` option, discord.File re-upload in `/evidencia ver`.
- Limits: evidence lives on the bot's disk. On Railway the filesystem is ephemeral unless a volume is
  mounted on `data/`, so evidence is lost on redeploy without one (same applies to the existing bot.db).
- Not yet: evidence on /softban, /unban, escalation cases, or in the web dashboard.

## Feature 01 tests (earlier)
## Tests performed (sandbox had NO network, NO discord.py, NO aiosqlite)
- `python -m py_compile` on every .py file: pass.
- `python tests/test_escalation.py`: 40/40 pass. It runs the REAL `utils/escalation.py`,
  `utils/modlog.py`, `database/db.py` and `schema.sql`, but with stubbed discord.py
  and a sqlite3-backed aiosqlite shim. Covers rule validation, threshold selection,
  no-duplicate application, concurrency, re-arming, failures (hierarchy, Forbidden,
  owner), kick, tempban -> temp_actions, and migration of an old database.
- NOT tested (needs a live Discord server + real discord.py): slash command
  registration/sync, the `/escalada` interaction flow, real timeout/kick/ban calls,
  log-channel embeds, DMs, dashboard.

## Known limitations
- Only `/warn` triggers escalation. Anti-spam "warn" actions create cases but not
  `warns` rows (existing behavior), so they do not count.
- A FAILED escalation (e.g. bot role too low) is not retried at the same threshold
  until the user drops below it and re-arms, or reaches a higher threshold.
- Escalation re-arms lazily, on the user's next `/warn`.
- Dashboard has no escalation page yet (commands only).

## Next feature (do NOT start without approval)
Stage 4B — Feature 03: Logging filters by role and channel.

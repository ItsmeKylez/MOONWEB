# CHANGELOG

## Theme Stage 7D: final checks (2026-12-06)
- Test-only: `ui_smoke_fx` hover-glow check now expects the violet glow. No product code changed. All 46 backend and 30 UI suites pass locally (mocked API, stubs). Not live Discord/Railway.

## Test fix: ui_smoke_activity timing (2026-12-06)
- Live poll is turned off during the member-ID filter checks (test only). 171/171 twice. No product code changed.

## Feature 6, Stage 6D: Automation run history page (2026-12-06)
- NEW dashboard page "Run History" (sidebar group "Automation", file `web/static/automation-runs.js`): "Needs attention" (rules that are off with a reason or have failed runs in a row, incl. the auto-disable message), 24 h counts (done / failed / skipped by limit), filters (automation, result), paged table (when, automation, member, event, result, details), Refresh. Read-only; needs `automations.view` (Moderator and up).
- `GET /mod/automations/runs` extended (additive): `status` filter (ok | failed | rate_limited, else 400), strict `page` / `rule` validation (400), plus `rules` (health of every rule), `names` (display names of members still in the server), `counts_24h`, `auto_disable_after`. Guild-scoped; no schema change, no new capability, no writes.
- Tests: test_automation_live 95 (+12), NEW ui_smoke_autoruns 60 (3 widths). Local only, not live Discord.

## Feature 6, Stage 6C: Automations builder page (2026-12-06)
- NEW dashboard page "Automations" (sidebar group "Automation"): list, plain-language sentences, builder form, preview, save-as-off, confirmed turn-on, turn-off, delete. View-only for Moderators.
- `GET /mod/automations` also returns `picker` (managers only), `names` and `max_note` / `max_name`. No new routes, no schema change.
- Tests: ui_smoke_automations (138 checks, 3 widths), test_automation_live 83. Local only, not live Discord.
- Known: ui_smoke_activity has one timing-sensitive check that also fails on r9 (Live poll vs test window).

## Feature 6, Stage 6B: real automation actions + API (2026-12-06), NO UI yet
- NEW `utils/automation_exec.py`: executors add_role / remove_role (both through `selfservice.role_block_reason`; optional timer via the existing temp roles), send_dm (fixed text + "automatic message" footer, no mentions, closed DMs = Skip), post_message (allowed_mentions none, bot must view+send), add_note (as the bot). `check_references` (roles/channels exist and are allowed) runs on save, enable and preview. `run_event` builds facts and dispatches; `make_hook` schedules it. Loop guard: every automation-made role change is marked BEFORE it happens (including the verified event when the verification role is given).
- NEW `cogs/automations.py` (in `bot.py` after membertrack): registers the hook, prunes runs every 6 h. `utils/membertrack.py`: `EVENT_HOOKS` called after every stored join / verified / role_add / role_remove (a failing hook never breaks recording; events older than 5 min, bots and members who left never trigger).
- `utils/automation.py`: `Skip` exception (not a failure, later actions still run). `utils/modperms.py`: `automations.view` (moderator), `automations.manage` (admin, LOCKED). `utils/modauditlog.py`: action `automation_change` (ids, names, types only, never message text).
- API (`web/modapi.py`): GET `/mod/automations`, GET `/mod/automations/runs`, POST `/mod/automations/preview` (read only), POST `/mod/automations`, PUT/DELETE `/mod/automations/{id}`, POST `.../enable|disable`. Rules are saved disabled; edit turns off; enable re-checks references; ids go out as strings.
- Tests: NEW `tests/test_automation_live.py` (80 checks, fakes). `test_automation_engine` still 74. All backend suites 0 failures; ui_smoke_staff 72, modnav 37, members 120 unchanged.

## Feature 6, Stage 6A: automation engine, NO real actions, NO UI, NO API (2026-12-06)
- NEW `utils/automation.py`: strict validator for a fixed vocabulary (triggers member_joined / member_verified / role_added / role_removed; conditions has_role, lacks_role, account_older_than_days, joined_within_days, invite_code_is; actions add_role, remove_role, send_dm, post_message, add_note; no kick/ban/timeout), storage helpers (rules always saved DISABLED, max 20 per server, edit turns a rule off, stored JSON re-validated at enable and at run), loop guard (`mark_own` / `is_own`, 60 s, no chains), dedupe per event key, rate limits (30 runs/h per rule, 60/min per server, counted in the DB so they survive restarts), auto-disable after 5 failures in a row, side-effect-free dry run (`process_event` without executors) and `preview` over stored `member_events`.
- Schema (additive, `CREATE TABLE IF NOT EXISTS`): `automations`, `automation_runs`. Rollback: drop both tables. Checked: connecting twice to the same file is fine.
- NOT wired into the bot, the web API or the UI; no capability or audit action added yet (6B). Nothing can change Discord.
- Tests: NEW `tests/test_automation_engine.py` (74 checks, fakes only).

## Feature 4, Stage 4E: select members and hand them to Moderation Actions (2026-12-06)
- UI only, no backend or schema change. "Select members" button on Member Intelligence (only with capability `actions.high`): checkboxes for people in the server now (never bots), max 25, bar with count, Clear and "Take action on N selected" which opens `#/{gid}/mod-actions?ids=a,b,c`.
- Moderation Actions only PRE-FILLS the member chips from `ids` (junk/duplicate ids dropped, max 25, names via sessionStorage when available). Preview, hierarchy / bot-permission checks, `confirm_count`, bulk rule and audit are the existing `utils/modexec.py` flow; the server re-validates every id.
- Bug found by the new test and fixed: `.mb-bar{display:flex}` overrode `hidden` (bar showed before select mode). Fix: `.mb-bar[hidden]`.
- Files: MODIFIED `web/static/mod.js`, `web/static/style.css`; NEW `tests/ui_smoke_memberbulk.py` (51 checks, mocked API, 1440/768/390). Bulk DM reminder (4E-2) NOT built.

## Feature 4, Stage 4D-b: CSV export of member lists (2026-12-06)
- "Download CSV" on Member Intelligence for six lists of people in the server now (bots excluded). Admin-only locked capability `members.export`, 8 whitelisted columns, formula-injection guard, 20,000-row cap, audited as `members_export`. No schema change. Tests: `test_memberexport` 39, `ui_smoke_memberexport` 69; all other suites re-run and passing.

## Feature 4, Stage 4C: onboarding progress (2026-12-06)
- Member page "Getting Started" (own checklist from current roles) and staff card "Members still onboarding" on the Onboarding page. New read-only routes `/me/onboarding` and `/mod/onboarding/progress` (cap `onboarding.view`). No schema change. Tests: `test_onboarding_progress` 39, `ui_smoke_onboardprogress` 102; all other suites re-run and passing.

## Feature 4, Stage 4B: Onboarding page (2026-12-06)
- New dashboard page "Onboarding" (new sidebar group "Members"): view for Moderators, edit for Administrators, unsafe roles greyed out with the reason, Save / Discard. UI only (uses the 4A API). Tests: `tests/ui_smoke_onboarding.py` (63). Three old UI tests had their expected sidebar-group list updated to include "Members".

## Feature 4, Stage 4A: onboarding roles, backend only (2026-12-06)
- New API `GET/PUT /mod/onboarding`: several join roles, roles given only after verification, roles taken away after verification. Admin-only edit (locked capability `onboarding.manage`), Moderator can read (`onboarding.view`). Every given role passes the one safety rule; audited as `onboarding_change`.
- New table `onboarding_roles` (additive); first join role stays in `guild_config.autorole` so `/autorole` keeps working. One-line hooks in `cogs/welcome.py` and `cogs/verification.py`. No dashboard page yet (stage 4B). Tests: `tests/test_onboarding.py` (55).

## Feature 4, Stage 4D-a: read-only member list filters (2026-12-06)
- Member Intelligence: new filters "No roles", "Default avatar", "Not verified" (people in the server now, bots excluded; "Not verified" needs a verification role to be set up, else a clear 400). No writes, no schema change. New `tests/test_memberlists.py` (14); `tests/ui_smoke_members.py` 114 -> 120. Files: `utils/memberintel.py`, `web/modapi.py`, `web/static/mod.js`.

## Feature 5, Stage 5E-b: list and cancel temporary roles (2026-12-06)
- `GET /mod/temp-roles` (roles.view) and `POST /mod/temp-roles/{id}/cancel` (actions.high, audited, the role stays). Roles page: new "Temporary roles" section with a Cancel timer button. No schema change. New `tests/test_temproles_api.py` (24) and `tests/ui_smoke_temproles.py` (45).

## Feature 5, Stage 5E-a: temporary roles (2026-12-06)
- "Add a role" in Moderation Actions takes an optional duration; new table `temp_roles` (additive), new `utils/temproles.py`, new 60 s loop `expire_temp_roles` in `cogs/tasks_cog.py` takes the role back and audits it. Removing the role by hand cancels the timer. Role safety checks unchanged. New `tests/test_temproles.py` (28).

## Feature 5, Stage 5C-link: "Change this role" (2026-12-06)
- Roles page: link per role (not @everyone, not integration roles; only with `actions.high`) to Moderation Actions with the action and role pre-filled. UI only; no backend, schema or route change. Nothing is sent until the usual Preview + confirm.
- New `tests/ui_smoke_rolelink.py` (51 checks, mocked API). Files: `web/static/roles.js`, `web/static/mod.js`, `web/static/style.css`.

## Feature 5, Stage 5C-lite: Members with this role (2026-12-05)
Read-only `GET /mod/roles/{rid}/members` (cap `roles.view`) and a Members view on the Roles page (search, paging, profile links, incomplete-cache note). No schema change, nothing written. Role grant/remove already exists in Moderation Actions (`role_add`/`role_remove`), so it was not rebuilt. New `tests/test_rolemembers.py` (29 checks); `tests/ui_smoke_roles.py` now 132 checks. Not tested on live Discord.

## Feature 5, Stage 5B: Roles page (2026-12-05)
New read-only dashboard page "Roles" (sidebar group Roles) over `GET /mod/roles`: summary, risk list with severity filter, role list with search and 8 filters. UI only; no backend or schema change. Needs cap `roles.view`. New `web/static/roles.js`, `tests/ui_smoke_roles.py` (81 checks, mocked API); three nav-group assertions updated. Not tested on live Discord.

## Gap closing, Stage 3: multi-channel announcements (2026-12-05)
One announcement can post to up to 10 channels with per-channel status, errors and retry-only-the-missing. New additive table `announcement_targets`; old single-channel announcements keep working. Updated `utils/announcements.py`, `cogs/announcements.py`, `web/modapi.py`, `web/static/announcements.js`, CSS; new `tests/test_annmulti.py`, `tests/ui_smoke_annmulti.py`. See HANDOFF.md.

## Gap closing, Stage 2: Role Panels page (2026-12-05)
Dashboard page `ss-panels` (Self-Service group) to build, preview, publish, re-publish, unpublish and delete role panels, on top of the Stage 1 API. New `web/static/panels.js`, `.pn-*` CSS, nav item; staff only (`panels.view` / `panels.manage`). Tests: ui_smoke_panels 132; all other UI and backend suites equal the baseline.

## Gap closing, Stage 1: Self-Service role panel editor, backend (2026-12-05)
Dashboard API to create, edit, publish, unpublish and delete Self-Service role panels (they are the existing role menus; no schema change). New `utils/rolepanels.py`, 7 routes under `/mod/panels`, `RoleMenus.publish_menu/unpublish_menu` in `cogs/rolemenu.py` (slash commands untouched), caps `panels.view` (moderator) / `panels.manage` (admin, locked), audit action `panel_change`. New roles must pass the Self-Service role safety rules. No UI yet (Stage 2). Tests: test_rolepanels 74; every other suite equals the baseline. See HANDOFF.md for a pre-existing safety gap in `RoleMenus.apply` that was reported, not changed.

## Feature 3: Announcement Manager (2026-12-01)
Staff write an announcement (embed: title, text, colour, optional https image, optional mention of a role, @everyone or @here), keep it as a draft, schedule it or send it now to a text channel. Backend: `utils/announcements.py`, `cogs/announcements.py` (30 s DB-driven scheduler, restart-safe; a schedule missed by more than 1 h is marked Failed, never posted late), 8 routes under `/mod/announcements`, table `announcements` (additive), caps `announcements.view` (moderator) / `announcements.manage` (senior) / `announcements.everyone` (admin, locked), audit action `announcement_change`. UI: sidebar group Announcements (`web/static/announcements.js`): list with status chips, editor with live approximate Discord preview, schedule in the viewer's timezone, confirm before sending, read-only views. Sent announcements are final (the Discord message is never edited or deleted from here). Tests: test_announcements 94, ui_smoke_announcements 183; all other suites equal the baseline.

## Feature 2: Server Activity Feed (2026-12-01)
Added a staff-only chronological feed built at read time from member_events, cases, tickets and the new table `activity_events` (channel / role / invite changes, kept 90 days). Backend: `utils/activityfeed.py`, `cogs/activityfeed.py`, GET `/mod/activity` and `/mod/activity/summary` (capability `activity.view`, default readonly). UI: sidebar group Activity > Server Feed (`web/static/activity.js`): summary, 24 h chart, category and member filters, live polling, load older. Fixed a Feature 1 boot race in `app.js` (pages could be routed before mod.js/ss.js registered). No existing table changed; no message text stored. Tests: activityfeed 58, ui_smoke_activity 114; all other suites equal the documented baseline.

## Feature 1: Self-Service Panel (2026-12-01)
Added member self-service (profile, self-assignable roles from role menus, requests with staff queue, preferences, own moderation record and appeals). New tables selfservice_prefs, member_requests; new cap requests.handle; API /me/* and /mod/requests. See HANDOFF.md.

# Changelog

## Moderation V2 — Phase 8: final regression and documentation
New (docs only, no source code changed): `FINAL_TEST_REPORT.md`, `MODERATION_V2_DEPLOYMENT.md`, `PROPOSED_test_string_updates.diff.txt` (not applied).
- Full re-run of all backend and browser suites; results and explanations in `FINAL_TEST_REPORT.md`.
- Proved that the six older failing suites fail only because their expected text is still Spanish; with updated wording all six pass fully.
- Proved that applying the schema twice to a pre-V2 database adds exactly 15 tables and leaves old rows unchanged.
- Deployment guide, permissions list, the 15 tables, rollback options and a first live-check checklist.

## Moderation V2 — Phase 7b: Lockdown with saved snapshots, slowmode, new-member restriction
New: `utils/lockdown.py`, `tests/test_lockdown.py`, `tests/ui_smoke_lockdown.py`. Changed (additive): `database/schema.sql` (`lockdown_snapshots`, `newmember_restriction`), `cogs/moderation.py`, `cogs/antiraid.py`, `cogs/tasks_cog.py`, `utils/modexec.py`, `utils/modperms.py`, `utils/modauditlog.py`, `web/modapi.py`, `web/static/mod.js`, `web/static/app.js`, `web/static/style.css`.
- Fixed: unlocking used to reset @everyone's send permission to neutral in every channel, which made read-only channels writable. The bot now saves each channel's previous value when it locks and puts exactly that back (anti-raid, panic mode, `/lockdown`, `/lock`, `/unlock` and the dashboard all use it).
- New Moderation → Lockdown page: lock/unlock the server or one channel (confirm dialog, optional reason), see what each locked channel had before, per-channel slowmode, anti-raid summary, and a timed new-member restriction (quarantine role for N minutes after joining).
- Lock/unlock and slowmode need the existing `lockdown.use` capability (Senior); the new-member restriction needs the new locked `raid.manage` (admin). Every change is in the moderator audit log.
- A lockdown that was active before the upgrade has no snapshots: automatic unlocks do nothing, `/lockdown off` keeps the old reset behaviour.
- Rollback: `DROP TABLE lockdown_snapshots; DROP TABLE newmember_restriction;`

## Moderation V2 — Phase 7a: AutoMod per-rule management
New: `utils/automod.py`, `tests/test_automod.py`, `tests/ui_smoke_automod.py`. Changed (additive): `database/schema.sql` (`automod_rules`), `cogs/antispam.py`, `web/modapi.py`, `web/static/mod.js`.
- Moderation → Auto Moderation is now a real page: master switch plus 12 rules, each with on/off, limit, action (add points / delete / warn / time out), custom points, exempt roles and channels, and its own log channel.
- A rule you never edit keeps following the server-wide Anti-spam settings, so existing servers behave exactly as before. "Reset to server-wide" removes an override.
- Writes need the locked `automod.manage` capability (admin) and are recorded in the moderator audit log with before/after values.
- Rollback: `DROP TABLE automod_rules;` (the old engine path never reads it).

## Moderation V2 — Phase 4: Message Manager
New: `utils/msglog.py`, `utils/msgmanage.py`, `cogs/msglog.py`, `tests/test_msglog.py`, `tests/ui_smoke_messages.py`. Changed (additive): `database/schema.sql` (`msglog_settings`, `messages_log`), `bot.py` (loads the cog), `utils/modperms.py` (`messages.preserve`, `messages.settings`), `utils/modauditlog.py` (3 actions), `web/modapi.py` (7 endpoints + profile `message_log`), `web/static/mod.js`, `web/static/style.css`, tests `ui_smoke_members.py` / `ui_smoke_modnav.py`.
- Opt-in message log (OFF by default, 14-day retention, 1-90), text only (attachment names/sizes, never files), bots / ignored channels skipped.
- Message Manager page: search/filter, save as evidence, delete selected, purge by filter. Every deletion saves the text first, asks for a reason, can link an existing case, and is written to the append-only audit log. Per-message results are reported honestly.
- Member profile Messages tab shows the latest recorded messages.

## Moderation V2 — Phase 3b: Cases v2, Warnings v2, escalation settings (UI)
- Cases: case detail page (`#/<guild>/cases/<n>`: related cases, append-only notes, evidence download, change history, edit reason / void / restore), staff-accessible list via `/mod/cases`, CSV/JSON export.
- Warnings: state filter, expiry column, removal with required reason, escalation + expiry settings panel (admin-only editing).
- Staff (non-admin) can now open Cases and Warnings. Additive only; old `/cases` and `/warns` routes unchanged.

## Moderation V2 — Phase 3a: shared action executor + Moderation Actions page

New: `utils/modexec.py`, `tests/modfakes.py`, `tests/test_modexec.py`, `tests/test_modactions_api.py`, `tests/ui_smoke_actions.py`. Changed: `web/modapi.py` (4 routes), `web/static/mod.js`, `web/static/style.css`,
`utils/modlog.py` (`unquarantine`, `force_dm`), `utils/modauditlog.py`, `utils/modactions.py`, `tests/ui_smoke_modnav.py`.
- 17 actions with preview (dry run), server-side re-checks (tier, bulk, hierarchy, bot perms), confirmation, stale-preview guard, DM toggle, per-member results. Not tested against live Discord.

## Zyn Music — Stage 6: capacity, resource + audio-node health, final report

New: `utils/musicmonitor.py`, `tests/test_musichealth.py`, `MUSIC_TEST_REPORT.md`. Changed: `utils/musicrunner.py`, `utils/musicmanager.py`, `utils/musicbackend.py`
(+`lavalink_nodes()`), `utils/musicpool.py` (capacity level), `utils/musichub.py`, `cogs/music.py`, `web/server.py`, `web/static/app.js`, `.env.example`, `tests/ui_smoke_music.py`.
- Capacity: never runs more bots than `MUSIC_MAX_ACTIVE_BOTS`; extra enabled bots wait offline and start when a slot frees (disable / remove / crash); sessions are capped
  too. Capacity level ok / warning (>=80%) / full, shown on the dashboard.
- Audio node health: every 30 s each Lavalink node is probed (`/v4/stats`: latency, players, CPU, memory). healthy / degraded / down (3 consecutive failures).
  Down: running sessions are released, new requests get a clear message and no bot is claimed; 24/7 servers reconnect by themselves when the node returns.
  Degraded: bots on the failing node are skipped.
- Host resources (stdlib, container memory + load): warning at 85%, critical at 95% (`MUSIC_MEM_WARN_PCT` / `MUSIC_MEM_CRITICAL_PCT`); critical pauses NEW sessions only.
- Horizontal scaling of the audio side: `LAVALINK_NODES=uri|pw,uri|pw` spreads bots over the least-loaded node.
- Dashboard: audio status line, latency, players, host memory/CPU, capacity + warnings (live); server admins see only the reason when music is refused.
- `MUSIC_TEST_REPORT.md`: spec checklist with honest status + everything NOT tested.

## Zyn Music — Stage 5: real-time WebSocket monitor

New: `utils/musichub.py`, `tests/test_musichub.py`. Changed: `web/server.py` (`GET /api/music/ws`, Origin check, closes sockets on shutdown, no header rewrite on
streamed replies), `web/static/app.js` (live helper; both music pages now update by themselves), `tests/ui_smoke_music.py`.
- Events pushed with no refresh: bot connects / disconnects / errors, bot added / removed / enabled / disabled, joins / leaves a voice channel, playback starts /
  pauses / stops, track changes, queue + volume changes, idle-mode / settings changes, bot becomes available / occupied.
- Design: the socket only says "something changed"; the page re-reads its normal REST view (debounced 200 ms). Authorization therefore lives in one place.
- Scoping: bot owner (`?scope=pool`) sees everything; a server admin (`?guild=<id>`, same permission check as every guild route) only gets events of THEIR server.
  Other servers' activity and pool-level changes reach them as an anonymous `bots_changed` (no ids, titles, errors) so availability stays accurate.
- Safety: cross-site WebSocket hijacking blocked (Origin must be our own), max 4 sockets per user / 200 total, slow clients dropped (queue 100 -> close 1013),
  dead sockets forgotten, heartbeat 25 s, client messages ignored, no tokens in any payload.
- Client: reconnects with back-off (1 s -> 15 s) and re-reads after every reconnect, so a missed event cannot leave stale data; shows Live / Reconnecting;
  Refresh button still works if WebSockets are blocked by a proxy; the add-bot form is never wiped by live updates; sockets close on navigation / sign-out.

## Zyn Music — Stage 4: dashboard pages (Music settings + Music bots)

Changed: `web/server.py` (routes + handlers; `/api/session` now returns `music_admin`), `web/static/app.js`, `web/static/style.css`, `.env.example`.
New: `tests/test_musicdash.py`, `tests/ui_smoke_music.py`. No existing page or endpoint changed behaviour.
- **Music settings** (any server admin, per server): idle mode A-D, idle timeout, default volume, DJ role, preferred bot; shows only THIS server's live
  sessions and bot availability (no tokens, no Discord ids, nothing from other servers). Same save-bar flow as the other settings pages.
- **Music bots** (bot owner + `MUSIC_ADMIN_IDS` only; server admins get 403 and no menu entry): add bot (name + token), enable/disable, replace token, remove
  (with force if playing), status/availability, last error, current playback (server, channel, track), connection history, capacity + setup warnings.
- Tokens: sent once over POST, encrypted server-side, never returned (only `token_masked`); not logged; the field is a password input and is cleared after saving.
- Disabling / removing a bot ends its session first. Values are validated by the same pool rules as the Discord commands; invalid saves write nothing.
- Page data is refreshed with a Refresh button. Live WebSocket updates are Stage 5.

## Zyn Music — Stage 3: idle behaviour (modes A-D, autoplay, 24/7 restore)

Changed: `utils/musicmanager.py` (idle engine), `utils/musicrunner.py` (autoplay search, "alone in channel" detection), `utils/musicbackend.py`,
`utils/musicpool.py`, `database/schema.sql` + `database/db.py` (new column `music_config.always_channel_id`, migrated automatically), `cogs/music.py` (`/music idle`).
New: `tests/test_musicidle.py`.
- Mode A always connected: no timer, `/music stop` clears the queue but stays. Mode B: A + autoplay (related track when the queue runs dry; user requests
  always go first; no repeats of the last 20; failures leave the bot connected and idle; explicit `/music stop` never triggers autoplay).
- Mode C: leaves `idle_timeout` seconds after playback ends; a new song cancels the timer. Mode D (automatic): like C, and also leaves `idle_timeout` s after the
  last human left its voice channel, even mid-song.
- Settings apply live to running sessions (`settings_changed` event); changing one server never touches another.
- 24/7 servers remember their voice channel and rejoin after a restart or when a bot comes back online (`restore_247`).
- `/music idle mode [timeout]` (admin) until the Stage 4 dashboard page exists.

## Zyn Music — Stage 2: assignment + playback

New: `utils/musicqueue.py`, `utils/musicbackend.py`, `utils/musicmanager.py`, `utils/musicrunner.py`, `cogs/music.py`,
`tests/test_musicmanager.py`. Changed: `utils/musicpool.py` (invite helper), `bot.py` (loads `cogs.music`), `.env.example`, `requirements.txt` (+wavelink).
- Dynamic assignment: free = enabled + online + no active session + present in the server. Order: server's preferred bot, then least recently used.
  Clear errors: none configured / all disabled / all offline / all busy / none in this server (with invite links) / host capacity reached.
- Manual assignment (admins): `/music play query bot:<name>`; refuses disabled / offline / busy / not-in-server bots.
- Claims are atomic (DB unique indexes + allocation lock): concurrent requests never double-book a bot or a voice channel.
  Failed connects fall through to the next candidate and are written to that bot's history.
- Independent sessions: own voice connection, queue (max 500, loop off/track/queue, move/remove/shuffle), volume (starts at the server default).
- Isolation: every control call checks the guild id; another server's session is refused and never reaches the backend.
- Release: `/music stop` leaves and frees the bot (stays connected only if the server is in 24/7 mode A/B); voice lost / bot offline closes the session;
  stale `active` sessions are closed at startup.
- Commands: `/music play skip stop pause resume volume loop queue bots`. DJ role respected (admins always allowed).
- Events emitted for the Stage 5 monitor: session_started/ended, track_started, queue_updated, playback_paused/stopped.
- Audio engine: Lavalink v4 via wavelink; one discord.py client per music bot (`MusicRunner`). Off unless `LAVALINK_URI` is set.

## Zyn Music — Stage 1: bot pool core (no Discord connections yet)

New: `utils/musicpool.py`, `tests/test_musicpool.py`. Changed: `database/schema.sql` (4 new tables, additive), `database/db.py` (`music_config`
registered as a per-guild config table), `bot.py` (creates `bot.music_pool`), `requirements.txt` (+cryptography), `.env.example`.
Nothing existing was modified in behavior (moderation, logs, tickets, dashboard untouched).
- Pool registry: add / remove / enable / disable / list music bot identities. No hardcoded maximum.
- One token = one identity: duplicates rejected by keyed HMAC and by the bot user id inside the token; the main Zyn token is rejected.
- Tokens are Fernet-encrypted at rest with `MUSIC_SECRET_KEY`; the public view only has `token_masked` (last 4). `get_token()` is internal-only.
- Status + availability (disabled / offline / available / occupied), bounded connection/error history (200 per bot), capacity summary
  (`MUSIC_MAX_ACTIVE_BOTS` is the host limit, separate from how many bots are registered).
- Per-server settings (`music_config`): idle mode A/B/C/D, 24/7, autoplay, idle timeout (10-86400 s), default volume (0-100), DJ role, preferred bot.
  Validated, atomic (an invalid change writes nothing), isolated per guild.
- Sessions table with unique indexes: one active session per bot and per voice channel.
- Event hook (`pool.subscribe`) for the Stage 5 WebSocket monitor.

## Dashboard — premium metallic stars + interactive pop-up effects (front end only)

Files changed: `web/static/app.js`, `web/static/style.css` (+ new optional tests). Backend, Discord integration, moderation,
audit logs, quick actions, layout, colors, typography and navigation are untouched.

**Metallic stars**
- Original artwork kept exactly (same path, gradients, silver look, size and placement). Idle: gentle float, slow rocking
  rotation (about +/-10 degrees; a full 360 would spin the painted highlights), slow metallic brightness breathing, an
  occasional light sweep across the metal and an occasional soft glow pulse. Every star has its own timing.
- Hover (mouse only): scale 1.18, rises about 5% of its height, stronger glow + brightness, tilts toward the cursor (max 14 degrees),
  a soft reflection that follows the cursor (clipped to the star's silhouette), spring-like easing. Leaving springs back to
  rest and the idle motion continues (it never stopped).
- Stars still ignore the mouse below 761 px wide and on touch screens, so they can never sit on top of text or buttons.

**Cards & panels** (protection cards, stat cards, server cards, feature cards, settings panels, tables)
- Small cards: lift 5 px, scale 1.02, glowing border, deeper shadow, soft cursor-following radial light, very light tilt
  (about 1.8 degrees max; was about 4 degrees). Big panels (settings groups, tables) stay calmer: 3 px, scale 1.004.
- Hover state is a class set by one pointer controller with 10 px of hit-slop, so a lifted card does not flicker when the
  cursor rests on its edge.

**Buttons**: hover scale 1.035, shine sweep on all buttons (was primary only; now transform-based instead of animating `left`),
press-down (scale .96), spring transitions. Existing ripple kept. No sticky hover on touch.

**Background**: existing monochrome grid + drift kept; added a second, slower drifting light against it. The cursor light now
moves with `translate` on its own layer instead of repainting a full-screen gradient.

**Quality**: only transform/opacity animations (individual `translate` / `rotate` / `scale` properties so idle, hover and tilt never
fight over one property); one pointer listener (rAF-throttled, mouse/pen only); zero layout shifts; `prefers-reduced-motion`
disables idle loops, pop, tilt, light and pointer tracking.
Removed (replaced, not duplicated): old `floaty`/`twinkle` star animations, old `:hover` card transforms, old 4-degree tilt,
`shine` keyframes, old pointermove/pointerout handlers.

## Moderation Audit Logs & Quick Actions (standalone feature)

**Who did what, to whom, and why**
- Kicks, bans/unbans, timeouts applied/removed and **forced voice disconnects** are identified through the Discord audit
  log and stored as cases: member (name + ID), moderator (name + ID), reason, date/time, server, case number; bans show
  permanent/temporary; timeouts store expiry and real duration; voice disconnects store the original voice channel.
- Works for Zyn commands, Discord's native moderation UI and other bots. A member leaving is NOT a kick unless the audit
  log has a matching kick entry; a voice exit is NOT an admin disconnect unless a matching `member_disconnect` entry
  exists (moves, voluntary exits, lost connections and "no permission" are told apart). No match / no permission =
  **Unknown / unavailable**, never a guess. A timeout that runs out is marked *expired* with no moderator.
- No duplicates: audit entries are stored (unique per server) and actions already recorded by Zyn Bot are recognised.
- Case embeds in the moderation log channel show moderator, reason, duration/expiry, voice channel and origin
  (audit log / dashboard).

**Dashboard (Cases page, improved in place)**
- Columns: action, member, moderator, reason, duration, date/time, case number, status (active / expired / reverted / ended).
- Filters: member (name or ID), moderator (incl. Unknown), action, status, date range; search; pagination (25/page).
- **Unban** and **Remove timeout** buttons appear only while the punishment is active; confirmation + optional reason;
  real Discord call; new `unban` / `untimeout` case recorded under the dashboard user (not the bot); list refreshes.
  Kicks show "Can't be undone" (no fake Unkick; the bot has no invite feature, so no Reinvite button).
- Security: session + CSRF header on every call, admin check re-done server-side per action, target taken from the stored
  case (never from the browser), role hierarchy + bot permission checks, server-side busy lock (no double submits),
  IDs validated, every attempt (also denied) written to `web_actions`.
- `/unban` and `/untimeout` now use the same service as the buttons (`utils/modactions.py`); `/untimeout` also checks role hierarchy.

**Database (safe, additive)**: `cases` + source, status, ends_at, resolved_at, resolved_by_case, audit_entry_id,
target_name, moderator_name, channel_id, channel_name; old cases get a status computed once; new table `web_actions`.

**Changed/removed**: 4B-01 `timeout_removed` event and the legacy "Miembro aislado" embed (replaced by case embeds);
legacy kick/ban/voice embeds are skipped when they would land in the same channel as the case embed.
Overview "Recent cases" now shows IDs as strings (fixes name lookup for 18-digit IDs).

**Modified files**: `config.py`, `database/db.py`, `database/schema.sql`, `utils/modlog.py`, `utils/helpers.py`,
`utils/eventtrack.py`, `cogs/logs.py`, `cogs/moderation.py`, `cogs/eventlogs.py`, `cogs/tasks_cog.py`, `web/server.py`,
`web/static/app.js`, `web/static/style.css`, tests. **New files**: `utils/modaudit.py`, `utils/modactions.py`,
`tests/test_modaudit.py`, `tests/ui_smoke_cases.py`, `FEATURE_STATUS.md`, `TEST_REPORT.md`.

## Dashboard English labels (frontend only)
- Log channel names/descriptions and ticket priorities are shown in English in the dashboard (the bot's stored keys and Discord commands are unchanged).

## UI polish — full motion layer (frontend only)
- Living background (drifting glows, panning grid, cursor light), route progress bar, heading blur-wipe, 3D card tilt, button ripple + shine, gliding sidebar highlight, first-load sidebar stagger, toast exit, scroll-driven reveals, footer wordmark shimmer. Respects `prefers-reduced-motion`.

## UI polish — server picker redesign + motion (frontend only)
- Server picker is now a card grid (large icon, member count, arrow, dashed "Add the bot" card); fixes stretched server icons.
- Motion: staggered page/card/row entrance, floating and twinkling stars, breathing background rings, heading sheen, hover lift and cursor spotlight on cards, count-up stat numbers, armed pulse, springy switches. All disabled under `prefers-reduced-motion`.

## UI redesign — dashboard follows the supplied dark glass reference (frontend only)
- Files changed: `web/static/style.css`, `web/static/app.js`, `web/static/index.html`. No backend, API, database or bot file was touched; the ticket system (bot and dashboard pages) keeps its logic.
- Design system: near-black canvas with faint grid, grey-to-white gradient headings, glass cards (20px radius), white pill primary buttons, dark pill secondary buttons, badge pills, chrome four-point stars, outlined wordmark footer. Inter font. Dark only.
- Reusable components in `app.js`: icons, badge, head, empty state, skeleton, search field, `dataTable`, `confirmDialog`, dropdown menus, toasts, sidebar, floating header, footer.
- Responsive: sidebar becomes a drawer at 900px; tables become stacked cards at 720px.
- Native `confirm()` replaced by the styled dialog (warning removal, unsaved changes). Fixed: cancelling "leave page" asked twice.
- Tested with a mocked API in headless Chromium at 1440/1180/820/390px (no JS errors, no horizontal overflow). Not tested against a live bot/Discord.

## Stage 4B — Feature 02: Separate Configurable Logging Channels

**Added**
- 15 log subcategories (`config.LOG_SUBCATEGORIES`) under the existing 8 categories, e.g. `mensajes_borrados`,
  `mensajes_editados`, `entradas_salidas`, `cambios_miembros`, `canales`, `roles`, `emojis_stickers`, `invitaciones`,
  `ajustes_servidor`, `bans`, `casos_gestion`, `antispam`, `antiraid`, `antinuke`, `automod`.
- `/canaleslog ver | asignar | quitar | silenciar` (admin): give a subcategory its own channel, make it inherit
  the parent category's channel again, or mute it. `ver` shows the effective destination of everything.
- **Backward compatible:** a subcategory with no own channel uses its parent category's channel, so servers
  configured before this update keep receiving everything where they always did. If a subcategory's own channel is
  deleted or the bot loses permission there, delivery falls back to the parent channel.
- Existing events (`cogs/logs.py`, anti-spam/raid/nuke, purge, escalation, case edits, warning expiry, and the
  Feature 4B-01 events) now send to the matching subcategory. Ticket logs and case/sanction logs (`moderacion`,
  `apelaciones`, `tickets`, `voz`) are unchanged.
- No migration: subcategories are stored in the existing `log_channels` table. `/setup`, `/config logs` and the
  dashboard keep working with the original 8 categories only.
- Tests: `tests/test_logrouting.py`; two earlier tests updated for the new category of warning-expiry / case-edit logs.

**Modified files:** `config.py`, `utils/helpers.py` (send_log), `cogs/logs.py`, `cogs/antispam.py`, `cogs/antiraid.py`,
`cogs/antinuke.py`, `cogs/moderation.py` (purge log), `cogs/eventlogs.py`, `utils/eventtrack.py`, `utils/escalation.py`,
`utils/casemgmt.py`, `utils/warnexpiry.py`, `web/server.py` (set-count only counts main categories), `bot.py`,
`cogs/utility.py`, tests.
**New files:** `cogs/logrouting.py`, `utils/logrouting.py`, `tests/test_logrouting.py`.
Ticket system untouched.

## Stage 4B — Feature 01: Expanded Event Tracking

**Added** (new events; the existing ones in `cogs/logs.py` are untouched and not duplicated)
- Threads renamed / archived / locked / slowmode changed; thread members joining/leaving (off by default).
- Stage started / edited / ended.
- Scheduled events created / edited / deleted.
- AutoMod rules created / edited / deleted (with who, via audit log) and AutoMod actions executed.
- Reactions cleared in bulk from a message; channel pins updated.
- Server mute/deafen applied by a moderator in voice (with who); screen share / camera (off by default).
- Server boosts started / stopped; timeouts removed (with who when the audit log has it).
- Each event goes to an EXISTING log category (mensajes / miembros / servidor / voz / moderacion / seguridad), so
  it respects the channels already configured; no channel -> nothing is sent.
- `/eventos listar` (staff), `/eventos activar|desactivar evento` (admin): per-server toggle. Only deviations from
  the default are stored (`event_toggles`). Ignored channels/users/roles (existing ignore list) are respected.
- Duplicate-delivery protection (TTL deduper); a failing listener never propagates.
- Tests: `tests/test_eventtrack.py`.

**Modified files:** `database/schema.sql`, `bot.py`, `cogs/utility.py`.
**New files:** `cogs/eventlogs.py`, `utils/eventtrack.py`, `tests/test_eventtrack.py`.
Ticket system untouched. No new intents or env vars required.

## Stage 4A — Feature 06: Improved Case History and Management

**Added**
- `/casos lista [usuario] [moderador] [accion] [estado] [dias]` (staff): filtered, paginated case list.
- `/casos buscar texto [estado]` (staff): search in the reason (wildcards are escaped, parameterized SQL).
- `/casos editar numero motivo` (staff): edit a reason - admins any case, other staff only their own. The old
  text is kept.
- `/casos anular numero motivo` / `/casos restaurar numero` (admin): void / restore a case. Voiding is
  administrative only: the case is not deleted and the punishment is NOT undone.
- `/casos auditoria numero` (staff): who changed what and when (edit / void / restore, before and after).
- Every change is also posted to the moderation log channel.
- `/caso` now shows voided state, edited marker and appeal status; `/historial` marks voided cases (struck
  through), edited cases, and shows active / voided counts; `/userinfo` counts only non-voided cases.
- Safe migration: `cases` gets `voided_at`, `voided_by`, `void_reason`, `edited_at` via `ALTER TABLE` only if
  missing; new table `case_audit`. Existing cases are untouched. Changes are serialized (no double void).
- Tests: `tests/test_casemgmt.py`.

**Modified files:** `database/db.py`, `database/schema.sql`, `bot.py`, `cogs/moderation.py`, `cogs/utility.py`.
**New files:** `cogs/casemgmt.py`, `utils/casemgmt.py`, `tests/test_casemgmt.py`.
Ticket system untouched.

## Stage 4A — Feature 05: Configurable Warning Expiration

**Added**
- `/expiracion configurar dias [notificar]` (admin): warnings expire after N days (1-3650); `0` = never (default,
  so nothing expires until an admin enables it). Reports how many existing warnings already exceed the new period.
- `/expiracion estado` (staff): current setting and how many warnings are pending expiry.
- `/expiracion ahora` (admin): run the expiry pass immediately. A background task also runs it every 10 min.
- Expired warnings are **kept, not deleted**: marked `expired_at`, shown as "caducado" in `/warns` (with active /
  expired counts), and no longer counted by escalation, `/userinfo`, `/warn` totals or the dashboard total.
  `/warn` shows when the new warning will expire. Dashboard warning list now exposes `expired_at`.
- Expiring never punishes or reverses anything; escalation re-arms on the user's next `/warn` as before.
- Optional log embed in the moderation log channel per pass (toggle with `notificar`).
- Safe migration: `warns.expired_at` added with `ALTER TABLE` only if missing (+ index); new table
  `warn_expiry_config`. Existing warnings stay active.
- Tests: `tests/test_warnexpiry.py`.

**Modified files:** `database/db.py`, `database/schema.sql`, `bot.py`, `cogs/moderation.py`, `cogs/utility.py`,
`utils/escalation.py`, `web/server.py`.
**New files:** `cogs/warnexpiry.py`, `utils/warnexpiry.py`, `tests/test_warnexpiry.py`.
Ticket system untouched.

## Stage 4A — Feature 04: Moderator Activity Reports

**Added**
- `/modreporte resumen [dias]` (admin): totals (sanctions / reversals / other), breakdown by action type,
  appeals received / accepted / denied / pending, top moderators, bot-automated actions, and staff-role members
  with no activity in the period.
- `/modreporte moderador usuario [dias]` (staff; admins can view anyone, others only themselves): totals,
  sanctions per day, per-action breakdown, appeals resolved, evidence uploaded, first/last action, latest cases.
- `/modreporte exportar [dias]` (admin): CSV per moderator (formula-injection safe, Excel-friendly UTF-8 BOM).
- Period 1-365 days (default 30). Actions by the bot itself (anti-spam, anti-nuke, anti-raid, escalation) are
  reported separately so they do not distort the human ranking.
- Read-only: no new tables, no schema change. `/modstats` is unchanged.
- Tests: `tests/test_modreports.py`.

**Modified files:** `bot.py`, `cogs/utility.py` (help text).
**New files:** `cogs/modreports.py`, `utils/modreports.py`, `tests/test_modreports.py`.
Ticket system untouched.

## Stage 4A — Feature 03: Moderation Appeal System

**Added**
- DM of a ban / temp ban / timeout / warning now carries an **"Apelar este caso"** button (persistent
  `DynamicItem`, works after restarts and for banned users who can no longer use commands). It opens a modal.
- `/apelar caso razon` for members still in the server.
- Staff: `/apelacion lista [estado]`, `ver`, `aceptar [nota]`, `denegar [nota]`. Admin: `/apelacion config
  [estado] [dias]`.
- **Accepting undoes the sanction**: unban (and clears the temp-ban timer), removes the timeout, or deletes the
  warning linked to that case; a normal case (unban / untimeout / unwarn) is created with the reviewer as moderator.
  Denying is final. The user gets a DM with the decision and optional staff note.
- New log category `apelaciones` (falls back to the `moderacion` channel if unset; dashboard picks it up automatically).
- Rules: off by default; one appeal per case; only the punished user can appeal; configurable window (default
  30 days, 0 = unlimited); max 3 pending per user; nobody can resolve their own appeal; decisions are
  serialized so a double click cannot resolve twice.
- New tables `appeal_config`, `appeals` (idempotent; nothing existing altered). Tests: `tests/test_appeals.py`.

**Modified files:** `utils/modlog.py` (button in the punishment DM), `config.py` (log category), `database/db.py`,
`database/schema.sql`, `bot.py`, `cogs/utility.py`.
**New files:** `cogs/appeals.py`, `utils/appeals.py`, `tests/test_appeals.py`.
Ticket system untouched.

## Stage 4A — Feature 02: Evidence Attachments for Moderation Cases

**Added**
- `/evidencia agregar caso archivo [nota]`, `/evidencia ver caso`, `/evidencia quitar id_evidencia` (staff).
- Optional `evidencia` attachment on `/warn`, `/ban`, `/kick` and `/timeout`: the file is saved to the case
  that command creates. A failed upload never undoes the punishment; the reply just says it was not saved.
- `/caso` now shows how many evidence files a case has.
- Files are downloaded and stored in `data/evidence/<guild>/` (Discord CDN links expire); limits: 8 MB per
  file, 10 per case, note up to 200 chars. Filenames are sanitized and paths are confined to `data/evidence/`.
- Adding / removing evidence is posted to the moderation log channel. Only the uploader or an administrator
  can remove a file.
- New table `case_evidence` (idempotent, no existing table altered). Tests: `tests/test_evidence.py`;
  shared stubs in `tests/stubs.py`.

**Modified files:** `bot.py`, `cogs/moderation.py`, `cogs/utility.py`, `database/schema.sql`.
**New files:** `cogs/evidence.py`, `utils/evidence.py`, `tests/test_evidence.py`, `tests/stubs.py`.
Ticket system untouched.

## Stage 4A — Feature 01: Automatic Punishment Escalation

**Added**
- `/escalada` command group (administrators): `activar`, `agregar`, `quitar`;
  staff: `lista`, `historial`.
- Configurable thresholds: "at N warnings -> timeout / kick / ban", with a
  duration for timeouts (required, max 28d) and temp bans (optional).
- `/warn` now evaluates escalation after saving the warning and reports the
  outcome in its reply.
- Escalation history (`escalation_history`) and a moderation-log embed for every
  applied or failed escalation; applied escalations also create a normal case
  (moderator = the bot), visible in `/caso` and `/historial`.
- New tables `escalation_config`, `escalation_rules`, `escalation_history`
  (created by the existing idempotent `schema.sql`; no existing table altered).
- `tests/test_escalation.py`.

**Behavior**
- Disabled by default; no hardcoded thresholds exist. Nothing happens until an
  admin defines rules and runs `/escalada activar on`.
- Only the highest reached threshold applies, once, until the user drops below it
  (via `/delwarn`, `/clearwarns` or the dashboard), which re-arms it.
- Per-user lock + partial unique index prevent duplicate punishments.

**Modified files:** `bot.py`, `cogs/moderation.py` (`/warn`), `cogs/utility.py`
(help text), `database/db.py` (config table list), `database/schema.sql`.
**New files:** `cogs/escalation.py`, `utils/escalation.py`, `tests/test_escalation.py`.
Ticket system untouched.

## Moderation V2 - Phase 1 (foundation)
Added: 11-item Moderation sidebar, Moderation Overview, staff tiers (utils/modperms.py), append-only audit log (utils/modauditlog.py, table mod_audit), /mod/* API (web/modapi.py). See HANDOFF.md.

## Moderation V2 - Phase 2a
Added: persisted member events (cogs/membertrack.py), invite attribution with confidence levels persisted on join (utils/membertrack.py, cogs/logs.py), tables member_events / member_invites / invite_codes. Join log embed now states an invite only when the match is exact.


## Moderation V2 - Phase 2b
Added: Member Intelligence page (search by name / ID with filters, member profile with 7 tabs: Overview, Activity, Moderation, Messages, Invites, Notes, Reports), `GET /mod/members` and `GET /mod/members/{uid}` (web/modapi.py), read-only queries in utils/memberintel.py, servers listed for staff below admin (Moderation pages only). No schema changes; no existing behavior removed. Messages / Reports tabs say "arrives in phase 4 / 5"; Notes tab is read-only until phase 6.

## Moderation V2 - Watchlist removed + old join history import (2026-11-30)
- Removed the planned Watchlist (user decision): sidebar item, Overview card, member filter and API keys. Moderation group = 10 items.
- Added: import of old join history from a join-log channel (Member Intelligence page, admin only; preview then confirm). New files `utils/joinimport.py`, `tests/test_joinimport.py`, `tests/ui_smoke_joinimport.py`; new capability `members.import`; new audit action `join_import`. No schema change.

## Moderation V2 - Phase 6d (2026-11-30)
- New Moderation pages: Staff Activity (per-staff counts for 7/30/90 days, automatic bot actions apart, inactive staff) and Permissions (staff roles + minimum level per feature, staged changes with confirmation, audited).
- New: `utils/staffstats.py`, `GET /mod/staff`; deleted roles can be un-assigned; removed the unused watchlist capabilities. No schema change.

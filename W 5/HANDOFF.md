# HANDOFF

## MODERATION V2 (Zyn Bot) — current handoff
- Project: Zyn Bot + dashboard. Current phase: **3a (shared action executor + Moderation Actions page) COMPLETE, awaiting user `APPROVED`.** Phases 0, 1, 2a, 2b approved. Next (NOT started): **3b Cases v2 + Warnings v2 + escalation settings UI.**
- Do NOT start 3b without the user's explicit `APPROVED`.

### Phase 3a — what was done
- New `utils/modexec.py`: ONE executor for the dashboard. `clean()` (pure validation: reason, duration, role/channel/nickname/delete_hours, notify), `parse_ids()` (max 25, deduped), `check()` (self / owner / bot / actor rank / bot rank / bot's Discord permission / state such as "already banned", "not in voice", "no quarantine role"), `preview()` (changes NOTHING), `execute()` (re-checks everything, never trusts the preview), `catalog()`, `resolve_actor()`.
- The 19 actions (**my reconstruction - the original 19-action list is not in the ZIP; the roadmap/permission labels only name groups**): `actions.low` = warn, timeout, untimeout, nickname_set, nickname_reset, voice_disconnect, voice_mute, voice_unmute, voice_move; `actions.high` = kick, ban, tempban, softban, unban, quarantine, unquarantine, role_add, role_remove, strip. Bulk (>1 target) always needs `actions.high`. If your spec lists different actions, tell me; each is a small `Spec` entry in `SPECS`.
- Reuse, no duplicated logic: `modactions.revoke_timeout` / `revoke_ban` (untimeout, unban), `modlog.create_case` (cases + log embed + optional DM, `source='dashboard'`), `escalation.evaluate` + `warnexpiry` (warn), `temp_actions` table (tempban + timed quarantine: the existing 45 s sweep in `cogs/tasks_cog.py` lifts them). `modactions.py` and `cogs/moderation.py` are UNTOUCHED: the slash commands keep their own code (not migrated to modexec; unifying them is optional later work).
- Case vs audit: warn, timeout, untimeout, kick, ban, tempban, softban, unban, quarantine, strip, voice_disconnect create a case (existing types). unquarantine, role_add/remove, nickname_*, voice_mute/unmute/move are NOT disciplinary: audit log only. EVERY successful action writes `mod_audit` (`utils/modauditlog.py` ACTIONS gained voice_disconnect/voice_mute/voice_unmute/voice_move). `strip` stores the removed role list in `previous_state`.
- Honest failure handling: kick / ban / tempban / softban create the case FIRST (so the DM can still be delivered) and VOID it if Discord refuses; a softban whose unban fails reports the member as banned (records a `ban` case) instead of claiming success; quarantine without a configured role is refused (no silent timeout fallback like anti-raid); a failure on one member never stops the others in a bulk.
- DM switch: can only turn DMs OFF. The existing guild setting `dm_on_punish` (default on) still decides whether `create_case` sends one; the UI and preview say which. Evidence upload on actions is not included (belongs to 3b Cases v2).
- Validation limits: timeout 1 min - 28 d; tempban / quarantine 1 min - 365 d; reason <= 500 (required for warn, kick, ban, tempban, softban, quarantine, strip - dashboard-only rule, one flag in `Spec.reason_required`); nickname <= 32; delete messages 0-168 h; cannot time out Administrators (Discord rule); cannot act on yourself / owner / the bot / equal-or-higher rank / above the bot; bot owner outside the server only gets the bot-side checks.
- API (`web/modapi.py`): `GET /mod/actions` (cap `members.view`: 19 actions with `allowed` for the caller's tier, bulk flag, DM + quarantine settings, roles the bot can assign, voice channels), `POST /mod/actions/preview`, `POST /mod/actions/execute` (needs `confirm: true`; bulk also needs `confirm_count` == number of targets). Per-action capability enforced server-side; 200 with a per-target result list, 4xx only for a bad request / no permission.
- UI (`web/static/mod.js` `PAGES["mod-actions"]`, small `.ma-*` block appended to `style.css`, existing tokens): 4 steps (action, who, details, review) -> result list. Find a member (reuses `/mod/members?q=`) or paste IDs; chips; fields appear per action; disallowed actions are disabled and labelled; editing anything hides a stale preview; confirmation dialog (existing `confirmDialog`) for dangerous actions and for bulk; deep link `#/<guild>/mod-actions/<userId>` preselects a member (no button links to it yet).
- Tests: NEW `test_modexec.py` 146/146 (real SQLite + fake discord objects: validation, hierarchy, every action, failure/void paths, bulk, double-click lock, DM switch, tiers, bot owner, the 3 endpoints); NEW `ui_smoke_actions.py` 138/138 (real Chromium, mocked API, 1440/768/390 px; it caught and I fixed a real mobile overflow); `ui_smoke_modnav` 35/35 (expectation updated: mod-actions is a real page now); `test_modfoundation` 75/75, `test_membertrack` 40/40, `test_modmembers` 65/65, `ui_smoke_members` 114/114, `ui_smoke_cases` 46/46, `ui_smoke_fx` 43/43, `ui_smoke_pages` 41/41, music suites unchanged; pre-existing failures UNCHANGED (appeals 24/33, casemgmt 55/57, eventtrack 29/34, evidence 31/33, logrouting 37/42, modaudit 185/190 - cause still not investigated).
- NOT tested: real discord.py / gateway (every Discord call is a fake that mimics the methods used: `ban`, `unban`, `fetch_ban`, `Member.kick/timeout/edit/move_to/add_roles/remove_roles`), real aiohttp server, a real non-admin staff login, real DMs, the temp-action sweep lifting a dashboard tempban/quarantine (it is the existing code, same table/format as `/ban duracion`), actual role hierarchy in a real server. **First live checks:** (1) warn yourself's alt, (2) timeout + untimeout a test account, (3) tempban 2 m a test account and confirm it is unbanned by itself, (4) quarantine with and without the role configured, (5) a kick on someone above your role must be refused.
- Known limits: the dashboard needs the dashboard user to be a server member (or the bot owner); search walks the member cache; one member is busy-locked for the duration of an action; bulk is sequential with a 0.25 s pause (25 members ~ 7 s); `nickname_set` has no "restore" shortcut; Message-delete/purge actions belong to phase 4.
- Exact next steps: (1) user replies `APPROVED`; (2) read this file + MODERATION_ROADMAP.md; (3) re-run `test_modexec`, `ui_smoke_actions` + the baseline suites; (4) implement 3b: Cases v2 (related cases, case notes, evidence, export, editable fields, audit view), Warnings v2, escalation settings UI reusing `utils/escalation.py`; (5) tests, ZIP, update this section; (6) stop and wait.

### Phase 2b — what was done (previous section; approved)
- New `utils/memberintel.py` (read-only SQL, no Discord objects): search helpers (name match on names saved in cases with LIKE-escaping, users with N cases, invited-by, who left, footprint check), per-row stats, case rows (+appeal status, +evidence count), warn counts, notes, timeline merge, invite history, inviter summary (total / still in server / left / banned, exact vs likely), codes created.
- `web/modapi.py`: `GET /mod/members` (q = name or full user ID; filter = all | in_server | left | recent (<=7d) | new_accounts (<7d) | punished | multiple_cases (>=2, voided not counted) | invited_by (+`inviter` id) | watchlist (empty + note "phase 6"); 25 per page; ids are strings) and `GET /mod/members/{uid}` (identity, membership, roles, timeout, invite info + inviter stats, moderation, activity, messages counts, notes, merged timeline). Cap `members.view`; sections are gated by their own caps: moderation/cases = `cases.view`, evidence counts = `evidence.view`, notes = `notes.view`, message counts = `messages.view` (hidden sections come back `null`, the UI says "hidden at your staff level").
- `web/server.py` (small): `api_session` now also lists servers where the user is staff below admin, flagged `staff_only: true` + `tier` (cache lookup only). Old routes are untouched and still admin-only (a staff user gets the same 404 as before).
- `web/static/app.js` (small): `STAFF_PAGES`; for `staff_only` servers the sidebar shows only the Moderation group WITHOUT Cases / Warnings (they use admin-only routes until 3b), `/meta` is not requested, other URLs redirect to `mod-overview`; picker text says "staff access". `web/static/mod.js`: `mod-members` page = search (reuses `pagedTable`) + profile at `#/<guild>/mod-members/<user id>[/<tab>]` with 7 tabs (Overview, Activity, Moderation, Messages, Invites, Notes, Reports). `style.css`: small appended block (`.mi-*`), existing tokens only.
- Honest states: invite "Not tracked" when the bot never saw the join; confidence pills (exact / likely / ambiguous / unknown) with reason and candidate codes; "history before this version isn't recorded"; role changes show no actor; Messages tab = "arrives in phase 4" (+ counts of recorded delete/edit events, never text); Reports = "phase 5"; Notes tab is READ-ONLY (existing `notes` table; writing = phase 6); watchlist filter = phase 6.
- Members who left can be found by user ID or by a name saved in one of their cases (the DB has no other names).
- Changed existing test: `tests/ui_smoke_modnav.py` no longer expects the placeholder on `mod-members` (it is a real page now).
- Tests: NEW `test_modmembers.py` 65/65 (real SQLite, fake guild: search/filters/LIKE+SQL-injection safety/paging/server isolation/profile/permission gating/staff-only session); NEW `ui_smoke_members.py` 114/114 (real Chromium, mocked API, 1440/768/390 px: search, filters, profile, 7 tabs, keyboard, HTML-injection escaping, staff-only sidebar/redirects); `ui_smoke_modnav` 35/35; `test_membertrack` 40/40; `test_modfoundation` 75/75; all other suites identical to baseline (pre-existing failures unchanged: appeals 24/33, casemgmt 55/57, eventtrack 29/34, evidence 31/33, logrouting 37/42, modaudit 185/190 - cause still not investigated).
- NOT tested: real discord.py / gateway, real aiohttp server, a real non-admin staff login in the real browser (session API tested with fakes), real Discord `Member` objects (fakes mimic `joined_at`, `roles`, `timed_out_until`, `display_avatar`), very large servers (search walks the member cache in memory; fine for tens of thousands, not load-tested).
- Known limits: attribution is inference; no back-fill; "invited" counts include likely matches (shown separately); search needs 2+ characters or a full ID; case/target names are only as good as what was saved; `Cases`/`Warnings` remain admin-only (3b); no way to open a profile from the Cases page yet; Notes tab cannot add notes yet.
- Exact next steps: (1) user replies `APPROVED`; (2) read this file + MODERATION_ROADMAP.md; (3) re-run tests; (4) implement 3a (`utils/modexec.py` shared executor, Moderation Actions page, hierarchy/permission checks, DM toggle, confirmations, bulk preview); (5) tests, ZIP, update this section; (6) stop and wait.

### Phase 2a — what was done (previous section; approved)
- New `utils/membertrack.py`: pure `attribute(before, current, primed)` -> `Attribution(confidence, code, candidates, reason)` with confidence exact / likely / ambiguous / unknown (never guesses: not-primed cache, unreadable invites, no counter change = unknown with a reason); `record_event`, `sync_invites`, `inviter_of_code`, `record_join`, `prune`.
- New `cogs/membertrack.py` (loaded in `bot.py` after `cogs.logs`): independent listeners, observation only, write to `member_events`: leave (+roles held), nickname (old/new), role_add / role_remove (id+name, actor NOT recorded), verified (when the configured `verified_role` is added), voice_join / voice_leave / voice_move (not self-mute), message_delete / message_edit (ids + attachment count only, **never message text**). Message/voice events respect the existing ignore list; bots' messages skipped. Daily prune removes only voice/message rows older than 90 days.
- Edited `cogs/logs.py` (small): `_used_invite` now returns `(invite, Attribution)`; `_refresh_invites` / `_used_invite` also call `sync_invites`; `on_member_join` persists the join + attribution (wrapped in try/except, can't break logging). Visible behavior change in the join log embed: the "Invitacion usada" field now appears only for an **exact** match; likely/ambiguous cases show "Invitacion (no concluyente)" with the candidate codes instead of asserting one.
- Tables (additive, in `schema.sql`): `member_events`, `member_invites` (one row per join the bot witnessed; rejoin = new row), `invite_codes` (creation info kept after deletion). Rollback: old code never reads them; DROP TABLE is safe.
- Timeline design for 2b: kicks, bans, unbans, warnings, timeouts, untimeouts are already in `cases` -> the API must MERGE `cases` + `member_events` + (later) notes/reports/appeals/watchlist; UI states that events before this version are not recorded and that role changes show no actor.
- Tests: `test_membertrack.py` 40/40 (pure logic, real SQLite, cog listeners with fakes, `Logs.on_member_join` with a fake guild); `test_modfoundation.py` 75/75; `ui_smoke_modnav.py` 35/35; all pre-existing suites give results identical to Phase 1/baseline (pre-existing failures: appeals 24/33, casemgmt 55/57, eventtrack 29/34, evidence 31/33, logrouting 37/42, modaudit 185/190 - cause not investigated; please run on your machine).
- NOT tested: real discord.py (listener signatures follow the same ones already used in `cogs/logs.py`), live invite counters, real gateway. First live check: join with a test account via a known invite and read `SELECT * FROM member_invites ORDER BY id DESC LIMIT 3;`. The bot needs **Manage Server** to read invites; without it every join is stored as unknown.
- Known limits: no back-fill (history starts when this version runs); attribution is inference (vanity URL / discovery joins are unknown); role-change actor and voice-move actor are not recorded; members who joined before this version have no invite row ("not tracked", UI must say so).

### Phase 1 — summary (unchanged, see below for details)

  - Sidebar: 11 Moderation items in spec order (edit of `NAV` in `web/static/app.js`). Existing ids `cases`, `warns` unchanged. Pages not built yet (`mod-members`, `mod-actions`, `mod-messages`, `mod-reports`, `mod-logs`, `mod-notes`, `mod-watchlist`, `mod-automod`) render an honest "Not implemented yet - arrives in phase N" page, no fake controls.
  - Moderation Overview (`mod-overview`): real numbers only (cases total/today/week, active bans/timeouts/timed quarantines, warnings, pending appeals, 14-day chart, staff activity 30 d, recent actions from the new audit log, recent cases). Open reports + watchlist are `null` -> shown as "-" + "Arrives in phase N" (never 0).
  - Staff tiers (`utils/modperms.py`): readonly < trial < moderator < senior < admin < owner. owner/admin come from Discord (same `is_admin` rule as before); roles map to the other four in `mod_perms`; existing `staff_role` = moderator fallback only if the role has no mapping. 21 capabilities with default minimum tiers, per-server overrides (`mod_perm_overrides`); `permissions.manage` and `automod.manage` are locked to admin.
  - Server-side enforcement: middleware resolves the tier for `/api/guilds/{gid}/mod/*` (`Dashboard._authorize_mod`), every endpoint calls `ModApi.need(request, cap)`. Old routes unchanged (still admin-only).
  - Append-only audit log (`utils/modauditlog.py`, table `mod_audit`, SQLite triggers abort UPDATE/DELETE, no API to change it). Written by: dashboard unban/untimeout, dashboard warning removal, permission changes.
  - API (`web/modapi.py`): GET `/mod/me`, `/mod/overview?tz=`, `/mod/audit` (filters, cap audit.view), GET/PUT `/mod/permissions` (admin).
- New files: `utils/modperms.py`, `utils/modauditlog.py`, `web/modapi.py`, `web/static/mod.js`, `tests/test_modfoundation.py`, `tests/ui_smoke_modnav.py`.
- Modified files: `database/schema.sql` (appended), `web/server.py` (imports, route registration, `_authorize_mod`, audit hooks in `api_case_revoke` and `api_warn_del`), `web/static/app.js` (NAV only), `web/static/index.html` (loads mod.js), docs.
- Database changes (additive, no migration code needed - `CREATE IF NOT EXISTS`): `mod_perms`, `mod_perm_overrides`, `mod_audit` (+2 triggers, 2 indexes). Rollback: new code only; old code never reads them. To remove: DROP TRIGGER mod_audit_no_update/no_delete, then DROP TABLE.
- Tests: `test_modfoundation.py` 75/75 (real SQLite, faked discord/aiohttp); `ui_smoke_modnav.py` 35/35 (real Chromium, mocked API, 1440/768/390 px); existing suites unchanged vs. baseline (same pre-existing failures: appeals 24/33, casemgmt 55/57, eventtrack 29/34, evidence 31/33, logrouting 37/42, modaudit 185/190 - cause not investigated, please run them on your machine); `ui_smoke_pages.py` / `ui_smoke_cases.py` rerun (see result in chat).
- NOT tested: real aiohttp server (not installable in the sandbox), live Discord, a real non-admin staff login.
- Known limitations / decisions:
  - The guild picker and the old dashboard routes are still admin-only. Non-admin staff can pass the `/mod/*` API (tier checks) but cannot yet see a server in the UI; that is exposed in Phase 2b together with the first pages they may use. No UI to assign roles yet (API exists; UI = Phase 6). Until then tiers can only be set through PUT `/mod/permissions` by an admin.
  - The overview "recent moderator actions" only shows dashboard actions logged from this version on; bot-side/native actions appear in Cases (they are not duplicated into mod_audit yet).
  - "Active punishments" = active bans + active timeouts + timed quarantines (a quarantine without expiry is not tracked in `temp_actions`, so it is not counted). Voided cases are still counted.
  - Cases/Warnings pages are unchanged (Phase 3b upgrades them).
- Next phase: 2b — Member Intelligence. API (`web/modapi.py`, cap `members.view`): search by username / display name / ID with filters (in server, recently joined, new accounts, with punishments, on watchlist [n/a until phase 6], multiple cases, invited by X), profile (identity, roles, account age, join date, exact membership duration, invite info + counts of invited/remaining/left/banned, timeline merged from `cases` + `member_events`, moderation history incl. evidence + appeal status, tabs Overview/Activity/Moderation/Messages/Invites/Notes/Reports). Messages/Reports tabs: honest "arrives in phase 4/5". Also expose non-admin staff in the guild picker (see Phase 1 limits) for the pages they may use.
- Exact next steps: (1) read this file + MODERATION_ROADMAP.md + MODERATION_AUDIT.md; (2) re-run the new tests; (3) implement 2b; (4) tests incl. real-browser UI; (5) ZIP + update this section; (6) stop and wait for approval.

---

# Earlier handoff notes (unchanged)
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

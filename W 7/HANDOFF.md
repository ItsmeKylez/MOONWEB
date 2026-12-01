# HANDOFF

## MODERATION V2 (Zyn Bot) — current handoff
- **2026-12-01 — PHASE 8 DONE (final regression + docs). ALL PLANNED PHASES (0-8) ARE COMPLETE. WAITING for the user's decisions (below). Phase 9 ModMail is optional and NOT started.** No source code was changed in Phase 8.
  - NEW docs: `FINAL_TEST_REPORT.md`, `MODERATION_V2_DEPLOYMENT.md` (deploy, permissions, the 15 tables, rollback, first live check), `PROPOSED_test_string_updates.diff.txt` (NOT applied). Updated: `MODERATION_ROADMAP.md`, `CHANGELOG.md`.
  - Results: every backend suite as documented; 16 browser suites pass, 1,227 checks. `test_modfoundation` 73/75 is a TIME-OF-DAY artifact (proved: at 00:27 UTC `cases_today` = 2, test expects >=3 because it seeds a 1-hour-old case); should be 75/75 after 01:00 UTC (not re-run later in the session).
  - The six old failing suites (appeals 24/33, casemgmt 55/57, eventtrack 29/34, evidence 31/33, logrouting 37/42, modaudit 185/190) are STALE SPANISH WORDING in the tests: the bot text was translated to English. PROVED by editing only the expected strings in temp copies: all six then pass 100% (33, 57, 34, 33, 42, 190). Edits are in the diff file; not applied to the repo.
  - Upgrade test: pre-V2 schema (41 tables) + sample rows, full schema applied twice -> 15 new tables, no other table, old rows identical, audit triggers present. No column was added to an existing table.
  - ROLLBACK FACT (corrects older schema comments): `schema.sql` runs at every start, so dropping a V2 table under V2 code just recreates it empty. Safe rollback = redeploy the previous ZIP (tables stay, ignored by old code). Details in the deployment doc.
  - Side findings (no action taken): (1) the Spanish->English translation is incomplete (examples listed in FINAL_TEST_REPORT section 2.3); (2) Overview card "open reports" and member profile Reports tab still say "Arrives in phase 5" although phase 5 is done and Reports intake was never built (misleading text; depends on the open question below; tests `ui_smoke_modnav`/`ui_smoke_members` assert related text).
  - NOT tested (unchanged, see FINAL_TEST_REPORT section 4): live Discord, real aiohttp server, real gateway events, real staff login.
  - Decisions waiting for the user: (a) apply the test-wording diff? (b) build member Reports intake or drop it (and fix the "Arrives in phase 5" text)? (c) supply the "19 actions" list or accept 17? (d) keep the 6 appeal state names? (e) finish the translation sweep? (f) Phase 9 ModMail yes/no? (g) run the live checklist on a test server and report back.
  - Exact next steps: read this file + roadmap; wait for the user's choices; do not start anything without them.
- **(previous entry) 2026-12-01 — PHASE 7b DONE** (see below; approved, Phase 8 now done).
- **2026-12-01 — PHASE 7b DONE (Lockdown with saved snapshots, slowmode, new-member restriction). [Phase 8 has since been done, see entry above.]** The user approved 7b at the start of this session.
  - **The bug that was fixed:** old `Moderation.apply_lockdown` set @everyone `send_messages` to False on lock and to neutral on unlock, so unlock made read-only channels writable and turned explicit allows into neutral. Now `utils/lockdown.py` saves @everyone's value per channel in `lockdown_snapshots` when it locks and restores exactly that.
  - Rules of the snapshot logic (all tested): a channel already read-only is never touched or recorded; unlock only restores a channel that is STILL denied (a hand change during the lockdown wins and the snapshot is dropped); a deleted channel just drops its snapshot; a Discord error keeps the snapshot so a second Unlock retries; a lock that Discord refuses rolls its snapshot back; a channel whose original state was "no overwrite at all" gets the overwrite removed again (`overwrite=None`); one lock/unlock at a time per server (asyncio lock).
  - Files NEW: `utils/lockdown.py`, `tests/test_lockdown.py` (92 checks), `tests/ui_smoke_lockdown.py` (111 checks). EDITED (additive): `database/schema.sql` (+`lockdown_snapshots`, +`newmember_restriction`), `cogs/moderation.py` (`apply_lockdown` now snapshot-based; same name, same int return, new optional kwargs `actor_id`, `source`, `legacy_reset`; `/lock` and `/unlock` use the snapshots; `/lockdown` writes an audit row), `cogs/antiraid.py` (callers pass `source`; NEW separate listener `restrict_new_member`; the raid detection logic is untouched), `cogs/tasks_cog.py` (expiry loop also handles action `newmember`), `utils/modexec.py` (a staff quarantine/unquarantine deletes the member's `newmember` timer), `utils/modperms.py` (+cap `raid.manage`, admin, LOCKED; `lockdown.use` description now also says slowmode), `utils/modauditlog.py` (+`slowmode_change`, `newmember_restriction`; `channel_lock`, `channel_unlock`, `server_lockdown`, `server_unlock` already existed and are now used), `web/modapi.py` (+5 routes), `web/static/mod.js` (page + audit labels), `web/static/app.js` (nav item `mod-lockdown` in the Moderation group, in STAFF_PAGES), `web/static/style.css` (`.lk-head`), `tests/ui_smoke_modnav.py` (13 links).
  - Dashboard: Moderation → **Lockdown** (`mod-lockdown`). Server lockdown (lock/unlock all, with confirm dialog + optional reason; list of locked channels with what each had before), per-channel Lock/Unlock, per-channel slowmode select (Off, 5 s ... 6 h), read-only anti-raid summary, New-member restriction (switch + minutes 1-1440).
  - API: GET `/mod/lockdown` (`overview.view`), POST `/mod/lockdown/lock` and `/unlock` (`lockdown.use` = Senior; body `{scope: server|channel, channel_id?, reason?<=200, confirm:true for server}`; 409 for "already locked / nothing to restore / read-only"; 502 if the bot can lock nothing), PUT `/mod/lockdown/slowmode` (`lockdown.use`; 0-21600; 409 if unchanged; 400 if the bot lacks Manage Channels; 502 if Discord refuses), PUT `/mod/lockdown/newmember` (`raid.manage`, admin; refuses to enable without a usable quarantine role). Every write is audited (previous/new state); unchanged saves write no audit row.
  - New-member restriction: when ON, every non-bot, non-whitelisted joiner gets the server's existing quarantine role (Config) and a `temp_actions` row `action='newmember'` for N minutes; the existing 45 s expiry loop removes the role. No case is created. It is independent of the anti-raid on/off switch. It skips anyone who already has the role (the raid logic got there first).
  - Behaviour on upgrade: a lockdown that was already active BEFORE this version has NO snapshots. Automatic unlocks (anti-raid timer, panic off) then do nothing (so they can't wipe read-only channels); a person typing `/lockdown off` gets the old reset-to-neutral for denied channels (previous values are unknown). `/unlock` on a channel with no snapshot also keeps the old reset-to-neutral. Rollback: `DROP TABLE lockdown_snapshots; DROP TABLE newmember_restriction;` (the old behaviour is NOT kept as code, but nothing else reads those tables).
  - Tests this session (all run; stubs for Discord/aiohttp, real SQLite, Playwright with MOCKED api): py_compile OK; test_lockdown 92/92; ui_smoke_lockdown 111/111 at 1440/768/390 (found and fixed a real phone layout bug via screenshot: status row squeezed text, `.lk-head`); ui_smoke_modnav 37/37. Full re-run: every backend and UI suite identical to before; the six old suites still fail exactly as documented (appeals 24/33, casemgmt 55/57, eventtrack 29/34, evidence 31/33, logrouting 37/42, modaudit 185/190). `test_modfoundation` is 73/75 ("cases today" and the 14-day chart): it was already 73/75 on the untouched Phase 7a ZIP when run at 00:01 UTC; I believe it depends on the time of day but did NOT prove it, re-run it later in the day.
  - NOT tested: live Discord (real `set_permissions` / `overwrite=None` behaviour, rate limits when locking a big server one channel at a time, real slowmode edit), the real aiohttp server, the `tasks_cog` expiry loop for `newmember` rows (only a source check; the loop needs a real bot), real member joins. The page was only checked against a mocked API.
  - Known limits (say so to the user): no list of channels to EXCLUDE from the server lockdown; only text channels (as before; not voice/forum/threads); slowmode is per channel only (no server-wide or during-raid slowmode); an anti-raid unlock timer is lost if the bot restarts (channels stay locked; the Lockdown page shows it and has Unlock server) - this was already true before 7b; a member quarantined by the OLD slash commands while a `newmember` timer runs can still lose the role when the timer ends (dashboard quarantine replaces the timer); on phones the channel table has no column labels (existing table-as-cards style).
  - First live check suggested: on a test server make one channel read-only and one with an explicit allow for @everyone, press Lock server, then Unlock server, and confirm both come back exactly as they were; then try a slowmode change and enable the new-member restriction with a short time.
  - Exact next steps: (1) user replies `APPROVED`; (2) read this file + MODERATION_ROADMAP.md; (3) re-run tests; (4) Phase 8: full regression, FINAL_TEST_REPORT.md, deployment + rollback docs (list every table added: automod_rules, lockdown_snapshots, newmember_restriction, plus earlier ones), final ZIP; (5) stop and wait.
  - Open questions still unanswered: member Reports intake (build or drop?), the "19 actions" list, appeal state names are a proposal.
- **(previous entry) 2026-12-01 — PHASE 7a DONE (AutoMod per-rule management).** Approved; 7b is now done (see above).
  - What exists now: Moderation → **Auto Moderation** (`mod-automod`) is a real page (was a "Coming in phase 7" placeholder). Master switch (same `antispam_config.enabled` as the Anti-spam page) + 12 rules (the engine's own violation keys: rate, duplicados, menciones, everyone, mayusculas, emojis, saltos, adjuntos, invitacion, enlace, caracteres, palabra). Per rule: on/off, limit, action (`escalate` = add points to the existing heat ladder [default] | `delete` | `warn` | `timeout`), custom points (1-20), exempt roles, exempt channels/categories, log channel. "Reset to server-wide" deletes the override.
  - **Behaviour is unchanged until a rule is edited:** no row in `automod_rules` = engine uses `antispam_config` exactly as before (verified by test: same warn case, same "Anti-spam:" reason, same log category).
  - Files NEW: `utils/automod.py` (pure decision functions + DB helpers, per-guild cache on the db object), `tests/test_automod.py` (93 checks), `tests/ui_smoke_automod.py` (84 checks). EDITED (additive): `database/schema.sql` (+`automod_rules`; `antispam_config` untouched), `cogs/antispam.py` (`on_message` now loads rules, `effective_cfg` copy, `filter_violations`, `route` heat/direct; new `_delete`, `_log`, `_direct`; `_enforce` got an optional `log_channel` arg), `web/modapi.py` (+4 routes: GET/PUT `/mod/automod`, PUT/DELETE `/mod/automod/{rule}`), `web/static/mod.js` (page), `tests/ui_fx_harness.py` (a test's `body_for` may now return `(status, body)` to simulate API errors; backwards compatible), `tests/ui_smoke_modnav.py` (automod is no longer a placeholder).
  - Permissions: GET needs `overview.view` (any staff, read-only view); every write needs `automod.manage` (locked to Admin). Writes are audited with the existing `automod_change` action (previous + new state). Exempt roles / channels / log channel are checked to exist in the server and the bot must be able to send embeds in the log channel.
  - Direct actions (delete / warn / timeout) bypass points; if several direct rules fire on one message the strongest runs once. If Discord refuses the timeout, the message is still deleted + logged and NO case is written.
  - Known limits (deliberate, say so to the user): the flood time-window and banned words are still edited on the Anti-spam page; no per-rule "ban/kick" direct action (ban/kick are only reachable through the points ladder); per-rule log channel replaces (not adds to) the default anti-spam log for that message.
  - Tests this session (all run, stubs for Discord/aiohttp, real SQLite, Playwright with MOCKED api): py_compile all OK; test_automod 93/93; ui_smoke_automod 84/84 at 1440/768/390; ui_smoke_modnav 36/36; every other suite identical to before (old six still fail exactly as documented: appeals 24/33, casemgmt 55/57, eventtrack 29/34, evidence 31/33, logrouting 37/42, modaudit 185/190). `ui_smoke_messages` is flaky (passes 117/117 or fails 1-2 timing checks); I reproduced the same flake on the ORIGINAL Phase 6 ZIP (2 of 4 runs), so it is not caused by 7a.
  - NOT tested: live Discord (real message events, real timeouts/bans, real log channels), the real aiohttp server (handlers are called directly with fakes), real discord.py (only stubs were installed here).
  - Exact next steps: (1) user replies `APPROVED`; (2) read this file + MODERATION_ROADMAP.md; (3) re-run tests; (4) Phase 7b: `moderation.apply_lockdown` resets `@everyone` send_messages to neutral on unlock and wipes pre-existing overwrites -> needs a saved snapshot table + safe restore, `lockdown.use` cap (already exists, Senior), slowmode, new-member restriction; (5) tests, ZIP, update this section; (6) stop and wait.
  - Open questions still unanswered: member Reports intake (build or drop?), the "19 actions" list, appeal state names are a proposal.
- **2026-11-30 (evening) — CHECKPOINT, no code changed.** New session re-verified the Phase 6 ZIP: every Moderation backend suite and UI suite passes with the counts listed below (joinimport 75, actions 111, messages 117 each failed to finish or lost 1 check once while 13 UI suites ran back to back, then passed clean on re-run: timing flakiness under load, not a bug). The six old suites still fail exactly as documented (appeals 24/33, casemgmt 55/57, eventtrack 29/34, evidence 31/33, logrouting 37/42, modaudit 185/190). **Current phase: Phase 6 complete; Phase 7a (AutoMod per-rule management) NOT started, waiting for the user's own `APPROVED`.** Proposed 7a plan: map the existing antispam checks to named rules; additive table `automod_rules` (enabled, threshold, action, exempt roles/channels, log channel); engine uses a rule row when present, else today's `antispam_config` (behaviour unchanged until edited); API `/mod/automod` with locked cap `automod.manage` + audit; real `mod-automod` page; tests. Phase 7b (lockdown): `moderation.apply_lockdown` resets `@everyone` send_messages to neutral on unlock and so wipes pre-existing overwrites; needs a saved snapshot + safe restore. Open: member Reports intake (build or drop?), "19 actions" list never supplied, appeal state names are a proposal.
- **2026-11-30 — PHASE 6d DONE (staff activity + permissions UI). PHASE 6 IS COMPLETE** (6a logs, 6b notes, 6c watchlist = REMOVED by the user, 6d this). **NEXT: Phase 7 (AutoMod + lockdown from the web) - needs the user's own `APPROVED` before starting 7a.**
  - Sidebar: Moderation group now has 12 items; NEW `Staff Activity` (`mod-staff`, needs `audit.view` = Senior by default; also in STAFF_PAGES) and `Permissions` (`mod-permissions`, admin only, NOT in STAFF_PAGES) sit between Staff Notes and Auto Moderation.
  - `utils/staffstats.py` (new, read-only, no tables): builds on `modreports.gather` (cases, appeals decided, evidence; bot's automatic sanctions kept apart) + staff notes written + dashboard actions (`mod_audit` source=dashboard). Roster = non-bot members with a role mapped in `mod_perms` (or legacy `staff_role` = Moderator). Admins/owner appear only if active. Inactive staff = roster with zero activity. Voided cases still count as the moderator's activity (same as the existing `/modreports`).
  - API: `GET /mod/staff?days=1..365` (default 30; UI offers 7/30/90). The existing `GET/PUT /mod/permissions` got ONE backend change: a role deleted in Discord can now be un-assigned (tier null) if it is in the current map; giving a deleted/unknown role a level is still 400.
  - Removed the two stale `watchlist.view/edit` entries from `modperms.CAPS` (they would have shown on the Permissions page). A leftover override row for them, if any, is ignored. The audit action name `watchlist_change` is still in `modauditlog.ACTIONS` (harmless).
  - Permissions page: staff roles (change level, remove, add; bot-managed roles not offered; deleted roles shown as 'Deleted role <id>' so they can be removed) + 'What each level can do' (min level per capability; locked caps shown read-only; 'Not default' / 'Changed' pills). Changes are staged, a counter shows them, **Save** opens a confirm dialog listing them and warning when a feature is opened to LOWER levels, **Discard** reverts. PUT sends only the differences; audited as `permissions_change`. Caps: server owner/Discord Administrators are never affected. `members.import`, `messages.settings`, `permissions.manage`, `automod.manage`, `escalation.manage` are locked (admin only).
  - CSS (additive): `.sa-cell`, `.pm-row` in `style.css` (long names wrap; label above dropdown on phones - a real overlap bug found with a screenshot and fixed).
  - Tests: NEW `tests/test_staffactivity.py` 30/30 (real SQLite, fake Discord), NEW `tests/ui_smoke_staff.py` 72/72 (real Chromium, MOCKED API, 1440/768/390 px). Updated `ui_smoke_modnav` (12 links) 36/36. Re-run green: backend modfoundation 75, modmembers 65, staffnotes 48, memberreports 54, modexec 85, modactions_api 31, modcases 90, msglog 80, membertrack 40, joinimport 49; UI members 114, notes 69, logs 42, appeals 81, messages 117, cases_v2 141, actions 111, joinimport 75.
  - **NOT tested:** live Discord / real aiohttp (e.g. real role lists in /meta, real member rosters on a large server), saving permissions against a real database through the real HTTP stack. Not built (not requested): CSV export of staff activity (the Discord `/modreports` command already has one), per-staff drill-down page.
- **2026-11-30 — EXTRA: Import of old join history DONE (user request, option A: channel chosen in the dashboard).** Member Intelligence page now has an admin-only panel "Import old join history": pick the join-log channel + scan size (1k/5k/20k messages) -> **Scan channel** (read-only preview: counts, first 50 rows) -> **Import N joins** (confirm dialog). Changing channel/size clears the preview. No schema change: writes the EXISTING `member_invites` + `member_events` tables (rollback: `DELETE FROM member_events WHERE data LIKE '%"imported"%'` and `DELETE FROM member_invites WHERE reason LIKE 'Imported from the old join log%'`).
  - `utils/joinimport.py` (new, pure SQL + duck-typed messages): parses the old "Miembro nuevo" embed (author `name (id)`, field `Invitacion usada` -> code + inviter, `Invitacion (no concluyente)` -> candidates). ONLY embeds posted by the bot itself are read (no forging). Named invite is imported as `likely` (never `exact`), not-conclusive as `ambiguous`/`likely`, no invite field as `unknown`; reason text says it came from the old log. Skips: bot joins, members who already have a join row within 10 min, duplicates inside the scan. Re-running imports nothing new.
  - API (`web/modapi.py`): `POST /mod/joinimport/preview` and `/mod/joinimport/run` (needs `confirm:true` + `confirm_count` from the preview, 409 if stale or nothing new). NEW capability `members.import` (admin, LOCKED = cannot be lowered). NEW audit action `join_import`. Validates channel (exists, has history, bot has View Channel + Read Message History), readable errors for Forbidden (400) / Discord outage (502).
  - UI: `miImport()` in `web/static/mod.js` (shown only with `members.import`; staff-only sessions have no /meta so a channel-ID box is used).
  - Tests: NEW `tests/test_joinimport.py` 49/49 (real SQLite, fake Discord), NEW `tests/ui_smoke_joinimport.py` 75/75 (real Chromium, MOCKED API, 1440/768/390 px). Re-run and green: modfoundation 75, modmembers 65, staffnotes 48, memberreports 54, modexec 85, modactions_api 31, modcases 90, msglog 80, membertrack 40; UI modnav 34, members 114, notes 69, logs 42, appeals 81, messages 117, cases_v2 141, actions 111.
  - **NOT tested:** live Discord (real `channel.history` paging/rate limits on 20k messages, real embed objects, the join-log channel's real content), real aiohttp server. The parser follows the embed format in `cogs/logs.py` (`on_member_join`); if your old bot version used different field names, the preview will show 0 found. First live check: open Member Intelligence as admin, choose the join-log channel, Scan, read the preview, Import, open one member's Invites tab.
  - Limits: only joins that were posted to a channel can be recovered; messages deleted from the channel are gone; scan stops at the chosen size (older joins need a bigger scan); the cap `members.import` has no UI in Permissions yet (admin only).
- **2026-11-30 — WATCHLIST REMOVED (user decision: "feels useless").** Phase 6c is cancelled. Removed: sidebar item `mod-watchlist` (Moderation group is now 10 items), the Overview "on watchlist" card, the member `watchlist` filter (API now answers 400 unknown filter), `watchlist` from `/mod/overview` stats and `not_yet`. Left in place on purpose (harmless, nothing reads them): `watchlist.view/edit` entries in `utils/modperms.py` and the `watchlist_change` audit action name. No DB table was ever created. Tests updated: modnav 34/34, modfoundation 75, modmembers 65; all other phase 6 suites re-run green (staffnotes 48, memberreports 54, modexec 85, modactions_api 31, modcases 90, msglog 80; UI members 114, notes 69, logs 42, appeals 81, messages 117). NOT tested: live Discord, real aiohttp server.
- **PHASE 6 IN PROGRESS — 6a Moderator Logs UI DONE, 6b Staff Notes DONE (backend + UI); 6c Watchlist (+ transparent trigger alerts) and 6d staff activity + permission config UI NOT started.** Phases 0-5 approved/done; phase 6 approved by the user on 2026-11-30; work pauses between steps for the user's `continue`. Phase 7a is NOT started; do NOT start it without the user's own reply `APPROVED`.
- Phase 5 summary: appeals workflow (6 states) backend + UI done; member-submitted Reports intake NOT built (user never answered).

### Phase 6b — Staff Notes — what was done
- Reuses the EXISTING `notes` table (the `/nota` data): old notes show up, nothing migrated. New additive table `note_edits` (append-only history of edits/deletes with the old text). Rollback: DROP TABLE note_edits.
- `utils/staffnotes.py` (pure SQL): list (filters text / member / author, LIKE-escaped, 25 per page), get, add (900 chars, same limit as /nota), edit (reason required, unchanged text refused), delete (reason required; row removed like warnings, old text kept in `note_edits` + audit), history.
- New capability `notes.manage` (senior) in `utils/modperms.py`: edit/delete notes written by OTHER people. Authors with `notes.write` (moderator) can edit/delete their own. Reading = `notes.view` (trial). Audit action `note_change` for add / edit / delete with previous text.
- API (`web/modapi.py`): `GET /mod/notes` (+`can`, users), `POST /mod/notes` (numeric member ID; refuses members that aren't in the server and have no case/note here), `POST /mod/notes/{id}/edit`, `POST /mod/notes/{id}/delete` (needs `confirm:true`), `GET /mod/notes/{id}/history` (`notes.manage`; the history is API-only, no UI yet).
- UI (`web/static/mod.js`): real `mod-notes` page (add form, filters, Edit/Delete shown only when allowed, dialogs with required reason, deep link `#/<guild>/mod-notes/<userid>`); the member profile Notes tab now links to it instead of saying "phase 6".
- Tests: NEW `tests/test_staffnotes.py` 48/48 (real SQLite, fake Discord); NEW `tests/ui_smoke_notes.py` 69/69 (real Chromium, MOCKED API, 1440/768/390 px). Updated for intended change: `ui_smoke_modnav.py` 35/35, `ui_smoke_members.py` 114/114 (profile notes text). Re-run and passing: memberreports 54, modfoundation 75, modmembers 65, modexec 85, modactions_api 31, modcases 90, msglog 80; UI appeals 81, messages 117, logs 42. Other UI suites (cases_v2, actions, cases, pages, fx) were green at the end of phase 5 and no shared code they use changed; re-run at phase 6d.
- **NOT tested:** real aiohttp server, live Discord, real data, any note history UI. Existing `/nota` and `/notas` commands are untouched (a note edited or deleted in the dashboard is reflected there because it is the same table).
- Known limits: the API's `not_yet.notes_write` key is still returned by the member profile endpoint (unused by the UI now); no way to view note history in the dashboard.
- Exact next steps: (1) user says `continue`; (2) read this file + roadmap; (3) re-run suites; (4) build 6c Watchlist (new table; reason, risk category, review date, related cases; transparent configurable triggers, NO automatic risk score; caps `watchlist.view` trial / `watchlist.edit` moderator; audit `watchlist_change`; member profile `watchlist` filter and `not_yet.watchlist` hook already exist in 2b), then 6d; (5) tests, ZIP, update this section; (6) stop and wait.

### Phase 6a — Moderator Logs page — what was done
- `web/static/mod.js`: placeholder `mod-logs` replaced by the real page over the EXISTING `GET /mod/audit` (backend from phase 1, cap `audit.view` = senior, unchanged): filters text / staff ID / target ID / action (select filled from the API) / case / from-to dates; columns When, Staff, Action (English labels), Target, Case, Reason + collapsible Before/After; links to member profile and case; read-only, no edit/delete controls (the log is append-only; DB triggers abort UPDATE/DELETE). Text escaped.
- Tests: NEW `tests/ui_smoke_logs.py` 42/42 (real Chromium, MOCKED API, 1440/768/390 px: filters sent, labels, links, XSS, empty state). `ui_smoke_modnav.py` updated (mod-logs no longer a placeholder) 35/35. Backend unchanged (audit already covered by `test_modfoundation` 75 and `test_modaudit` — see pre-existing failures). Other UI suites were green at the end of phase 5 and no shared code changed; re-run them at the next step.
- **NOT tested:** real aiohttp server, real data, live Discord. Only actions made through the V2 dashboard (and `modauditlog.record` callers) are in this log; commands typed in Discord appear in Cases, not here.
- Exact next steps: (1) user says `continue`; (2) read this file + roadmap; (3) re-run suites; (4) build 6b Staff Notes (reuse the existing `notes` table + `/nota` data and caps `notes.view` trial / `notes.write` moderator, audit `note_change`), then 6c, 6d; (5) tests, ZIP, update this section; (6) stop and wait.

### Phase 5b — Appeals page — what was done
- `web/static/mod.js`: the `mod-reports` placeholder is replaced by the real **Reports & Appeals** page (same sidebar item, existing tokens/components): list (state counts line, filters: state, member ID, case number, pager, links to member profile and case) and detail view at `#/<guild>/mod-reports/<id>` (appeal text, appellant, linked case, reviewer, decision info, history). Buttons only appear with the right capability: set state / reopen / assign to me / unassign / add note (`reports.handle`) and Accept / Deny (`appeals.decide`, hidden on closed appeals). Dialogs: note required for Waiting/Closed and for every decision; accept dialog says the sanction is undone. All user text is escaped.
- `web/modapi.py` (small): list returns `users` + `page_size`; detail returns `users`, `can`, linked case; `/mod/me` now also returns `user_id` (used for "Assign to me").
- Tests: NEW `tests/ui_smoke_appeals.py` 81/81 (real Chromium, MOCKED API, 1440/768/390 px: list, filters, empty state, detail, every request body, XSS, cancel, read-only / moderator / closed / decided tiers). Updated for the intended change: `ui_smoke_modnav.py` (mod-reports is no longer a placeholder; 35/35). Re-run and passing: test_memberreports 54, modfoundation 75, modmembers 65, modactions_api 31, modcases 90, msglog 80; UI: members 114, messages 117, cases_v2 141, actions 111, cases 46, pages 41, fx 43. (modexec/membertrack/escalation/warnexpiry/modreports were re-run at 5a and no code they use changed.)
- **NOT tested:** live Discord (accepting an appeal really undoing a ban/timeout), the real aiohttp server, a real browser against the real server, the ACCEPT path through the API. UI was exercised only with mocked payloads built from the documented response shapes. First live check: enable appeals on a test server, appeal a case with a test account, open Reports & Appeals, set Under review, add a note, Deny one and Accept another (check the sanction is lifted and the member is told), then read the Moderator audit.
- Known limits: no member-facing message when set to "Waiting for member"; appeal enable/window not editable here; reports intake not built; 6 state names are my proposal.
- Exact next steps: (1) user replies `APPROVED` for phase 6 (and answers the 5a open questions if they want reports intake); (2) read this file + MODERATION_ROADMAP.md; (3) re-run the suites; (4) implement phase 6 in small steps; (5) tests, ZIP, update this section; (6) stop and wait.

### Phase 5a — Appeals workflow backend — what was done
- **6 states** (my proposal; the user never supplied the original wording): New (`pending`), Under review, Waiting for member, Accepted, Denied, Closed. Accepted/Denied stay in the ORIGINAL `appeals.status`; the triage states (under_review / awaiting_user / closed) live in a NEW table, so no existing record or command changes meaning. An appeal with no workflow row = New.
- Schema (additive, `database/schema.sql`): `appeal_workflow` (one row per triaged appeal: state, assigned_to) and `appeal_events` (history: state | assign | note | decision). Rollback: DROP both tables.
- `utils/memberreports.py` (pure SQL): `counts`, `list_appeals` (filters state/user/case/assignee, 25 per page), `get` (+events), `set_state` (note REQUIRED for Waiting/Closed; no self-handling; decided appeals frozen; can't jump to accepted/denied), `assign` (New -> Under review automatically; appellant can't be reviewer), `add_note`, `decision_block`, `log_decision`. No update/delete of events exists.
- API (`web/modapi.py`): `GET /mod/appeals` (+counts, states), `GET /mod/appeals/{id}` (+events, linked case), `POST .../state | assign | note` (cap `reports.handle`, moderator; audit `report_handle`), `POST .../decide` (cap `appeals.decide`, senior; needs `confirm: true` + note; refuses closed/decided/own appeals; calls the ORIGINAL `utils.appeals.decide`, so accepting still undoes the sanction; audit `appeal_decision`). Ids are strings in JSON.
- Tests: NEW `tests/test_memberreports.py` 54/54 (real SQLite, fake Discord: legacy mapping, transitions, assign, notes, history, filters, permissions, audit, deny through the original `decide`). Re-run and unchanged: modfoundation 75, modmembers 65, modexec 85, modactions_api 31, modcases 90, msglog 80, membertrack 40, escalation 40, warnexpiry 36, modreports 38. Browser UI suites NOT re-run this session (no UI changed). Pre-existing failures unchanged (stale Spanish strings, phase 8): appeals 24/33, casemgmt 55/57, eventtrack 29/34, evidence 31/33, logrouting 37/42, modaudit 185/190.
- **NOT tested:** the ACCEPT path through the API (sanction undo needs real Discord: ban/timeout removal), live Discord, real aiohttp server, any UI (none built yet). Test fake needed `Member.mention` added in the test only.
- Known limits: nothing notifies the member when staff set "Waiting for member" (the note is internal; there is no member-facing reply channel yet); `appeal_config` (enable / window) is shown read-only, not editable here; the `readonly` tier check in the test only asserts 200-or-403 (default for `appeals.view` is trial).
- Open questions for the user: (1) confirm or replace the 6 state names; (2) "Reports" in the roadmap: the project has no member-submitted report system (only moderator activity reports, `utils/modreports.py`). Build a small member-report intake (new table + command + page) in 5c, or leave Reports out? (3) Should "Waiting for member" DM the member?
- Exact next steps: (1) user answers the questions / says continue; (2) read this file + MODERATION_ROADMAP.md; (3) re-run `tests/test_memberreports.py`; (4) build 5b UI + `tests/ui_smoke_appeals.py` (Chromium, mocked API, 1440/768/390); (5) update this section, ZIP; (6) stop and wait.
- Open item for the user: the original "19 actions" list for phase 3a was never supplied (17 built; see `SPECS` in `utils/modexec.py`).

### Phase 4 — Message Manager — what was done
- **Opt-in, retention-limited log.** New tables (additive, `schema.sql`): `msglog_settings` (enabled DEFAULT 0, retention_days DEFAULT 14, range 1-90) and `messages_log` (text, `original` = first version of an edited message, attachments = name+size JSON only, deleted_at/deleted_by, preserved/preserved_by/preserved_at, case_number, reason; UNIQUE(guild_id, message_id)). Rollback: DROP both tables; old code never reads them.
- `utils/msglog.py` (pure SQL, no Discord): settings (+30 s in-memory enabled cache), record/edit/mark_deleted, search (LIKE-escaped, filters: text incl. original, member, channel, state all|deleted|staff_deleted|edited|preserved, case, from/to), `resolve_selection` (ids OR filter, max 200, server-scoped), preserve/release, `prune` (per-server retention, never removes preserved, runs even while OFF), `clear_unpreserved`.
- `cogs/msglog.py` (loaded in `bot.py` after `cogs.membertrack`): `on_message` records ONLY when enabled; skips bots/webhooks/DMs and the existing ignore list; raw edit/delete/bulk-delete listeners only UPDATE rows already recorded (history is never invented); prune every 6 h. Nothing in `cogs/logs.py` / `cogs/membertrack.py` changed.
- `utils/msgmanage.py`: delete/purge. `build_plan` (dry run: per-message verdict = channel exists, bot can view + Manage Messages) and `execute` (re-resolves, `confirm_count` stale guard, PRESERVES the text first, deletes one by one in Discord with per-message result deleted/already_gone/forbidden/failed/skipped, marks rows deleted_by the actor, writes ONE append-only audit entry `message_delete` or `bulk_delete`). Failed deletions stay "not deleted" in the log; their text stays preserved. No author/staff hierarchy is applied (Discord doesn't either; the dashboard tier is the gate).
- Caps (`utils/modperms.py`): existing `messages.view` (trial) and `messages.delete` (moderator); NEW `messages.preserve` (trial) and `messages.settings` (admin, LOCKED: can't be lowered). New audit actions: `message_preserve`, `message_release`, `messages_settings`.
- API (`web/modapi.py`): `GET /mod/messages` (+ settings + stats + user/channel names), `PUT /mod/messages/settings`, `POST /mod/messages/clear` (erase all non-preserved; confirm), `POST /mod/messages/preview`, `POST /mod/messages/delete` (confirm + reason required + optional existing case_number + confirm_count; 409 with `error` on stale/nothing), `POST /mod/messages/preserve`, `POST /mod/messages/release` (reason required). A purge needs at least one filter. `GET /mod/members/{uid}` now returns `message_log` {enabled, retention_days, total, recent[20], channels} (null below `messages.view`); `not_yet.messages` removed.
- UI (`web/static/mod.js` + small CSS block, existing tokens): real `mod-messages` page (settings panel with enable switch that asks for confirmation, retention, erase; filters; select page; Save as evidence; Delete selected; Purge all matching; Release; dialogs with required reason + optional case link; skipped messages listed with reasons). Deep link `#/<guild>/mod-messages/<userid>` pre-filters by member. Member profile Messages tab shows the latest 20 recorded messages + link. Staff-only sessions (no /meta) get a channel-ID box instead of the channel dropdown.
- Tests: NEW `tests/test_msglog.py` 80/80 (real SQLite, fake Discord: opt-in, capture rules, edits/deletes, search/LIKE/SQL-injection, caps, preview/delete/purge/partial failures, evidence + case link + audit, release, retention/prune, clear, profile); NEW `tests/ui_smoke_messages.py` 117/117 (real Chromium, MOCKED API, 1440/768/390 px, XSS, every dialog/request body, tiers, staff-only, deep link). Updated for intended behaviour: `ui_smoke_members.py` (Messages tab now real; 114/114), `ui_smoke_modnav.py` (mod-messages no longer a placeholder; 35/35). Unchanged and passing: modfoundation 75, modmembers 65, modexec 85, modactions_api 31, modcases 90, membertrack 40, escalation 40, warnexpiry 36, modreports 38, ui cases_v2 141, actions 111, cases 46, pages 41, fx 43.
- Pre-existing failures unchanged (stale Spanish test strings, phase 8): appeals 24/33, casemgmt 55/57, eventtrack 29/34, evidence 31/33, logrouting 37/42, modaudit 185/190.
- **NOT tested:** live Discord (real Manage Messages permission errors, rate limits on 200 sequential deletes, raw event payloads from the real gateway: `on_raw_message_edit` uses `payload.data["content"]`), real aiohttp server, a real staff-only session, a real browser against the real server. First live check: on a test server open Message Manager, switch the log ON (confirm dialog), send 3 messages, search them, select two, Delete (reason + case), verify they vanish in Discord, show "Deleted by staff" + "Evidence", then check Moderator audit.
- Honest limits / decisions: only messages recorded while the log was ON can be listed, deleted or purged (no Discord-history purge of unlogged messages); attachment FILES are not archived (names/sizes only; CDN links expire), so "evidence" = the text; preserved messages stay until released (Release button, reason required, audited); preserving/deleting never creates a case, it only links to an EXISTING case number; Case detail page does NOT yet show linked messages (use Message Manager `case=` filter); turning the log OFF keeps existing rows until retention expires or an admin erases them; the existing `/purge` command and `cogs/logs.py` message logs are untouched.
- Exact next steps: (1) user replies `APPROVED`; (2) read this file + MODERATION_ROADMAP.md; (3) re-run tests; (4) implement phase 5 in small steps; (5) tests, ZIP, update this section; (6) stop and wait.
- Open item for the user: the original "19 actions" list for phase 3a was never supplied (17 built; see `SPECS` in `utils/modexec.py`).

### Phase 3b — what was done (approved earlier)
- Backend (earlier account): `utils/modcases.py`, table `case_notes`, 4 caps in `utils/modperms.py` (`cases.export` senior, `cases.void` admin, `warnings.remove` moderator, `escalation.manage` admin), API in `web/modapi.py` (`/mod/cases`, `/mod/cases/{n}` + edit|void|restore|notes, evidence download, `/mod/cases/export`, `/mod/warnings`, `/mod/escalation`).
- UI (this session), all inside the existing Moderation group, existing design tokens:
  - `web/static/app.js` (small edits): `STAFF_PAGES` now includes `cases` + `warns` (staff sidebar shows them); Cases list now calls `/mod/cases`; case number is a link to `#/<guild>/cases/<n>`; voided cases flagged; revoke/undo buttons hidden for staff-only servers (the old revoke route stays admin-only); export buttons (hidden until `/mod/me` says `cases.export`).
  - `web/static/mod.js` (appended): `PAGES.cases` wrapper (list or detail by hash) + `caseDetail` (summary, appeal, staff notes + add, evidence download list, related cases, change history; Edit reason / Void / Restore / Take action buttons only with the right capability; dialogs require a reason); CSV/JSON export via fetch+blob (applies search text, member ID, action and From date; says so in a tooltip; toast if truncated at 5,000); `PAGES.warns` v2 (state filter active/expired/all, user + moderator ID filters, Expiry column, removal needs a reason, escalation + expiry panel with enable switch, add/update/remove threshold, expiry days + log toggle, read-only for non-admins, link to Moderation Actions).
  - `web/static/style.css`: small appended block.
- Tests: NEW `tests/ui_smoke_cases_v2.py` 141/141 (real Chromium, MOCKED API, 1440/768/390 px, includes XSS escaping, staff-only session, read-only tier, void/restore/edit/note/remove/escalation requests). Updated for intended behaviour change: `ui_smoke_modnav.py` (mocks `/mod/cases`, `/mod/warnings`, `/mod/escalation`), `ui_smoke_members.py` (staff now sees Cases/Warnings; admin-only URL redirect now tested with `#/1/levels`). Now passing: modnav 35, members 114, actions 111, cases 46, pages 41, fx 43. Backend suites unchanged and passing: modcases 90, modfoundation 75, modmembers 65, modexec 85, modactions_api 31, membertrack 40, escalation 40, warnexpiry 36, modreports 38.
- Pre-existing failures unchanged (stale Spanish test strings, phase 8): appeals 24/33, casemgmt 55/57, eventtrack 29/34, evidence 31/33, logrouting 37/42, modaudit 185/190.
- **NOT tested:** real aiohttp server / real session cookie as a non-admin staff user; real browser download of evidence files and exports against the real server (the export download is tested against a mock); live Discord. The UI was only exercised with mocked API payloads built from the documented response shapes, so first live check = open Cases, open a case, add a note, export CSV, open Warnings, change an escalation threshold on a test server.
- DECISIONS (user was told, no objection recorded): edit = reason only; dashboard edit needs `cases.edit` (senior) and no longer requires being the case's author; void/restore = admin; adding evidence from the dashboard is not built (stays a command); dashboard notes are append-only; export ignores moderator/status/To-date filters; the old `/cases` and `/warns` admin routes still exist unchanged.
- Known limits: warnings removal is a hard delete (same as before) with the old row kept in the append-only audit log; Cases page list still shows the original filters only.
- Exact next steps: (1) user replies `APPROVED`; (2) read this file + MODERATION_ROADMAP.md; (3) re-run tests; (4) implement phase 4 in small steps; (5) tests, ZIP, update this section; (6) stop and wait.
- Open item for the user: the original "19 actions" list for phase 3a was never supplied (17 built; see `SPECS` in `utils/modexec.py`).

### Phase 3a — what was done
- **ASSUMPTION TO RECONCILE:** the original "19 actions" list is not in any project file. The user said they would paste it but never did (replied `APPROVED` x3). I built **17 actions** (see `SPECS` in `utils/modexec.py`; trivially editable): warn, unwarn, timeout, untimeout, kick, ban, tempban, softban, unban, quarantine, unquarantine, strip, role_add, role_remove, nickname, nickname_reset, voice_disconnect. Channel/server actions (purge, lock, lockdown, slowmode) stay in phases 4/7b. If the user's list differs, add/rename in `SPECS` only.
- New `utils/modexec.py`: `Spec` registry, `clean_request`, `build_plan` (dry run, no writes, per-target verdicts: tier cap, bulk needs `actions.high`, hierarchy vs actor AND bot, bot permissions, state), `execute` (re-checks everything; `confirm_count` stale-preview guard; reuses `modlog.create_case`, `modactions.revoke_*`, `temp_actions`; audit via `modauditlog`).
- Reason required for punitive actions, optional for reversals/role/nickname/voice. Role/nickname/voice actions are audit-only (no case). Quarantine refuses if no role configured. DM toggle via `modlog.create_case(force_dm=)`.
- API (`web/modapi.py`): `GET /mod/actions`, `GET /mod/actions/context`, `POST /mod/actions/preview`, `POST /mod/actions/execute`; each calls `self.need(...)`.
- UI (`web/static/mod.js`): real `mod-actions` page (action select by group, member search chips / pasted IDs, per-action params, preview table, confirm dialog, result table, escalation notes); "Take action" link from member profile (`#/<guild>/mod-actions/<userid>`). CSS `.ma-*`.
- Small edits: `utils/modlog.py` (`unquarantine` meta, `force_dm`), `utils/modauditlog.py` (`voice_disconnect`), `utils/modactions.py` (FILTER_ACTIONS).
- Tests: `tests/test_modexec.py` 85/85, `tests/test_modactions_api.py` 31/31, `tests/ui_smoke_actions.py` 111/111 (1440/768/390 px, mocked API), `ui_smoke_modnav.py` 35/35 (updated). Everything else at baseline; pre-existing failing suites unchanged: appeals 24/33, casemgmt 55/57, eventtrack 29/34, evidence 31/33, logrouting 37/42, modaudit 185/190.
- **NOT tested live (no Discord/network here):** real Discord permission/hierarchy errors, DM delivery (banned/kicked users may be unreachable), kick case created before the Discord kick (parity with `/kick`), audit-listener dedupe of dashboard-created cases (assumed via `modaudit._recent_case`, 300 s).
- Next: 3b (Cases v2 related/notes/evidence/export/edit, Warnings v2, escalation settings UI). Wait for approval.

### Phase 2b — what was done### Phase 2b — what was done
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

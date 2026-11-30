# MODERATION V2 — PHASE 0 AUDIT

Project: Zyn Bot (Discord bot + web dashboard). Source audited: `W 5` from `W5-translation-progress.zip`. No source code was changed in Phase 0.

## 1. Stack
- Python, discord.py 2.4+, SQLite via `aiosqlite` (`database/db.py`, `schema.sql`, additive `_migrate` / `_migrate_audit`).
- Dashboard: aiohttp server `web/server.py` (1129 lines, one class, routes registered at lines ~88-143) + vanilla-JS SPA
  (`web/static/app.js` 1245 lines, hash routing `#/<guild>/<page>`, `NAV` array, `PAGES.<id>` render functions, helpers `pagedTable`, `confirmDialog`, `sectionPage`, `dataTable`, `toast`, `send`) + `style.css`.
- Settings pages are schema-driven (`web/schema.py`): one entry gives validated API + rendered form.
- Slash commands are Spanish; dashboard UI is English.
- Intents: members + message_content ON. Dependencies: discord.py, aiosqlite, python-dotenv, Pillow, aiohttp, cryptography, wavelink.

## 2. Sidebar today (`NAV` in app.js)
Overview · Protection (Anti-nuke, Anti-raid, Anti-spam, Word filter, Trusted users) · **Moderation (Cases, Warnings)** · Tickets (4) · Community (2) · Server (4) · Music (2).
Adding pages = new `NAV` rows with group "Moderation" + new `PAGES.*` functions. Nothing else in the shell has to change.

## 3. What already exists (reusable)
| Area | Where | State |
|---|---|---|
| Cases | table `cases` (+ columns added by migration: source, status, ends_at, resolved_*, audit_entry_id, target/moderator/channel names, voided_*, edited_at), `utils/modlog.create_case`, `utils/modactions.py`, `utils/modaudit.py`, `cogs/logs.py` | Solid. Dashboard Cases page has search, filters (member/moderator/action/status/date), pagination, Unban/Remove-timeout buttons. `moderator_id=0` = unknown (never invented). |
| Case edit / void / restore + audit | `cogs/casemgmt.py`, `utils/casemgmt.py`, table `case_audit` | Commands only. Not in dashboard. Edit = reason only. Void is administrative (does not undo punishment). |
| Warnings | table `warns` (+`expired_at`), `utils/warnexpiry.py`, `/warn /warns /delwarn /clearwarns` | Dashboard page lists + removes. Expiry is a single global "days" setting. No "issue warning" from dashboard. |
| Escalation | `utils/escalation.py`, `cogs/escalation.py`, tables `escalation_config/rules/history` | Already configurable thresholds (timeout/kick/ban) via commands. **No dashboard UI.** Reuse, do not rebuild. |
| Evidence | `utils/evidence.py`, table `case_evidence`, files in `data/evidence/` | Commands only; files stored locally. |
| Appeals | `utils/appeals.py`, `cogs/appeals.py`, tables `appeal_config`, `appeals` | Commands only. Statuses pending/accepted/denied, one appeal per case (UNIQUE), kick not appealable. |
| Staff notes | table `notes` (guild,user,author,content,created_at), `/nota /notas` | Commands only. No category / related case / edit / delete audit. |
| Mod activity reports | `utils/modreports.py`, `cogs/modreports.py` | Staff **activity** summaries + CSV. NOT user reports (name collision — see risks). |
| Dashboard action log | table `web_actions` | Logs unban/untimeout from panel (incl. denied). Narrow. |
| Moderation commands | `cogs/moderation.py` | ban/unban/softban/kick/timeout/untimeout/warn/purge (filters)/slowmode/lock/unlock/lockdown/clonar/role give-remove-mass. |
| Lockdown | `/lockdown`, `cogs/antiraid.py` | Flips `@everyone` send_messages per channel; **does not save original permissions** (spec §15 requires it) — to verify deeper in Phase 7. |
| Auto-mod | `cogs/antispam.py`, `antispam_config`, `filtered_words`, `antiraid_config`, `antinuke_config`, dashboard pages | Working global config. Spec wants per-rule enable/action/exempt roles+channels/log destination/escalation: only partly covered. |
| Temp punishments | table `temp_actions` + 60 s sweep in `cogs/tasks_cog.py` | Reuse for tempban/quarantine expiry. |
| Event logging | `cogs/logs.py`, `cogs/eventlogs.py`, `utils/eventtrack.py`, `utils/logrouting.py` | Posts embeds to Discord channels. **Nothing is persisted to DB** except cases. |
| Invite detection | `cogs/logs.py` `_used_invite` | In-memory cache of invite uses; shown in the join log embed only. **Not persisted.** |
| Tickets + transcripts | `cogs/tickets.py`, `utils/transcripts.py` | Possible basis for ModMail (Phase 9 / optional). |

## 4. Permissions today
- Bot: `helpers.is_staff` (admin/owner/staff_role/admin_role/manage_messages/moderate_members), `is_admin` (admin/owner/admin_role). Command checks in `utils/checks.py`.
- **Dashboard: access = `is_admin` only** (OAuth `identify`, session in memory, HttpOnly cookie, CSRF via `X-Requested-With: zyn-dashboard`, per-guild `_authorize`). There is no moderator tier, so the spec's six levels (Owner / Admin / Senior / Mod / Trial / Read-only) need a new layer: configurable mapping role → tier, enforced in a server-side helper used by every new endpoint.
- Sessions are in-memory (lost on restart) — acceptable, noted.

## 5. Gaps vs. spec (must be built)
1. **No persisted member event timeline** (joins/leaves/role/nickname/voice/message edit-delete are only sent to Discord log channels). Timeline "only shows what the bot tracked" → needs a `member_events` table written by existing listeners from the moment it ships; no back-fill, stated in UI.
2. **No message store** → Message Manager can only search messages recorded after install. Message content is personal data: propose opt-in per server, configurable retention (default 14 days), text only + attachment URLs/metadata, excluded channels via existing `ignored`.
3. **No invite persistence** → new `member_invites` (code, inviter, confidence: exact / ambiguous / unknown). Attribution is inference; vanity URLs / expired invites stay "unknown".
4. **No member profile API** (search by name/ID, account age, join date, roles, invited-by).
5. **No dashboard-initiated punishments** (only lifting). Need one shared action executor (reuse `modactions.py`, `modlog.create_case`) used by both commands and dashboard, with role-hierarchy + bot-permission checks and DM option.
6. **No user reports** table/flow; **no ModMail**; **no watchlist**; no staff notes UI; no unified moderator audit log (`case_audit` + `web_actions` are partial and separate).
7. Appeals/escalation/evidence have no dashboard pages; appeal statuses are 3 vs. spec's 6.
8. Cases lack: related cases, internal notes, per-case evidence in dashboard, export, edit beyond reason.
9. Lockdown has no saved-permission snapshot / restore; no slowmode or verification-escalation controls on dashboard.
10. Tiered permissions (above).

## 6. Proposed data model (all additive, `CREATE TABLE IF NOT EXISTS` / `ADD COLUMN`; nothing dropped)
`mod_perms` (role→tier, per-tier capability overrides) · `mod_audit` (append-only; no UPDATE/DELETE endpoint; actor, action, target, case, before/after JSON) · `member_events` · `member_invites` · `messages_log` (+ `message_config` opt-in/retention) · `member_reports` (+ evidence reuse `case_evidence` via nullable `report_id`) · `watchlist` (+ `watch_triggers`) · notes: ADD COLUMN category, case_number, edited_at, deleted_at (soft delete, audited) · appeals: ADD COLUMN assigned_to, internal status mapping (denied→"rejected" shown; stored values unchanged) · cases: ADD COLUMN related (JSON), internal_notes via `case_notes` table · `lockdown_snapshots` · `automod_rules` (per-rule config, migrated from `antispam_config` defaults without deleting it) · optional `modmail_*`.
Rollback guidance per migration: new tables are simply ignorable/droppable; new columns are nullable and unused by old code.

## 7. Risks / constraints
- **Name collision**: existing "modreports" = staff activity. New feature = "member reports"; separate tables/modules/route names (`/mod/reports`).
- `server.py` is one 1100-line file: new APIs go in a new module `web/modapi.py` (registered from `server.py` with ~5 lines) to limit regressions and keep diffs small.
- `app.js` likewise: new pages in a new file `web/static/mod.js` loaded after `app.js` (adds to `NAV`/`PAGES`); edit to `app.js` limited to making `NAV` extensible + the Moderation rows. Needs your OK (touches the existing sidebar array only).
- Discord limits: bulk delete only <14-day-old messages, 100 per call; can't read history without perms; role hierarchy; audit-log attribution is best-effort (existing code already handles this honestly).
- Dashboard writes call live Discord via `self.bot` — can only be truly verified with a running bot.

## 8. Test baseline (this sandbox)
- No network/pip here: `aiohttp` and `discord.py` are **not installed**; the repo's suites run against stubs (`tests/stubs.py`).
- Baseline run, before any change: music suites, escalation, modreports, warnexpiry all pass. **Pre-existing failures:** appeals 24/33, casemgmt 55/57, eventtrack 29/34, evidence 31/33, logrouting 37/42, modaudit 185/190. I did not investigate causes (may be stub/sandbox artifacts: e.g. the repo's `TEST_REPORT.md` expects them to pass). Please run them on your machine so we know the true baseline; I will not "fix" them without telling you.
- Consequence: web handlers will be tested with fakes + real-Chromium UI tests where possible; live Discord behavior is not testable here and will be flagged per feature, never claimed as verified.

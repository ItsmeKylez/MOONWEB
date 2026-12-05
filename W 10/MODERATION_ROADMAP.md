# MODERATION V2 — ROADMAP (proposed, awaiting approval)

Rules: additive only · no redesign · one phase at a time · ZIP + HANDOFF after each · stop and wait for approval.
Phases are your 0-8, with the two heaviest split so each fits a Free-plan session. Do you approve these splits?

| Phase | Scope | Main files (new unless "edit") | Status |
|---|---|---|---|
| 0 | Audit + plan | MODERATION_AUDIT.md, MODERATION_ROADMAP.md, HANDOFF.md | **DONE — awaiting approval** |
| 1 | **DONE — awaiting approval.** Foundation: 11-item Moderation nav (pages not yet built show an honest "Coming in phase N" page, no dead links), Overview with real stats, tiered permission helper, `mod_audit` append-only log, shared API module | `web/modapi.py`, `web/static/mod.js`, `utils/modperms.py`, `utils/modauditlog.py`; edit: `server.py` (register routes), `app.js` (NAV), `db.py`/`schema.sql` (additive) | done |
| 2a | **DONE — awaiting approval.** Persist events: `member_events`, `member_invites` written from existing listeners; opt-in notes | edit `cogs/logs.py` (add DB writes only) | done |
| 2b | **DONE — awaiting approval.** Member Intelligence: search, filters, profile, 7 tabs, staff-only server access | `utils/memberintel.py`, `web/modapi.py`, `mod.js`; small edits: `server.py` (session), `app.js` (staff nav) | done |
| 3a | Shared action executor + Moderation Actions page (all 19 actions, hierarchy/permission checks, DM toggle, confirmations, bulk preview) | `utils/modexec.py`, edit `modactions.py` minimally | **DONE — awaiting approval** (17 actions; original 19-list never supplied) |
| 3b | Cases v2 (related, notes, evidence, export, edit fields, audit view) + Warnings v2 + escalation settings UI (reuse `utils/escalation.py`) | `mod.js`, `modapi.py` | **DONE — awaiting approval** (backend + UI; see HANDOFF) |
| 4 | Message Manager (needs `messages_log`, opt-in + retention), purge tools, evidence preservation, case link | `utils/msglog.py`, `utils/msgmanage.py`, `cogs/msglog.py` | **DONE — awaiting approval** (backend + UI; see HANDOFF) |
| 5 | Reports & Appeals (6-status appeals mapped onto existing data) | `utils/memberreports.py` | **DONE — awaiting approval** (appeals backend + UI; member Reports intake NOT built, see HANDOFF) |
| 6 | Moderator Logs UI, Staff Notes, Watchlist (+ transparent trigger alerts), staff activity, permission config UI | | **DONE** — 6a Logs UI, 6b Staff Notes, 6c Watchlist REMOVED by the user (2026-11-30), 6d staff activity + permissions UI DONE; extra: old join-history import DONE |
| 7a | AutoMod rule management (per-rule config; engine reuses existing antispam logic) | `utils/automod.py`; edit `cogs/antispam.py`, `modapi.py`, `mod.js`, `schema.sql` | **DONE — awaiting approval** (backend + UI; see HANDOFF) |
| 7b | Raid/lockdown with saved permission snapshots + safe restore, slowmode, new-member restriction | `utils/lockdown.py`; edit `cogs/moderation.py`, `cogs/antiraid.py`, `modapi.py`, `mod.js`, `schema.sql` | **DONE — awaiting approval** (backend + UI; see HANDOFF) |
| 8 | Full regression, final report, deployment + rollback docs, final ZIP | `FINAL_TEST_REPORT.md`, `MODERATION_V2_DEPLOYMENT.md`, `PROPOSED_test_string_updates.diff.txt` | **DONE — awaiting approval** (docs only, no source change; see HANDOFF) |
| 9 (optional) | ModMail on top of ticket infrastructure | | not started |

## Decisions I need from you
1. **Message storage**: OK to add an opt-in, retention-limited message log (default off, 14 days)? Without it, Message Manager and "Messages" tab can only show nothing.
2. **Permission tiers**: map Discord roles to the 6 tiers in a dashboard settings page; Discord Administrators/owner always = Admin/Owner. Keep today's behavior (admins only) until you assign roles. OK?
3. **HANDOFF.md**: the project already has one (music/stage notes). I put the Moderation V2 section at the TOP and kept the old content below. OK?
4. **UI edits**: allowed to edit `app.js` NAV array and load a new `mod.js`? (Alternative: put everything in app.js — bigger diff.)
5. **Phase splits** (2a/2b, 3a/3b, 7a/7b) fine?
6. Please run the existing test suites on your machine and tell me which fail (see audit §8).

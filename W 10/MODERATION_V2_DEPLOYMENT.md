# MODERATION V2 — DEPLOYMENT, ROLLBACK AND FIRST LIVE CHECK

Read `FINAL_TEST_REPORT.md` first: it says what was tested (stubs + mocked API) and what was not (live Discord).

## 1. What changes when you deploy

- **No new environment variables** and no new Python packages. Same `requirements.txt`.
- **No manual migration.** `database/schema.sql` is executed on every start (`CREATE ... IF NOT EXISTS`), so new tables appear on first start. Tested: applying it twice to a pre-V2 database creates the tables and leaves every old row unchanged.
- Two new cogs are loaded by `bot.py`: `cogs.membertrack`, `cogs.msglog`.
- Intents are unchanged: Server Members and Message Content must stay ON (Developer Portal).
- The dashboard must be enabled as before (`DASHBOARD_ENABLED=1`, OAuth settings in `.env.example`).
- **Back up `data/bot.db` (and `data/evidence/`) before the first start.** One file copy is the simplest full rollback of data.

## 2. Discord permissions the bot needs

| Permission | Needed for |
|---|---|
| View Audit Log | naming the real moderator on kicks/bans/timeouts (else logged as Unknown) |
| Ban Members | ban, unban, tempban, softban, appeal accept undoing a ban |
| Kick Members | kick |
| Moderate Members | timeouts, removing timeouts |
| Manage Roles (bot role ABOVE the target roles) | quarantine, role add/remove, strip, new-member restriction |
| Manage Nicknames | nickname actions |
| Move Members | voice disconnect |
| Manage Channels | lock/unlock, lockdown, slowmode |
| Manage Messages + Read Message History | Message Manager delete/purge |
| Manage Server | reading invites (invite attribution; without it every join is stored as "unknown") |
| View Channel + Send Messages + Embed Links in log channels | all log posts, AutoMod per-rule log channel |

## 3. The 15 tables Moderation V2 added

| Table | Added in | Purpose |
|---|---|---|
| `mod_perms`, `mod_perm_overrides` | 1 | role → staff tier, per-server capability overrides |
| `mod_audit` (+ triggers `mod_audit_no_update`, `mod_audit_no_delete`) | 1 | append-only moderator audit log |
| `member_events`, `member_invites`, `invite_codes` | 2a | member timeline, join/invite attribution |
| `case_notes` | 3b | internal notes on cases |
| `msglog_settings`, `messages_log` | 4 | opt-in, retention-limited message log (OFF by default) |
| `appeal_workflow`, `appeal_events` | 5 | appeal triage states + history |
| `note_edits` | 6b | history of staff-note edits/deletes |
| `automod_rules` | 7a | per-rule AutoMod overrides |
| `lockdown_snapshots`, `newmember_restriction` | 7b | saved @everyone permissions during lockdown; new-member restriction setting |

No column was added to any existing table. Existing tables the dashboard reads/writes as before: `cases`, `warns`, `notes`, `appeals`, `antispam_config`, `temp_actions`, `escalation_*`, `case_evidence`.
Reused data: old `/nota` notes show in Staff Notes; old appeals show as "New".

## 4. Behaviour that is the same until you change something

- Dashboard access: server admins/owner as before. Other staff get access only after an admin maps a Discord role to a tier on Moderation → Permissions (28 capabilities; some are locked to admin).
- AutoMod: a rule with no saved override follows the existing Anti-spam settings exactly.
- Message log: OFF until an admin switches it on.
- New-member restriction: OFF until an admin enables it.
- **Behaviour that does change:** unlocking now restores each channel to exactly what it was when locked (before, unlock reset to neutral and made read-only channels writable). Join-log embeds show "Invitacion usada" only for an exact match; uncertain matches appear as "not conclusive" with candidate codes.

## 5. Rollback

**Important:** because `schema.sql` runs at every start, dropping a V2 table while V2 code is running just recreates it empty. The reliable rollbacks are:

1. **Code only (recommended):** redeploy the previous ZIP. The 15 tables stay in the database and are ignored by the old code (they are not read by pre-V2 code). Nothing else is needed.
2. **Code + data:** stop the bot, redeploy the previous ZIP, restore the backup of `data/bot.db`. You lose everything recorded since the backup (cases, warnings, etc.), so prefer option 1.
3. **Remove the tables too (optional, only with pre-V2 code deployed):**
   `DROP TRIGGER IF EXISTS mod_audit_no_update; DROP TRIGGER IF EXISTS mod_audit_no_delete;` then
   `DROP TABLE` for each of the 15 tables above. This deletes the audit log, message log, member timeline and AutoMod overrides permanently.

Partial rollbacks that keep V2 running:
- Turn the message log off (page toggle). Erase stored messages from the same page.
- Remove one AutoMod override: "Reset to server-wide" on the rule; or `DROP TABLE automod_rules` is NOT safe to do while V2 code runs (it will be recreated empty, which is equivalent to resetting all rules).
- Imported old join history: `DELETE FROM member_events WHERE data LIKE '%"imported"%'` and `DELETE FROM member_invites WHERE reason LIKE 'Imported from the old join log%'`.
- A lockdown stuck on: Moderation → Lockdown → Unlock server (restores from snapshots).

## 6. First live check (on a TEST server, in this order)

1. Start the bot. Open the dashboard → Moderation shows 13 items; Overview loads.
2. Permissions: map one role to Moderator, log in with a test account holding it, confirm it sees only the Moderation group and cannot open Permissions.
3. Members: search a member, open the profile; join with a test account via a known invite and read `SELECT * FROM member_invites ORDER BY id DESC LIMIT 3;`.
4. Actions: warn a test member from the dashboard (preview → confirm); check the case, the DM and the Moderator audit log. Try a timeout, then untimeout.
5. Message Manager: switch the log ON (confirm), send 3 messages, search, select two, Delete with a reason; confirm they vanish in Discord and show as "Deleted by staff".
6. Appeals: enable appeals, appeal a case with a test account, set Under review, add a note, Deny one and Accept another; confirm the sanction is lifted.
7. Auto Moderation: edit one rule (e.g. mentions → delete), trigger it, confirm delete + log.
8. **Lockdown (most important):** make one channel read-only and one with an explicit allow for @everyone → Lock server → Unlock server → confirm both are exactly as before. Then change a slowmode and enable the new-member restriction for 2 minutes and join with a test account (role added, then removed after ~2–3 min).
9. Join history import (optional): Member Intelligence → Scan → read preview → Import.

If any step fails, stop, note the step and the error text, and use rollback option 1.

# MODERATION V2 — FINAL TEST REPORT (Phase 8)

Run date: 2026-12-01 (UTC). Source: `Zyn-Bot-Moderation-V2-Phase7b-checkpoint.zip`.
No bot source code was changed in Phase 8 (documentation only).

## 0. Read this first

Everything below was run in a sandbox with **stubbed Discord and aiohttp**, a real SQLite database,
and (for the dashboard) real Chromium against a **mocked API**. That proves the logic, the database
behaviour and the page behaviour. It does **not** prove anything about live Discord. Section 4 lists
exactly what was never tested; please run the live checklist in `MODERATION_V2_DEPLOYMENT.md`.

## 1. Result summary

| Group | Suites | Result |
|---|---|---|
| Moderation V2 backend | 15 | all pass, except 2 time-of-day checks in `test_modfoundation` (see 2.1) |
| Music backend (not changed by V2) | 7 | all pass |
| Older bot features (escalation, warn expiry, mod reports) | 3 | all pass |
| Older suites with stale Spanish test wording | 6 | fail as before; **proved to be wording only** (see 2.2) |
| Dashboard in a real browser (1440 / 768 / 390 px, mocked API) | 16 | all pass, 1,227 checks |

## 2. The failures, explained

### 2.1 `test_modfoundation` 73/75
The two failing checks are "cases today" and the 14-day chart. The test creates a case dated 1 hour
ago and expects it to count as "today". Run between 00:00 and 01:00 UTC, that case belongs to
yesterday. I printed the real value at 00:27 UTC: `cases_today = 2`, expected >= 3. **Test artifact, not a
product bug.** Expected to pass 75/75 after 01:00 UTC; I could not re-run it later in the day inside this session.

### 2.2 The six older suites (appeals, casemgmt, eventtrack, evidence, logrouting, modaudit)
Cause: the bot's user-facing text was translated from Spanish to English at some earlier point, and
these six test files still look for the Spanish wording (e.g. test wants `"activadas"`, code returns
`"This server does not have appeals enabled."`).

Proof that nothing else is wrong: I changed **only the expected strings** in copies of the six tests
(source untouched, copies discarded) and re-ran them:

| Suite | Before | With updated wording |
|---|---|---|
| test_appeals | 24/33 | 33/33 |
| test_casemgmt | 55/57 | 57/57 |
| test_evidence | 31/33 | 33/33 |
| test_eventtrack | 29/34 | 34/34 |
| test_logrouting | 37/42 | 42/42 |
| test_modaudit | 185/190 | 190/190 |

The exact edits are saved, **not applied**, in `PROPOSED_test_string_updates.diff.txt`. Applying them is
your decision.

### 2.3 Side finding: the translation is only partly done
These user-visible strings are still Spanish (or mixed) in the bot, in the same messages as English text:
- case line value: `por <@id> · ✏️ edited` (`utils/casemgmt.py`)
- thread/event diff labels `Nombre`, `Archivado`, `Bloqueado`, `Descripcion`, `Inicio` (`utils/eventtrack.py`)
- `Me faltan permisos en #canal: Send messages.` (`utils/logrouting.py`)
- appeals: `Han pasado mas de N dia(s)...`, `Ya tienes N apelaciones pendientes...` (`utils/appeals.py`)
- evidence: `Un caso admite como maximo N evidencias.` (`utils/evidence.py`)
- `Moderador` / `Ninguno: el aislamiento caduco por si solo` (`utils/modaudit.py`)
Not part of Moderation V2. No action taken. A translation sweep is optional follow-up work.

## 3. Full results

### Backend
| Suite | Result |
|---|---|
| test_lockdown (7b) | 92/92 |
| test_automod (7a) | 93/93 |
| test_staffactivity | 30/30 |
| test_joinimport | 49/49 |
| test_staffnotes | 48/48 |
| test_memberreports (appeals workflow) | 54/54 |
| test_msglog | 80/80 |
| test_modcases | 90/90 |
| test_modexec | 85/85 |
| test_modactions_api | 31/31 |
| test_modmembers | 65/65 |
| test_membertrack | 40/40 |
| test_modfoundation | 73/75 (see 2.1) |
| test_escalation | 40/40 |
| test_warnexpiry | 36/36 |
| test_modreports | 38/38 |
| music: dash 55, errors 7, health 47, hub 34, idle 45, manager 63, pool 75 | all pass |

### Dashboard (real Chromium, mocked API)
actions 111 · appeals 81 · automod 84 · cases 46 · cases_v2 141 · fx 43 · joinimport 75 · lockdown 111 ·
logs 42 · members 114 · messages 117 · modnav 37 · music 43 · notes 69 · pages 41 · staff 72.
`ui_smoke_cases_v2` needs more than 55 s on this machine; it passed at 141/141 with a 200 s limit.
Earlier sessions saw rare one-check timing flakes in `messages`, `actions`, `joinimport` under load; none occurred this run.

### Upgrade / data-preservation test (new in Phase 8)
Built a database from the schema as it was before Moderation V2 (41 tables), inserted rows into
`cases`, `warns`, `notes`, `appeals`, `antispam_config`, applied the current `schema.sql` **twice**:
- 15 new tables created (list in the deployment doc), no other table added, no column added to an existing table
- all old rows identical before and after (both applications)
- the two `mod_audit` triggers (block UPDATE and DELETE) exist

## 4. NOT tested — needs a live check

- Live Discord of any kind: real permission/hierarchy errors, DM delivery, rate limits (locking a large server one channel at a time, purging 200 messages, scanning 20k messages), real gateway payloads.
- Lockdown: real `set_permissions` / `overwrite=None` behaviour; real slowmode edit.
- New-member restriction: real joins; the `tasks_cog` loop that removes the role (source check only).
- Auto Moderation: real message events, real timeouts/bans, real log channels.
- Appeals: accepting an appeal really undoing a ban/timeout.
- Invite attribution with real invite counters; the old-join-log import against the real channel.
- Real aiohttp server and the real OAuth session, including a real non-admin staff login (handlers were called directly with fakes; pages ran against mocked API data).
- Other browsers than Chromium, real touch devices, long-session performance.
- Large servers (member search walks the member cache in memory; not load-tested).

## 5. Known limits (decisions, not bugs)

- 17 actions are built in `SPECS` (`utils/modexec.py`). The original "19 actions" list was never supplied.
- Member-submitted **Reports intake was not built**. "Reports & Appeals" covers appeals only. The Overview card "open reports" and the member profile Reports tab still say "Arrives in phase 5", which is misleading until you decide to build or drop Reports.
- The 6 appeal state names are a proposal.
- Message Manager only sees messages recorded while the opt-in log was ON; attachment files are not archived.
- Lockdown: text channels only; no exclusion list; an anti-raid unlock timer is lost if the bot restarts (the Lockdown page shows locked channels and has Unlock server). A lockdown active *before* upgrading has no snapshots, so automatic unlocks do nothing for it.
- Watchlist was removed at your request.
- Evidence files live on the bot's disk; on hosts with an ephemeral filesystem mount a volume on `data/`.

# FEATURE ROADMAP (Zyn Bot)
Updated 2026-12-05 (after Feature 5 Stage 5B). Approval from the user is required before each new phase/stage. Details live in HANDOFF.md.

## Original expansion (3 features)
| Feature | Status | Gaps vs the original description |
|---|---|---|
| 1 Self-Service Panel | Complete (member pages, requests, staff queue) | Dashboard editor/publishing for role panels: DONE (backend + UI), not tested live |
| 2 Server Activity Feed | Complete | Message text (opt-in log, `messages.view` staff only) + actor (audit log, best effort): DONE (4A backend + 4B UI), not tested live; history starts at first run |
| 3 Announcement Manager | Complete | Multi-channel with per-channel delivery: DONE (backend + UI, not tested live); sent messages can't be edited/deleted from the dashboard |

## Gap-closing phase (approved option A, 2026-12-05)
| Stage | Content | Status |
|---|---|---|
| 1 | Role panel editor: backend, `/mod/panels`, publish/unpublish, tests | DONE (74 checks) |
| 2 | Role panel editor: dashboard UI page `ss-panels` + UI tests | DONE (132 checks) |
| 3 | Multi-channel announcements with per-channel delivery status (`announcement_targets`) | DONE (67 backend + 126 UI checks) |
| 4A | Activity Feed gaps: backend (message text from the opt-in log for `messages.view` staff; audit-log actors for channel/role/nickname/role changes) | DONE (47 checks, fake Discord, not tested live) |
| 4B | Activity Feed gaps: UI in `activity.js` (text block, "by <name>", "who: unknown") + UI tests | DONE (171 checks in ui_smoke_activity) |
| 4C | Full regression, ZIP, docs | DONE (all suites at baseline; see HANDOFF.md) |

## Later roadmap (not approved)
4 Member Management & Onboarding, 5 Role Management Center, 6 Automation & Workflow Builder.
Audit and staged proposal written 2026-12-05: see `ROADMAP_AUDIT_4_5_6.md` (suggested order 5, 4, 6).

| Feature 5 stage | Content | Status |
|---|---|---|
| 5A | Read-only role overview + risk audit, backend `GET /mod/roles`, cap `roles.view`, 36 checks | DONE (2026-12-05, fake Discord only) |
| 5B | Roles page for the overview/risks + `ui_smoke_roles` 81 checks | DONE (2026-12-05, mocked API only) |
| 5C-lite | Read-only "Members with this role" (backend + UI, `test_rolemembers` 29, `ui_smoke_roles` 132) | DONE (2026-12-05, fakes / mocked API only). Grant/remove ALREADY EXISTS in Moderation Actions (`role_add`/`role_remove`, Senior), so the old 5C/5D was not rebuilt |
| 5C-link | "Change this role" link opening Moderation Actions pre-filled (UI only, `ui_smoke_rolelink` 51) | DONE (2026-12-06, mocked API only). Server checks, Preview, confirm and audit unchanged |
| 5E-a | Temporary roles: optional duration on "Add a role", table `temp_roles`, expiry loop (`test_temproles` 28) | DONE (2026-12-06, fakes only; no UI file changed, form already shows the Duration field) |
| 5E-b | List of active temporary roles + cancel button (backend + Roles page UI; `test_temproles_api` 24, `ui_smoke_temproles` 45) | DONE (2026-12-06, fakes / mocked API only). Feature 5 complete as planned |
| 5E | Temporary roles | DONE as 5E-a + 5E-b (rows above; this line was stale) |
| F4-4D-a | Feature 4: read-only Member Intelligence filters `no_roles`, `no_avatar`, `unverified` (`test_memberlists` 14, `ui_smoke_members` 120) | DONE (2026-12-06, fakes / mocked API only). First and only Feature 4 stage so far |
| F4-4A | Feature 4: onboarding roles backend (several join roles, role after verification, role removed after verification; `test_onboarding` 55) | DONE (2026-12-06, fakes only, NO UI yet) |
| F4-4B | Feature 4: Onboarding page (UI for 4A; `ui_smoke_onboarding` 63) | DONE (2026-12-06, mocked API only) |
| F4-4C | Feature 4: onboarding progress (member checklist page + staff card; `test_onboarding_progress` 39, `ui_smoke_onboardprogress` 102) | DONE (2026-12-06, fakes / mocked API only; no schema change) |
| F4-4D-b | Feature 4: CSV export of member lists (admin-only, audited; `test_memberexport` 39, `ui_smoke_memberexport` 69) | DONE (2026-12-06, fakes / mocked API only; no schema change) |
| F4-4E | Feature 4: select members -> Moderation Actions (UI only; `ui_smoke_memberbulk` 51; plan in `PLAN_4E_bulk_actions.md`) | DONE (2026-12-06, mocked API only). Bulk DM reminder (4E-2) not built |

| F6-6A | Feature 6: automation engine, validation, loop guard, limits, dry-run (`test_automation_engine` 74) | DONE (2026-12-06, fakes only; not wired into the bot, no UI/API, no real actions) |
| F6-6B | real actions (role, DM, post, note), member-event hook, `/mod/automations` API, caps, audit (`test_automation_live` 80) | DONE (2026-12-06, fakes only; NO UI; live in the bot but inert until an admin enables a rule through the API) |
| F6-6C/6D | builder UI, run history page | DONE locally (not live-tested) |

## Open decisions for the user
- DONE (approved 2026-12-05): `RoleMenus.apply` now refuses unsafe roles on Discord clicks (10 checks in test_rolemenu_apply.py; not tested on real Discord).
- DONE (2026-12-05): the proposed test-wording diff was applied; the six old suites now pass fully (see HANDOFF.md).
- Live Discord checklist: step-by-step version written in `LIVE_CHECKLIST.md` (items 1-18, 2026-12-05); it has NEVER been run on real Discord.

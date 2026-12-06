# ROADMAP AUDIT — Features 4, 5, 6 (2026-12-05)

**Status: PROPOSAL ONLY. Nothing here is approved or built.** No code was changed for this audit. The user decides whether anything starts.

Method: I read the schema (all tables), the cog and util file lists, the sidebar (`NAV` in `app.js`), the welcome cog, the task loops, the automod table, and the permission system. I did NOT read every file in depth (not inspected in detail: `cogs/verification.py` captcha flow, the contents of the dashboard "Welcome & goodbye" page, `utils/memberintel.py`). Anything I list as "missing" should be re-confirmed by a quick grep at the start of that stage.

Project size today: `web/modapi.py` 1969 lines, `web/server.py` 1199, dashboard JS about 4,900 lines, 22 test suites plus 22 UI suites.

---

## What already exists that these features must reuse

| Area | Existing building blocks |
|---|---|
| Joining members | `cogs/welcome.py` (welcome/goodbye text + image, DM, `autorole` as ONE role in `guild_config`), `cogs/verification.py` (button + captcha, one verify role per server, `verification_panels`), `newmember_restriction` (temporary restriction after joining), `member_events` + `member_invites` + `invite_codes` (who joined with which invite), `joinimport` (history import) |
| Member views | `mod-members` "Member Intelligence" (search, profile, tabs, filters), `membertrack`, staff notes, cases, `selfservice_prefs`, `member_requests` |
| Roles | `role_menus` / `role_menu_options` + dashboard "Role Panels" (editor, publish), `RoleMenus.apply` (now hardened), `selfservice.role_block_reason` (the ONE safety rule: not @everyone, not managed, not staff/protected, no dangerous perms, below the bot), `mod_perms` role-to-tier map (Permissions page), `member_requests` (role requests with a staff queue), `activity_events` (role add/remove with actor) |
| Automation | `automod_rules` (per-rule enabled/threshold/action/exemptions), `escalation_rules` (points to actions), `temp_actions` + `tasks_cog` loops (expire every 45 s, timeouts 60 s, tickets 15 min, backup daily), scheduled announcements (`announcements` + scheduler), `warnexpiry`, `lockdown` |
| Cross-cutting | `mod_perms` capabilities (tier per capability, some admin-locked), `mod_audit` / `modauditlog` (every dashboard write is audited), `activity_events` feed, the premium dark UI and the Playwright smoke-test pattern with a mocked stateful API |

Conventions every stage keeps: additive schema (`CREATE TABLE IF NOT EXISTS`), backend permission checks and validation, audited writes, string ids in JSON, no new dependencies, real SQLite + fake Discord tests, mocked-API UI tests at 1440/768/390, ZIP + handoff after each stage.

Heads-up: `cogs/welcome.py` uses Windows (CRLF) line endings. Edit it with care so a patch does not rewrite every line.

---

## Feature 4 — Member Management & Onboarding

**Already covered (do not rebuild):** welcome/goodbye messages, one autorole, captcha verification, member search/profile, invite tracking, join-history import, new-member restriction.

**Gaps (candidate scope):**
1. **Onboarding flow config in the dashboard.** Today welcome, autorole and verification are mostly Discord slash commands with ONE role each. Proposal: a dashboard page that edits them together: several join roles (each checked by `role_block_reason`), a role given only AFTER verification, a role removed after verification (e.g. "Unverified"), welcome text with preview. Reuses `welcome_config`, `verification_panels`, `guild_config`; needs small additive tables for extra join roles.
2. **Onboarding steps / rules acceptance.** A member-facing checklist (read rules, accept, pick interest roles from a role panel) tracked per member, so staff can see who is stuck. New table `onboarding_progress`. Member page in the Self-Service group.
3. **Member management actions at scale.** Safe bulk tools on Member Intelligence: e.g. list members who never verified for N days, members with no roles, inactive members; export CSV; bulk DM reminder or kick for unverified (preview, confirmation, cap per run, audited, rate-limited). The kick is the dangerous part and needs the strictest design.
4. **Join screening signals** (account age, no avatar, invite source) shown as plain flags, NO automatic score. Mostly read-only data already stored.

**Risks:** bulk kick/DM (abuse, Discord rate limits, irreversible), changing existing verification behaviour (must stay backward compatible), data volume on big servers (paging), privacy of member data (staff capability gating).

**Suggested stages:** 4A onboarding config backend + tests; 4B config UI; 4C member onboarding progress (backend + member UI); 4D member lists and CSV export (read-only first); 4E bulk actions only if you want them, after a separate plan.

## Feature 5 — Role Management Center

**Already covered:** role menus and panels, self-assign safety rule, role requests, role-to-tier mapping, role events in the feed.

**Gaps (candidate scope):**
1. **Role overview page:** every server role with member count, colour, position, permissions summary, flags (managed, staff-mapped, dangerous perms, above the bot, unused, used in panels/requests). Read-only, mostly derived from Discord data plus our tables. Lowest risk, high value.
2. **Hierarchy and risk audit:** list problems (a panel offers a role the bot cannot grant, a role in panels has admin perms, two roles with identical names, empty roles). Reuses `role_block_reason`.
3. **Grant / remove roles to a member from the dashboard** with reason, audit and the same safety rule (staff capability like `roles.assign`, admin-locked for sensitive cases). Possibly bulk with preview and caps.
4. **Temporary roles:** grant a role for N hours/days; expiry handled like `temp_actions` (loop already exists as a pattern). New table `temp_roles`.
5. **Role templates / bundles** (give a set of roles together): optional, later.

**Risks:** granting roles is a privilege-escalation path, so every grant must go through the single safety rule and tier capability; `RoleMenus.apply` and the panel editor must keep using the same rule (one function, not copies); temp role expiry must survive bot restarts (store absolute `expires_at`).

**Suggested stages:** 5A overview + risk audit (backend, read-only) ; 5B overview UI; 5C member role grant/remove (backend + tests); 5D UI; 5E temporary roles (backend, loop, UI).

## Feature 6 — Automation & Workflow Builder

**Already covered (pieces, not a builder):** automod rules, escalation, scheduled announcements, timed expiry loops.

**The real gap:** there is no general "when X happens, do Y" mechanism that staff can configure. This is the riskiest feature: it can spam, loop, or damage a server if designed loosely.

**Proposed shape (deliberately small and safe):**
- **Fixed vocabulary, no scripting.** Triggers: member joined, member verified, role added/removed, a scheduled time, request approved. Conditions: role has/has not, account older than N days, invite code is X. Actions: add/remove role (through `role_block_reason`), post an announcement-style message to a channel, send a DM, create a staff note.
- **Safety:** max rules per server, per-rule rate limit and global cap per minute, a rule can never trigger from its own action (loop guard: actions done by automations are tagged and ignored as triggers), dry-run/preview ("this rule would have fired for X"), audit of every run (`automation_runs`), automatic disable after repeated failures, admin-locked to create.
- **Storage:** `automations` (definition as validated JSON with a version field), `automation_runs`.
- Builds on Features 4 and 5 (the useful actions are role grants and onboarding events), so it should come LAST.

**Risks:** loops, abuse of mentions/DMs, Discord rate limits, validation of stored JSON (never executed as code), restart safety for scheduled triggers, testing realistically (needs the live checklist to pass first).

**Suggested stages:** 6A engine + validation + loop guard + tests (no UI, no live actions: dry-run only); 6B enable real actions one kind at a time; 6C builder UI; 6D run history page.

---

## Recommended order and why

1. **Finish the live checklist first** (`LIVE_CHECKLIST.md`). All new features sit on role, audit and event code that has never run on real Discord.
2. **Feature 5** first: smallest, mostly read-only at the start, reuses code that already exists and is tested.
3. **Feature 4** second: bigger UI and one risky part (bulk actions) that can be postponed.
4. **Feature 6** last: depends on 4 and 5, highest risk.

Rough size (my estimate, not a promise): Feature 5 about 5 stages, Feature 4 about 4-5, Feature 6 about 4. Each stage ends with tests, a full ZIP and a stop for your approval, as before.

## Questions for the user (needed before any stage starts)

1. Which feature first? (recommendation: 5)
2. Feature 4: do you want bulk member actions (kick/DM unverified), or read-only lists and CSV only?
3. Feature 5: should dashboard role grants be allowed for Moderators, or Senior and above only? Should temporary roles be included?
4. Feature 6: is a small fixed set of triggers/actions enough, or do you have specific automations in mind? (Give me 2-3 real examples and I will check they fit.)
5. Is the live checklist done (or partly), and did anything fail?

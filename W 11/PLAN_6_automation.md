# PLAN: Feature 6, Automation & Workflow Builder. PLAN ONLY, no code written.
Status: waiting for the user's reply `APPROVED` (and answers to the questions at the bottom). Nothing in this plan is built.
Basis: `ROADMAP_AUDIT_4_5_6.md` (Feature 6 section) re-checked against the current source.

## What already exists (will be reused, not rebuilt)
- Event feed: `utils/membertrack.record_event(db, guild, user, kind, ...)` already receives join, leave, role_add, role_remove, verified. A single hook there (or a thin dispatcher called from the same places) gives us triggers without touching each cog.
- Safe role grants: `utils/selfservice.role_block_reason` (never admin/staff/managed/above-bot roles) and the onboarding code in `utils/onboarding.py`.
- Loops: `cogs/tasks_cog.py` style `tasks.loop` for time-based triggers; temp roles (`utils/temproles`) already show the restart-safe pattern (state in the DB, not memory).
- Audit: `utils/modauditlog` (add an `automation_change` action). Capabilities: `utils/modperms` (new locked admin-only cap `automations.manage`; read cap `automations.view`).
- Existing automod / escalation / scheduled announcements stay as they are. This is a separate, additive layer.

## Design (deliberately small; no scripting, JSON is data, never executed as code)
A rule = `{version, name, enabled, trigger, conditions[], actions[]}`, validated server-side against a fixed vocabulary.
- **Triggers (v1):** member_joined, member_verified, role_added, role_removed. (Time-based "at HH:MM" and "request approved" are NOT in v1; see questions.)
- **Conditions (v1):** has_role / lacks_role, account_older_than_days, joined_within_days, invite_code_is (only if recorded).
- **Actions (v1):** add_role / remove_role (through `role_block_reason`, optional auto-expire via existing temp roles), send_dm (fixed text from the rule, max length, no mentions), post_message (to a channel the bot can send in; no @everyone/@here/role pings), add_staff_note. NO kick/ban/timeout/delete in v1.

## Safety (the real work of this feature)
1. **Loop guard:** every role change / message the automation makes is tagged (in-memory + `automation_runs`); events caused by an automation are ignored as triggers. Chain depth is 1: an automation never fires another automation.
2. **Limits:** max 20 rules per server, max 3 actions per rule, per-rule rate limit (default 30 runs/hour) and per-server cap (default 60 runs/minute); over the limit = run skipped and logged as `rate_limited`.
3. **Auto-disable** after 5 consecutive failures; the dashboard shows why.
4. **Dry-run first:** every new/edited rule is saved DISABLED. Preview = "would have fired for these recent events" using stored events, with zero side effects. Enabling is a separate, confirmed step.
5. **Admin-locked** create/edit/enable (`automations.manage`, in `LOCKED_CAPS`). Moderators can read rules and runs.
6. **Audit:** every change in the Moderator audit log (ids/names, not message text); every run in `automation_runs` (rule, trigger event, target, result, error).
7. Dedupe per (rule, member, event) so a gateway replay cannot run an action twice. Failures never raise into the event handler (bot keeps working).

## Storage (additive, `CREATE TABLE IF NOT EXISTS`)
`automations(id, guild_id, name, enabled, definition_json, version, created_by, created_at, updated_at, consecutive_failures, disabled_reason)` and `automation_runs(id, guild_id, automation_id, user_id, trigger, status, detail, created_at)`; run rows pruned after 30 days.

## Stages (one at a time, each ends with tests + ZIP + STOP)
- **6A** Engine + validation + loop guard + limits + dry-run/preview, tests with fakes. NO real actions, NO UI, NO API. (`tests/test_automation_engine.py`)
- **6B** Real actions enabled one kind at a time: add/remove role first (then DM, post, note), each with its own tests. API routes `/mod/automations*` (list, save, preview, enable, disable, delete, runs), capabilities, audit.
- **6C (DONE 2026-12-06)** Builder UI page (sidebar, Moderation or Automation group): form-based, no free text JSON; shows validation errors, preview results, enable confirmation. Mocked-API UI test at 1440/768/390.
- **6D** Run history page + failure/auto-disable display; full regression; docs; live checklist items; ZIP.

## Risks (honest)
Everything involving real Discord is untested so far; this feature multiplies that risk (role grants on join, DMs closed, Discord rate limits). That is why 6A is dry-run only and why I recommend running `LIVE_CHECKLIST.md` BEFORE 6B. DMs and channel posts are the abuse-prone actions; v1 limits them (fixed text, no pings, caps).

## Tests I would add
6A: validation (every bad input rejected, unknown keys rejected, JSON never evaluated), loop guard, rate limits, dedupe, auto-disable, dry-run has no side effects, unsafe roles refused. 6B: per-action fakes tests + permission 403s. 6C: mocked-API UI. All local only (fakes / mocked API), NOT live Discord.

## Questions for you
1. Give me 2-3 real automations you want (e.g. "when a member verifies, give role X and DM them"). I will check they fit the v1 vocabulary before building.
2. Is the v1 list enough, or do you need time-based triggers ("every Friday 18:00 post ...") or "request approved" as a trigger now?
3. OK to exclude kick/ban/timeout from automations in v1 (recommended)?
4. Start with 6A only (recommended), and should I wait for your live-checklist results before 6B?

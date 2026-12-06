# PLAN: Feature 4, Stage 4E (bulk member actions). PLAN ONLY, no code written.
Status: waiting for the user's reply `APPROVED` (and answers to the 3 questions at the bottom).

## Key finding (from the source)
Bulk execution ALREADY EXISTS. `utils/modexec.py` (Moderation Actions page) runs an action on up to 25 members with a dry-run preview,
per-target verdicts (hierarchy vs actor AND bot, bot permissions, state), `confirm_count` stale-preview guard, bulk needs `actions.high`,
reason rules, DM toggle, cases and audit. So 4E must NOT build a second executor. It only connects the Member lists to it.

## Proposed scope (small, reuses everything)
1. **"Select" mode on Member Intelligence** (UI only): checkboxes on the in-server list rows (the same lists the CSV export allows:
   in_server, recent, new_accounts, no_roles, no_avatar, unverified). "Select all on this page" and a counter. Max 25 selected (same as MAX_TARGETS); a clear message above 25.
2. **"Take action on N selected" button**: opens Moderation Actions (`#/{gid}/mod-actions`) with the ids pre-filled (same idea as 5C-link and the existing
   `#/<guild>/mod-actions/<userid>` link). Preview, confirm, execute, audit all stay in the existing code. No new write endpoint.
3. **Which actions are offered from a selection:** the existing registry as is (kick, role_add, role_remove, quarantine, timeout, warn...).
   Suggested default highlight for the `unverified` list: Kick and "Add a role"; nothing is preselected.
4. **Optional 4E-2 (only if you want it): bulk DM reminder to unverified members.** NEW, because no action DMs without punishing. Needs a new
   `Spec` ("dm_reminder", HIGH, no case, audit only), a text limit, a per-run cap 25, a pause between DMs (Discord rate limits), a count of "DMs closed", and
   admin-only. Higher risk (spam / account flags). I recommend leaving it out unless you ask.

## Not in scope
Selecting more than 25 across pages, "select everyone matching the filter", scheduled/automatic bulk kicks of unverified members (that is Feature 6 territory),
changing verification behaviour, any schema change.

## Safety (all enforced on the backend, as today)
- Permission: `actions.high` for 2+ members (existing). The selection UI is only a convenience; the server re-validates every id in preview AND execute.
- Hierarchy, bot permissions and "member still in server" are re-checked at execute time. Targets that fail are skipped and reported, never forced.
- Stale-preview guard (`confirm_count`) unchanged. Audit rows unchanged (`modauditlog`).

## Tests I would add
- Backend: likely none needed (no backend change). If a helper is added for "ids from a list filter", a small `test_memberbulk.py` (list filter -> ids, cap 25, bots/left excluded, unauthorised 403).
- UI: new `tests/ui_smoke_memberbulk.py` with the MOCKED api at 1440/768/390 (select, cap message, link carries ids, read-only tier sees no checkboxes).
- Regression: ui_smoke_members, ui_smoke_actions, ui_smoke_modnav, ui_smoke_memberexport, test_modexec-related suites. All stay local (fakes / mocked API), NOT live Discord; live steps would go into LIVE_CHECKLIST.md as a new item.

## Files (expected)
MODIFIED: `web/static/mod.js` (members page + prefill on the actions page), `web/static/style.css` (+`.mb-*` at the end), maybe `web/static/app.js` (hash params).
NEW: `tests/ui_smoke_memberbulk.py`. Docs: HANDOFF.md, FEATURE_ROADMAP.md, FEATURE_STATUS.md, CHANGELOG.md, LIVE_CHECKLIST.md. Then a new versioned ZIP.

## Questions for you
1. Is the thin "select -> Moderation Actions" version enough (recommended), or do you also want 4E-2 (bulk DM reminder)?
2. Who may see the checkboxes: everyone with `actions.high` (existing rule, recommended) or admins only?
3. Keep the 25-member cap (recommended) or lower it?

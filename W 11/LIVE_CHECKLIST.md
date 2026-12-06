# ZYN BOT — LIVE DISCORD CHECKLIST (Features 1-6, gap-closing Stages 1-4, RoleMenus.apply hardening)

Everything below has only been tested with fake Discord and mocked APIs. This list is how you prove it on a real server.
Numbers 1-15 match the items in HANDOFF.md. Items 16-18 are new (they cover live checks that had no number).
The older moderation checks (Lockdown, Appeals, Message Manager, ...) are in `MODERATION_V2_DEPLOYMENT.md` section 6; run those too if you have not.

**Rules:** use a TEST server, never your real one. If a step fails, STOP, write the step number and the exact error text in the Result column, and do not continue that section. Then send me the table.

---

## 0. Setup (once, about 15 minutes)

1. Create a new empty Discord server just for testing.
2. Invite the bot with these permissions: Manage Roles, Manage Channels, Send Messages, Embed Links, Read Message History, View Audit Log, Manage Messages, Mention Everyone. Put the bot's role HIGH in the role list (above every role you will test with).
3. Start the bot with the dashboard on (`DASHBOARD_ENABLED=1`, client id/secret, redirect `.../auth/callback`; see README "Web dashboard"). Open the dashboard and sign in.
4. You need these accounts. Your main account is the server owner/admin.

| Account | What it is | Used for |
|---|---|---|
| ADMIN | you (owner/administrator) | most steps |
| SENIOR | alt account with a Discord role mapped to **Senior** (Dashboard > Moderation > Permissions) | announcements limits |
| MOD | alt account with a role mapped to **Moderator** | read-only views |
| READONLY | alt account with a role mapped to the lowest staff tier (**Read-only staff**) | message text hidden |
| MEMBER | plain alt account, no staff role | self-service |

5. Create these roles (all BELOW the bot's role) in the Discord server settings:
   - `Gamer`, `Artist` (no permissions): safe self-assignable roles.
   - `FakeAdmin` with **Administrator** ticked: the unsafe test role.
   - `Pingable` with "Allow anyone to @mention this role" ticked.
6. Create text channels `#news`, `#updates`, `#events`, `#locked`. In `#locked` deny the bot **Send Messages** (channel permissions > bot's role > Send Messages = red X).
7. Optional but useful: a way to read the database, e.g. `sqlite3 data/bot.db` (the bot's file is `data/bot.db`).

---

## A. Announcements (items 1-9)

Where: dashboard > sidebar group **Announcements** > Announcements.

| # | Do this | Expected | Result |
|---|---|---|---|
| 1 | As SENIOR: New announcement, title + text + colour + an image link, channel `#news`, **Send now**, confirm. | One embed appears in `#news`. Colour, title, text and image match the preview. Status becomes **Sent**. | |
| 2 | As SENIOR: new announcement, mention role `Pingable`, send to `#news`. Have MEMBER watch notifications. | Only members of `Pingable` get the ping. Nobody else does. | |
| 3 | As ADMIN: new announcement, tick the @everyone option, send. Then open the same screen as SENIOR. | As ADMIN: @everyone pings. As SENIOR: the @everyone option is NOT offered. | |
| 4 | Schedule an announcement 2 minutes ahead (use your local time shown in the page). | It posts within ~30 s of the scheduled time. Status **Sent**. | |
| 5 | Schedule one 5 minutes ahead. Stop the bot. Wait until it is more than 1 hour past the time. Start the bot. | Status **Failed**, nothing was posted to Discord. | |
| 6 | New announcement: open the channel picker. Try `#locked` (bot cannot send). | `#locked` is disabled in the picker. If you force the request (e.g. an old tab) the server refuses with an error. | |
| 7 | Open a scheduled announcement: **Unschedule**. Open a sent one: **Delete**. | Unschedule returns it to draft. Delete removes it from the list; the already-posted message STAYS in Discord (expected). | |
| 8 | Sign in as MOD, then as MEMBER. | MOD sees the announcement list read-only (no New/Send). MEMBER has no Announcements link at all. | |
| 9 | As ADMIN: Moderation > Moderator Logs (audit). | `announcement_change` rows for the steps above exist and contain ids/titles, NOT the full announcement text. | |

## B. Multi-channel announcements (items 10-12)

| # | Do this | Expected | Result |
|---|---|---|---|
| 10 | New announcement: main channel `#news`, open "Also post in other channels", tick `#updates` and `#events`. **Send now**. | The confirm dialog says 3 channels. One embed in EACH channel. Per-channel status all **Sent**. Status Sent. | |
| 11 | New announcement to `#news`, `#updates`, `#events`. **Schedule** 2 min ahead. Then deny the bot Send Messages in `#events`. Wait for the time. | `#news` and `#updates` post. The announcement shows **Failed** with text like "Posted in 2 of 3 channels". Now give the bot Send back in `#events` and press **Send now**/retry: ONLY `#events` gets a post (no duplicates in the other two). | |
| 12 | If you have an old single-channel announcement (made before Stage 3; otherwise insert none and mark N/A): open it, send it. | It opens, shows its single channel, sends normally. | |

## C. Activity Feed (items 13-14 and 18)

Where: sidebar group **Activity** > Server Feed.

| # | Do this | Expected | Result |
|---|---|---|---|
| 18 | As ADMIN open Server Feed with **Live** on. Create and rename a channel, create and rename a role, create an invite, make an alt join and leave. As MEMBER check the sidebar. | Each event appears as a row within ~5 s. MEMBER has no Server Feed link. | |
| 13 | As ADMIN: Moderation > Message Manager: switch the message log **ON** (confirm). As MEMBER send "first version", edit it to "second version", send another message and delete it. As ADMIN (has `messages.view`) open Server Feed, filter Messages. As READONLY open the same page. | ADMIN sees the edit row with "First version" + "Latest version" and the delete row with "Deleted text". READONLY sees the rows but NO text, with a note that text is only shown to staff who can search recorded messages. Note: a deletion of an uncached message may not appear at all (known limit). | |
| 14 | Make sure the bot has **View Audit Log**. As ADMIN create/rename a channel, create/rename a role, change MEMBER's nickname and add/remove a role from MEMBER by hand. Open Server Feed. Then remove View Audit Log from the bot and repeat once. | With the permission: each row shows "by <your name>" within ~5 s. Without it: rows still appear with "who: unknown" and nothing breaks. | |

## D. Role panels and role menus (items 15-16)

Where: sidebar group **Self-Service** > Role Panels (ADMIN only).

| # | Do this | Expected | Result |
|---|---|---|---|
| 16 | Role Panels > New: title, add roles `Gamer` and `Artist` (try adding `FakeAdmin`: it must be disabled with a reason). Pick channel `#news`, **Save and publish**, confirm. In Discord, as MEMBER pick `Gamer`, then `Artist`, then clear the selection. | The panel posts as a select menu. Picking adds the role, clearing removes only panel roles. Edit the panel title and publish again: the NEW message posts first, the old one is deleted. **Unpublish** removes the message. | |
| 15 | In Discord, as ADMIN: `/rolemenu crear` then `/rolemenu opcion` adding `FakeAdmin` AND `Gamer` to it (the slash command only checks the bot-hierarchy, so it accepts it), `/rolemenu publicar` in `#news`. As MEMBER choose both options. Then give MEMBER the role `FakeAdmin` by hand and choose NOTHING in the menu. | MEMBER gets `Gamer` only. The reply lists `FakeAdmin` as not available ("No disponibles ..."). `FakeAdmin` is NOT granted. In the second part MEMBER keeps `FakeAdmin` (the menu never removes unsafe roles), while a panel role they had is removed. | |

## E. Self-service for members (item 17)

Sign in to the dashboard as MEMBER (plain account).

| # | Do this | Expected | Result |
|---|---|---|---|
| 17a | Open the dashboard. | Only the 6 Self-Service pages exist: My Profile, Getting Started, My Roles, My Requests, My Record, Preferences. No admin/staff pages, any other URL hash redirects to My Profile. | |
| 17b | My Roles: add `Gamer`, remove it again. `FakeAdmin` must not be listed. | Role is really added/removed in Discord. | |
| 17c | My Requests: send a request. As MOD open Self-Service > Request Queue and answer it. | MEMBER sees the new status. The answer is audited (`request_handle` in Moderator Logs). | |
| 17d | My Record, Preferences. | Shows only MEMBER's own data. Saving a preference sticks after reload. | |

---

### Item 19: Roles page (Feature 5, 5A + 5B)
Setup: a panel containing a role with Administrator, an autorole set to a role with Administrator, a panel option whose role was deleted.

| Check | Result |
|---|---|
| As MOD open Roles: the Risks list shows all three problems | |
| Role member counts match Discord (Members intent on) | |
| Role colours and order match Discord | |
| As staff without `roles.view`: page says No access | |
| Roles > Members for a role: the list matches who holds it in Discord | |
| Search by name / ID and Next/Previous paging work on a role with more than 50 members | |
| With the Members intent off (or a big server): the "incomplete" note appears | |

## 20. Onboarding, progress and member export (Feature 4, stages 4A, 4B, 4C, 4D-b)

| Step | Result |
|---|---|
| As ADMIN `PUT /api/guilds/{gid}/mod/onboarding` with two join roles, one `verified_add` role and "Unverified" as `verified_remove` (ids as strings): 200 and the new lists | |
| A staff role or a role above the bot in any list: 400 with a readable message, nothing saved | |
| As Moderator: GET works, PUT answers 403 | |
| New test account joins: first join role (autorole) AND the second join role appear | |
| Test account clicks Verify: verification role + after-verification role appear, "Unverified" disappears | |
| Bot role moved BELOW one of the join roles: join still completes, the other roles are still given (the failing one is skipped) | |
| Audit log shows one `onboarding_change` entry per real change (none when saving identical lists) | |
| (4B) As ADMIN open Onboarding: lists match Discord, unsafe roles are greyed out with a reason, Save works, the next join / verify uses the new lists | |
| (4B) As MODERATOR open Onboarding: lists shown, no controls | |
| (4C) As a PLAIN MEMBER open Getting Started (with and without the verification role): steps match your real roles; after verifying, Check again shows Done | |
| (4C) As MODERATOR open Onboarding: the "Members still onboarding" card lists unverified members; counts match Discord | |
| (4D-b) As ADMIN open Members, choose "Not verified", Download CSV: rows match the screen, a name starting with `=` shows with a leading `'`; as MODERATOR no button; audit log shows "Member list export" | |

## 21. Bulk selection (Feature 4, stage 4E)

| Step | Result |
|---|---|
| As SENIOR or ADMIN (has `actions.high`) open Member Intelligence: "Select members" exists; as a staff tier without `actions.high` it does not | |
| Select members: bots and people who left have no checkbox; a 26th tick is refused with a message | |
| "Take action on N selected" opens Moderation Actions with exactly those members; nothing happens until Preview + confirm | |
| Choose Add a role (or Kick) for 2 test members incl. one ABOVE the bot's role: preview shows the higher one as skipped; execute only changes the others; audit log has the entries | |

## 22. Automations (Feature 6, stage 6B: API; the dashboard page is item 23)

Use the browser console on the dashboard (same session) or any HTTP client with your admin cookie; ids as strings. Base: `/api/guilds/{gid}/mod/automations`. Use a TEST server.

| Step | Result |
|---|---|
| As MOD: GET the list: 200 and an empty list; POST a rule: 403 | |
| As ADMIN POST `{"name":"Welcome","trigger":{"type":"member_joined"},"actions":[{"type":"add_role","role_id":"<Gamer id>"}]}`: 201, `enabled:false`; the audit log has `automation_change` | |
| POST the same with `FakeAdmin`: 400 "can't be used"; with a channel `#locked`: 400 "can't send" | |
| POST `/preview` with the rule: lists recent joins, nothing happens in Discord | |
| POST `/{id}/enable`, then let an alt join: the alt gets `Gamer`; GET `/runs?rule={id}` shows an `ok` row; a second join of the same alt after leaving gives a NEW run, not a duplicate | |
| Rule 2: trigger `role_added` with role `Gamer`, action add `Artist`. Let an alt join (rule 1 gives Gamer): the alt must NOT get `Artist` (no chain); then give `Gamer` by hand to another alt: that alt gets `Artist` | |
| Rule with `send_dm` (alt with DMs open gets it with the "Automatic message" footer, no pings) and with DMs closed (run `ok`, note says DMs closed, rule stays on) | |
| Rule with `post_message` to `#news`: text posts, no pings even if it mentions nothing special; deny the bot Send in `#news`: run `failed`, after 5 failures the rule turns itself off with a reason | |
| PUT an edit: the rule is OFF again; disable / delete work; the audit log shows each change WITHOUT any message text | |

## 23. Automations page (Feature 6, stage 6C)

Dashboard > sidebar group **Automation** > Automations. TEST server only; a rule you turn on here really runs.

| Step | Result |
|---|---|
| As ADMIN open the page: rules created in item 22 are listed with a plain sentence that names the real roles / channels, and the right On/Off pill | |
| New automation: trigger "joins", action "Give a role" `Gamer`. The role list greys out `FakeAdmin` and staff roles with a reason; **Preview** says how many recent joins it would have matched and "Nothing was sent". Save: toast says it is off, the rule shows **Off** | |
| Action "Post a message": `#locked` (bot can't send) is disabled in the channel list. Mentions in the text (`@everyone`, `<@123>`) are refused with a readable message on Save | |
| **Turn on…** shows a dialog describing what will happen; Cancel changes nothing; Confirm: pill turns **On**; an alt joins and gets `Gamer` | |
| Edit the rule and save: it is **Off** again with "Edited: enable it again…"; Turn off / Delete work (Delete asks first); Moderator Logs has `automation_change` rows with no message text | |
| Break a rule on purpose (delete its role in Discord), then press Turn on…: a readable error at the top, the rule stays Off | |
| As MODERATOR: rules and Preview work, no New / Edit / Turn on / Delete, a note says only administrators can change them. As MEMBER the page doesn't exist | |
| On a phone-sized window the form is usable (no sideways scrolling) | |

## 24. Automation run history (Feature 6, stage 6D)

Dashboard > sidebar group **Automation** > Run History. Run after item 22/23 so there are runs to see.

| Step | Result |
|---|---|
| As MODERATOR open Run History: the 24 h counts match the runs you caused (join, role); each row names the rule, the member and the result | |
| Make a rule fail on purpose (deny the bot Send in `#news` for a post rule, trigger it): a **Failed** row with a readable detail; the rule appears under "Needs attention" with "N failed runs in a row" | |
| After 5 failures the rule is Off and "Needs attention" shows the auto-off reason | |
| Filters: pick one automation, then Result = Failed: only matching rows, page resets to 1; Previous/Next work with more than 25 runs | |
| A member who left shows as "Member <id>" (no crash). Details never contain message text | |
| As MEMBER the page doesn't exist; as a staff tier without `automations.view` it says No access | |
| On a phone-sized window the table is readable (no sideways scrolling) | |

## Finishing

1. Fill in the Result column (OK / FAIL + error text) and send me the tables.
2. For any FAIL: do NOT rerun the whole list. I will fix that item and give you a one-step retest.
3. Clean up: delete the test server when done.

Tip: if you only have time for three items, do **15, 10/11 and 14**: they cover the riskiest new code (role safety, partial delivery, audit-log actors).

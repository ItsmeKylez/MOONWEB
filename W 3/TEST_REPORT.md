# TEST REPORT — Moderation Audit Logs & Quick Actions

**Environment:** sandbox without network, without discord.py/aiosqlite/aiohttp. Real project code runs against
stubs (`tests/stubs.py`: sqlite3-backed aiosqlite shim, fake aiohttp responses) and **faked Discord objects**
(guild, members, audit-log entries). **Nothing here was tested against live Discord.**

## Results
| Check | Result |
|---|---|
| `python -m compileall` (all files) | pass |
| `tests/test_modaudit.py` (new) | 190 / 190 |
| Earlier suites: appeals 33, casemgmt 57, escalation 40, eventtrack 34 (was 12 events → 11), evidence 33, logrouting 42, modreports 38, warnexpiry 36 | all pass |
| `tests/ui_smoke_cases.py` (headless Chromium, mocked API, 1440 px and 390 px) | 46 / 46, no JS errors, no horizontal overflow |
| `node --check web/static/app.js` | pass |

## Scenario matrix (what was proven, and how)
| # | Scenario | Proven by | Moderator attributed correctly? |
|---|---|---|---|
| 1 | Admin kicks | fake audit entry → case with mod/reason/server/number; replay → duplicate; Zyn `/kick` → no 2nd case | yes (fake) |
| 2 | Admin bans (native, other bot, Zyn) | same; softban makes no extra cases | yes (fake) |
| 3 | Timeout applied (duration, expiry); nickname-change entry not mistaken for it | yes (fake) |
| 4 | Timeout removed by mod; expired naturally → no actor; sweep idempotent | yes (fake) |
| 5 | Force-disconnect | `member_disconnect` entry → case with channel/reason; same entry not reused; bulk `count` honoured | yes (fake) |
| 6 | Voluntary voice leave | no entry → ordinary leave, actor Unknown | n/a |
| 7 | Connection lost | only old entry → ordinary leave | n/a |
| 8 | Moved between channels | self move; mod move (matching destination); disconnect entry never turns a move into a disconnect | yes (fake) |
| 9 | Dashboard unban | real service: Discord unban called, case `unban` by dashboard user (not bot), ban marked reverted, `web_actions` row | yes |
| 10 | Dashboard remove timeout | same | yes |
| 11 | Unauthorized user | non-admin / stranger denied (403), middleware 404, logged; CSRF header required; other server's case unreachable | n/a |
| 12 | View Audit Log missing | everything recorded/reported as Unknown / unverified; no API reads | n/a |
| 13 | No reason | stored as "Sin motivo indicado" | n/a |
| 14 | Already unbanned / untimed-out | `not_active` (409), history healed, no 2nd case; double click → one `busy` | n/a |
| 15 | Existing commands / dashboard | all earlier suites pass; `/unban` and `/untimeout` rewired to shared service (static check) | n/a |

Also tested: migration of an old database (statuses backfilled, idempotent), unique audit-entry index, LIKE-wildcard and
SQL-injection-safe search, filters/pagination/server isolation, role hierarchy (self/owner/actor/bot), Forbidden/HTTP errors.

## NOT tested (needs a live bot) — manual checklist
1. Kick, ban, timeout, untimeout with Discord's native UI → check log embed moderator/reason and Cases page.
2. Disconnect someone from voice as an admin; leave voluntarily; get moved → only the first produces a case.
3. Remove View Audit Log from the bot role → embeds say Unknown / unverified.
4. Dashboard: Unban and Remove timeout on a real ban/timeout; confirm Discord audit log shows "Panel web: <you> (<id>)".
5. Slash commands `/ban /unban /kick /timeout /untimeout` still work and create exactly one case each.
6. Real gateway/audit-log timing (1.5–3.5 s delay), real `AuditLogEntry` shapes, command sync, Railway deploy with `data/` volume.
7. OAuth login flow in the browser.

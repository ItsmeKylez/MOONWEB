# FEATURE STATUS

## 6-module roadmap
| # | Module | Status |
|---|---|---|
| 1 | Self-Service Panel | Done, tested with fakes + mocked-API browser tests, NOT live |
| 2 | Server Activity Feed | Done, same |
| 3 | Announcement Manager | Done, same. Live Discord checklist in HANDOFF.md |
| 1b | Self-Service panel editor (gap closing) | Stage 1 backend + Stage 2 UI done, tested with fakes / mocked API, NOT live |
| 4 | Member Management & Onboarding | PARTIAL: 4D-a (list filters) + 4A (onboarding roles backend) + 4B (Onboarding page) + 4C (onboarding progress) + 4D-b (CSV export) + 4E (select members -> Moderation Actions); bulk DM reminder not built |
| 5 | Role Management Center | 5A backend, 5B Roles page and 5C-lite (read-only Members with this role) done, tested with fakes / mocked API, NOT live. Grant/remove already exists in Moderation Actions. 5C-link and 5E (temporary roles) NOT chosen yet |
| 6 | Automation & Workflow Builder | PARTIAL: 6A engine + 6B real actions/API/hook + 6C builder page + 6D run history page done locally (fakes / mocked API, not live-tested). Feature 6 complete as planned |

## Moderation Audit Logs & Quick Actions — IMPLEMENTED, tested with fakes, NOT tested on live Discord

| Requirement | Status | Notes |
|---|---|---|
| 1. Kick logging (audit log, not every leave) | Implemented | `modaudit.handle_kick` |
| 2. Ban / unban logging, native + commands + other bots, no duplicates | Implemented | permanent vs temp known for Zyn bans; native bans = permanent |
| 3. Timeout applied / removed / expired | Implemented | expiry via 60 s sweep, no moderator blamed |
| 4. Forced voice disconnect (`member_disconnect`) vs leave / move / unknown | Implemented | correlation by time + `extra.count`; see limits |
| 5. Cases page: fields, filters, search, pagination, status | Implemented | existing Cases page extended |
| 6. Unban / Remove timeout buttons | Implemented | only while active; no Unkick; Reinvite not offered (no invite feature exists) |
| 7. Security | Implemented | see CHANGELOG |
| 8. Shared logic, safe migration, Railway | Implemented | additive migration; same SQLite file |
| 9. Testing | Partial | fakes + headless UI only; live Discord checklist in TEST_REPORT.md |
| 10. UI consistent, responsive | Implemented | checked at 1440 and 390 px |

### Known limits
- Voice disconnect attribution is time/count based: Discord's `member_disconnect` entry does not name the victim. Two
  different people disconnected in the same moment by different moderators may in rare cases be cross-attributed.
- Each voice exit costs up to 2 audit-log reads (~3.5 s delay before logging); native bans are logged as permanent (Discord does not expose temp bans).
- Without View Audit Log everything is shown as Unknown / unverified (stated explicitly in the embeds).
- Dashboard access = existing rule (Discord administrators, owner, configured admin role); there is no separate "moderator" tier.
- Appeals (`utils/appeals.py`) still unban through their own code; statuses update because they use `create_case`.
- The dashboard cannot yet create bans/timeouts (only lift them).

### Next (needs explicit approval): Stage 4B — Feature 03, logging filters by role and channel.

## Zyn Music (multi-bot pool)
| Stage | Status |
|---|---|
| 1 Pool core: registry, encrypted tokens, per-server settings, history, capacity | Implemented, tested with fakes (75/75) |
| 2 Assignment + playback: manager, queues, isolation, commands | Manager tested with fakes (63/63); Discord/Lavalink layer written, NOT run live |
| 3 Idle modes A-D, autoplay, 24/7 restore | Implemented, tested with fakes (45/45); autoplay search + alone detection not run live |
| 4 Dashboard: Music settings + Music bots pages | Implemented, handlers tested with fakes (55/55) + real-browser UI test (27/27) |
| 5 WebSocket live monitor (pool + per-server scopes) | Implemented; hub/endpoint tested with fakes (34/34), UI live behaviour in real Chromium with a fake socket (41/41); real aiohttp WS not run |
| 6 Capacity enforcement, audio-node + host health, graceful degradation, final report | Implemented, tested with fakes (47/47); real Lavalink/host readings NOT run - see MUSIC_TEST_REPORT.md |

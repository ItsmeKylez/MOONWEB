# Zyn Music — final test report (Stages 1-6)

Rule from the spec: a feature is "complete" only if implemented AND tested. "Tested" below means automated tests against
**fakes** (fake audio backend, fake Discord/aiohttp objects, real SQLite, real Chromium for the browser side). Nothing was run
against live Discord, a live Lavalink server, real aiohttp, or a real Railway host (none are available in the build environment).

## Spec section 7 checklist

| Spec item | Status | Where |
|---|---|---|
| Adding / removing music bot identities | Tested (fakes) | `test_musicpool.py`, `test_musicdash.py`, `ui_smoke_music.py` |
| Dynamic bot assignment | Tested (fakes) | `test_musicmanager.py` (preferred, least-recently-used, manual, errors, races) |
| Multiple simultaneous sessions | Tested (fakes) | `test_musicmanager.py` (2 servers, 2 channels, 7 concurrent requests / 4 bots) |
| Independent queues | Tested | `test_musicmanager.py`, `test_musicqueue` section |
| Independent per-server idle settings | Tested | `test_musicpool.py`, `test_musicidle.py`, `test_musicdash.py` |
| Always Connected (A) | Tested (fakes) | `test_musicidle.py` |
| Autoplay (B) | Tested with a fake recommender; real search NOT run | `test_musicidle.py`, `MusicRunner.recommend` untested |
| Idle timeout (C) | Tested (shortened timers) | `test_musicidle.py` |
| Automatic (D) incl. "alone in channel" | Logic tested; real voice-state detection NOT run | `test_musicidle.py` |
| Bot disconnection and reconnection | Session/24-7 logic tested; real gateway reconnect NOT run | `test_musicmanager.py`, `test_musicidle.py` |
| Web dashboard synchronization | Hub + endpoint tested with fakes; browser behaviour tested with a fake socket; real aiohttp WS NOT run | `test_musichub.py`, `ui_smoke_music.py` |
| Resource exhaustion handling | Tested (fakes) | `test_musichealth.py` (session cap, host memory gate, node down, bot cap) |
| Credential security | Tested | encryption, masking, no token in API / hub / DOM, owner-only pool, Origin check |

Counts at delivery: pool 75, manager 63, idle 45, dashboard API 55, hub 34, health 47 (319 Python checks) + 43 browser checks;
all earlier Zyn Bot suites unchanged and passing.

## NOT tested (needs your real environment)
1. Real Discord: logging in the music bots, joining voice, permissions, reconnects, `voice_states` listener counts.
2. Real Lavalink v4 + `wavelink` 3.x: the per-bot Node / `Player(..., nodes=[node])` usage is from documentation. Verify first.
3. Playback sources: YouTube support in Lavalink depends on its YouTube plugin and may break or need configuration; not verified.
4. Autoplay quality (YouTube mix / search fallback).
5. Real aiohttp server: WebSocket handshake, proxy upgrade headers, OAuth session cookie flow.
6. Real host numbers: container memory (cgroup) readings and thresholds on Railway; load behaviour with many simultaneous sessions.
7. Long-running soak / load tests.

## Known limits and design decisions
- One active session per music bot at a time (DB unique index), even though Discord allows one voice connection per guild per bot account.
  Relaxing it to one session per (bot, guild) is a small change if you want each bot to serve several servers at once.
- "Disconnected" in the spec = status offline / error on the dashboard; "occupied" = has an active session; "available" = online, enabled, free.
- Music permissions = DJ role per server (admins always allowed); no per-command permission matrix.
- Capacity: `MUSIC_MAX_ACTIVE_BOTS` limits running bots AND concurrent sessions; extra enabled bots wait offline and are started when a slot frees.
  The configured pool size itself has no limit. Nothing promises unlimited playback.
- Horizontal scaling: the audio side scales (`LAVALINK_NODES`, bots spread over the least-loaded node, unhealthy nodes skipped). The bot process itself
  is a single instance on SQLite; running several bot instances against one database is not supported.
- Host monitoring is stdlib only (process / container memory, load average); no per-bot CPU or per-session cost accounting.
- Sessions do not survive a restart (24/7 servers rejoin their saved channel automatically; others start fresh).

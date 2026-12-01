"""Zyn Music - Stage 6: resource + audio-node health monitoring and the gate that protects the host.

Nothing here promises unlimited playback: when the audio server is down or the host is nearly out of memory, NEW sessions
are refused with a clear message instead of being half-started. Pure stdlib (no psutil); every probe degrades to "unknown".
"""
from __future__ import annotations

import asyncio
import logging
import os
import time

log = logging.getLogger("bot.music")

MEM_WARN_PCT = float(os.getenv("MUSIC_MEM_WARN_PCT") or 85)
MEM_CRIT_PCT = float(os.getenv("MUSIC_MEM_CRITICAL_PCT") or 95)
DOWN_AFTER_FAILURES = 3


# -- host resources ------------------------------------------------------------
def parse_cgroup(limit_text: str | None, current_text: str | None) -> tuple[float | None, float | None]:
    """cgroup v2 memory.max / memory.current -> (limit_mb, used_mb); 'max' or garbage -> None."""
    def mb(t):
        try:
            return int(str(t).strip()) / 1048576
        except (TypeError, ValueError):
            return None
    return mb(limit_text), mb(current_text)


def level_for(pct: float | None, warn: float = MEM_WARN_PCT, crit: float = MEM_CRIT_PCT) -> str:
    if pct is None:
        return "ok"
    return "critical" if pct >= crit else "warning" if pct >= warn else "ok"


def _read(path: str) -> str | None:
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def sample_resources() -> dict:
    """Process memory (RSS) vs the container limit, plus load average. Any value may be None."""
    rss = None
    status = _read("/proc/self/status") or ""
    for line in status.splitlines():
        if line.startswith("VmRSS:"):
            try:
                rss = int(line.split()[1]) / 1024
            except (IndexError, ValueError):
                pass
    limit, used = parse_cgroup(_read("/sys/fs/cgroup/memory.max"), _read("/sys/fs/cgroup/memory.current"))
    mem_used = used if used is not None else rss
    pct = round(mem_used / limit * 100, 1) if (limit and mem_used is not None) else None
    try:
        load1 = os.getloadavg()[0]
    except (OSError, AttributeError):
        load1 = None
    cpus = os.cpu_count() or 1
    return {"process_mb": round(rss, 1) if rss is not None else None, "mem_used_mb": round(mem_used, 1) if mem_used is not None else None,
            "mem_limit_mb": round(limit, 1) if limit else None, "mem_pct": pct,
            "load1": round(load1, 2) if load1 is not None else None, "cpus": cpus,
            "load_pct": round(load1 / cpus * 100) if load1 is not None else None}


# -- monitor --------------------------------------------------------------------
class HealthMonitor:
    def __init__(self, pool, manager, interval: float = 30.0, sampler=sample_resources):
        self.pool, self.manager, self.interval, self.sampler = pool, manager, interval, sampler
        self.state = "unknown"            # unknown | healthy | degraded | down
        self.level = "ok"                 # ok | warning | critical (memory)
        self.nodes: list[dict] = []
        self.resources: dict = {}
        self.fails = 0
        self.checked_at = 0
        self._task: asyncio.Task | None = None
        manager.gate = self.gate

    # -- gate used by MusicManager before it claims a bot ---------------------
    def gate(self) -> str | None:
        if self.state == "down":
            return "The audio server is unavailable right now. Try again in a few minutes."
        if self.level == "critical":
            return "The host is almost out of memory, so new music sessions are paused until it recovers."
        return None

    def snapshot(self) -> dict:
        return {"state": self.state, "level": self.level, "nodes": self.nodes, "resources": self.resources,
                "checked_at": self.checked_at, "mem_warn_pct": MEM_WARN_PCT, "mem_crit_pct": MEM_CRIT_PCT}

    # -- one probe round ---------------------------------------------------------
    async def check_once(self) -> dict:
        old_state, old_level = self.state, self.level
        try:
            self.resources = self.sampler() or {}
        except Exception:
            self.resources = {}
        self.level = level_for(self.resources.get("mem_pct"))
        try:
            nodes = await self.manager.backend.node_health()
        except Exception as exc:
            nodes = [{"name": "audio server", "ok": False, "error": f"{type(exc).__name__}"}]
        if nodes is None:                                   # backend cannot report health
            self.nodes, self.state, self.fails = [], "unknown", 0
        else:
            self.nodes = nodes
            ok = [n for n in nodes if n.get("ok")]
            if nodes and len(ok) == len(nodes):
                self.state, self.fails = "healthy", 0
            elif ok:
                self.state, self.fails = "degraded", 0
            else:
                self.fails += 1
                self.state = "down" if self.fails >= DOWN_AFTER_FAILURES else "degraded"
        self.checked_at = int(time.time())
        if self.state == "down" and old_state != "down":
            log.error("Music audio server is down: releasing all music sessions")
            await self.manager.end_all("audio server unavailable")
        if old_state == "down" and self.state != "down":
            log.info("Music audio server is back")
            self.manager._spawn(self.manager.restore_247())
        if (old_state, old_level) != (self.state, self.level):
            self.pool._emit("health_changed", {"state": self.state, "level": self.level})
        if self.level != "ok" and old_level == "ok":
            log.warning("Host memory %s: %s%%", self.level, self.resources.get("mem_pct"))
        return self.snapshot()

    async def _loop(self) -> None:
        while True:
            try:
                await self.check_once()
            except Exception:
                log.exception("music health check failed")
            await asyncio.sleep(self.interval)

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.get_running_loop().create_task(self._loop())

    def stop(self) -> None:
        if self._task:
            self._task.cancel()
            self._task = None

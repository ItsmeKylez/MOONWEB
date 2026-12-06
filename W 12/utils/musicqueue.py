"""Zyn Music - Stage 2: per-session queue (pure Python, no Discord, no I/O)."""
from __future__ import annotations

import random
from dataclasses import dataclass, field

MAX_QUEUE = 500
LOOP_MODES = ("off", "track", "queue")


@dataclass
class Track:
    title: str
    uri: str = ""
    length_ms: int = 0
    requester_id: int = 0
    encoded: object = None     # backend-specific payload (the Lavalink Playable)
    author: str = ""

    def public(self) -> dict:
        return {"title": self.title, "uri": self.uri, "length_ms": self.length_ms,
                "author": self.author, "requester_id": str(self.requester_id)}


@dataclass
class MusicQueue:
    """One queue belongs to exactly one session; nothing here is shared."""
    max_size: int = MAX_QUEUE
    current: Track | None = None
    loop: str = "off"
    _items: list[Track] = field(default_factory=list)

    def __len__(self) -> int:
        return len(self._items)

    def add(self, tracks: list[Track]) -> tuple[int, int]:
        """Append as many tracks as fit. Returns (added, dropped)."""
        room = max(0, self.max_size - len(self._items))
        take = tracks[:room]
        self._items.extend(take)
        return len(take), len(tracks) - len(take)

    def next(self) -> Track | None:
        """Advance: honours loop mode, sets and returns the new current track (None = nothing left)."""
        if self.loop == "track" and self.current is not None:
            return self.current
        if self.loop == "queue" and self.current is not None:
            self._items.append(self.current)
        self.current = self._items.pop(0) if self._items else None
        return self.current

    def remove(self, position: int) -> Track | None:
        """1-based position in the upcoming list."""
        if 1 <= position <= len(self._items):
            return self._items.pop(position - 1)
        return None

    def move(self, src: int, dst: int) -> bool:
        n = len(self._items)
        if not (1 <= src <= n and 1 <= dst <= n):
            return False
        self._items.insert(dst - 1, self._items.pop(src - 1))
        return True

    def shuffle(self) -> None:
        random.shuffle(self._items)

    def clear(self) -> int:
        n = len(self._items)
        self._items.clear()
        return n

    def set_loop(self, mode: str) -> bool:
        if mode not in LOOP_MODES:
            return False
        self.loop = mode
        return True

    def snapshot(self, limit: int = 25) -> dict:
        return {"current": self.current.public() if self.current else None, "loop": self.loop,
                "length": len(self._items), "upcoming": [t.public() for t in self._items[:limit]]}

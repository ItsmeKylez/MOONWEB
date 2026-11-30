"""Conversion between '2h30m' and seconds, in both directions."""

from __future__ import annotations

import re

_UNITS = {
    "s": 1,
    "sec": 1,
    "m": 60,
    "min": 60,
    "h": 3600,
    "hour": 3600,
    "hours": 3600,
    "d": 86400,
    "day": 86400,
    "days": 86400,
    "w": 604800,
    "week": 604800,
    "mo": 2592000,
    "y": 31536000,
}

_PATTERN = re.compile(r"(\d+)\s*([a-zA-Z]+)")


def parse_duration(text: str) -> int | None:
    """'1d12h' -> 131400.  Returns None if nothing is understood."""
    if not text:
        return None
    text = text.strip().lower().replace(" ", "")
    if text.isdigit():          # no unit -> minutes, which is what people expect
        return int(text) * 60
    total = 0
    found = False
    for amount, unit in _PATTERN.findall(text):
        mult = _UNITS.get(unit) or _UNITS.get(unit[:3]) or _UNITS.get(unit[0])
        if mult is None:
            continue
        total += int(amount) * mult
        found = True
    return total if found and total > 0 else None


def human_duration(seconds: int | float | None) -> str:
    """131400 -> '1d 12h'."""
    if not seconds or seconds <= 0:
        return "permanent"
    seconds = int(seconds)
    parts: list[str] = []
    for label, size in (("d", 86400), ("h", 3600), ("m", 60), ("s", 1)):
        if seconds >= size:
            value, seconds = divmod(seconds, size)
            parts.append(f"{value}{label}")
        if len(parts) == 2:      # two units are already plenty
            break
    return " ".join(parts) if parts else "0s"

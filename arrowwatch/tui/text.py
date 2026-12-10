"""Stdlib-only text helpers shared by the Textual and lite consoles.

Nothing here imports Textual, curses or bleak, so ``arrowwatch/tui/lite.py``
and the built single-file console can use the same clipping and sparklines.
Widths are display widths: CJK/emoji count as two columns, combining marks as
zero. The screens themselves are ASCII, but typed notification text is not.
"""

from __future__ import annotations

import unicodedata

_BARS = " .:-=+*#%@"


def short(text: str, limit: int = 200) -> str:
    return text if len(text) <= limit else text[:limit - 1] + "…"


def char_width(char: str) -> int:
    if unicodedata.combining(char):
        return 0
    return 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1


def display_width(text: str) -> int:
    return sum(char_width(char) for char in text)


def clean(text: str) -> str:
    """Replace control characters (newline, tab, ESC) with a space."""
    return "".join(" " if ord(char) < 32 or ord(char) == 127 else char
                   for char in text)


def clip(text: str, width: int) -> str:
    """The longest prefix that fits in ``width`` display columns."""
    if width <= 0:
        return ""
    out: list[str] = []
    used = 0
    for char in clean(text):
        size = char_width(char)
        if used + size > width:
            break
        out.append(char)
        used += size
    return "".join(out)


def pad(text: str, width: int) -> str:
    """Clip then pad to exactly ``width`` display columns."""
    clipped = clip(text, width)
    return clipped + " " * (width - display_width(clipped))


def bars(values: list[float], width: int = 48) -> str:
    """One-line ASCII bars; always returns exactly ``width`` glyphs."""
    if not values:
        return " " * width
    values = list(values)[-width:]
    values += [0] * (width - len(values))
    peak = max(values) or 1
    return "".join(_BARS[min(len(_BARS) - 1, int(v / peak * (len(_BARS) - 1)))]
                   for v in values)
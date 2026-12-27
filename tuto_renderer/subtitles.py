"""Subtitles in the .sbv format (accepted by YouTube), from the lines of the video and their times. Pure code."""
from __future__ import annotations

import re
import textwrap
from typing import Sequence

MAX_COLUMNS = 42
MAX_ROWS = 2


def timestamp(seconds: float) -> str:
    milliseconds = round(seconds * 1000)
    hours, rest = divmod(milliseconds, 3_600_000)
    minutes, rest = divmod(rest, 60_000)
    secs, milliseconds = divmod(rest, 1000)
    return f"{hours}:{minutes:02d}:{secs:02d}.{milliseconds:03d}"


def _cues(start: float, end: float, text: str) -> list[tuple[float, float, list[str]]]:
    """A long line becomes several cues that share its time, in proportion to their length."""
    held = re.sub(r" (?=[!?:;»])|(?<=«) ", "\u00a0", text)  # French spaces that must not end a row
    rows = [row.replace("\u00a0", " ")
            for row in textwrap.wrap(held, MAX_COLUMNS, break_long_words=True, break_on_hyphens=False)]
    groups = [rows[i:i + MAX_ROWS] for i in range(0, len(rows), MAX_ROWS)]
    total = sum(len(row) for row in rows)
    cues, done = [], 0
    for group in groups:
        begin = start + (end - start) * done / total
        done += sum(len(row) for row in group)
        cues.append((begin, start + (end - start) * done / total, group))
    return cues


def sbv(lines: Sequence[tuple[float, float, str]]) -> str:
    """`lines`: (start, end, text), in order."""
    blocks = [f"{timestamp(a)},{timestamp(b)}\n" + "\n".join(rows)
              for start, end, text in lines for a, b, rows in _cues(start, end, text)]
    return "\n\n".join(blocks) + "\n"

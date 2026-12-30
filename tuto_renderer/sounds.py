"""Keyboard sounds, cut from a recording of a real keyboard (assets/sounds): always the same.

Each kind (key, space, enter, back) has a few takes, used in turn. Pure Python (wave).
"""
from __future__ import annotations

import wave
from functools import lru_cache
from pathlib import Path

RATE = 44100
SOUNDS_DIR = Path(__file__).resolve().parent.parent / "assets" / "sounds"
KINDS = ("key", "space", "enter", "back")
VOLUME = 0.55  # a keyboard stays below the voice


@lru_cache(maxsize=None)
def _takes(kind: str) -> tuple[tuple[float, ...], ...]:
    takes = []
    for path in sorted(SOUNDS_DIR.glob(f"{kind}-*.wav")):
        with wave.open(str(path), "rb") as audio:
            data = audio.readframes(audio.getnframes())
        takes.append(tuple(int.from_bytes(data[i:i + 2], "little", signed=True) / 32767
                           for i in range(0, len(data), 2)))
    return tuple(takes)


def click(kind: str, variant: int) -> list[float]:
    if kind not in KINDS:
        raise ValueError(f"unknown keyboard sound: {kind}")
    takes = _takes(kind)
    return list(takes[variant % len(takes)])


def write_typing_wav(path: Path, events: list[tuple[float, str]], duration: float) -> None:
    """A mono 16-bit WAV of `duration` seconds with a click at each (time, kind)."""
    total = int(duration * RATE)
    buffer = [0.0] * total
    for number, (time_, kind) in enumerate(events):
        start = int(time_ * RATE)
        for offset, value in enumerate(click(kind, number)):
            if start + offset >= total:
                break
            buffer[start + offset] += value * VOLUME
    peak = max((abs(v) for v in buffer), default=0.0)
    scale = 1.0 / peak if peak > 1.0 else 1.0
    data = b"".join(int(max(-1.0, min(1.0, v * scale)) * 32767).to_bytes(2, "little", signed=True) for v in buffer)
    with wave.open(str(path), "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(RATE)
        audio.writeframes(data)

"""Keyboard sounds, synthesized: nothing to download or to ship, and always the same.

A click is a short burst of noise with a quick decay plus a low thump. Pure Python (wave + math).
"""
from __future__ import annotations

import math
import random
import wave
from pathlib import Path

RATE = 44100
VARIANTS = 4
# kind -> (seconds, noise level, thump level, thump Hz, decay)
KINDS = {
    "key": (0.045, 0.8, 0.35, 180.0, 90.0),
    "space": (0.075, 0.65, 0.55, 120.0, 55.0),
    "enter": (0.09, 0.7, 0.7, 100.0, 45.0),
    "back": (0.04, 0.7, 0.3, 200.0, 100.0),
}
VOLUME = 0.55  # a keyboard stays below the voice


def click(kind: str, variant: int) -> list[float]:
    if kind not in KINDS:
        raise ValueError(f"unknown keyboard sound: {kind}")
    seconds, noise, thump, hertz, decay = KINDS[kind]
    random_ = random.Random(f"{kind}:{variant % VARIANTS}")
    detune = 0.9 + random_.random() * 0.25
    count = int(seconds * RATE)
    previous, samples = 0.0, []
    for index in range(count):
        t = index / RATE
        white = random_.uniform(-1.0, 1.0)
        bright = white - previous  # a crude high-pass: clicks are not rumbles
        previous = white
        envelope = math.exp(-decay * t * 1.4)
        fade = min(1.0, (count - index) / (0.005 * RATE))  # no click at the end of the click
        value = (noise * 0.5 * bright + thump * math.sin(2 * math.pi * hertz * detune * t)) * envelope * fade
        samples.append(value)
    peak = max(abs(v) for v in samples) or 1.0
    return [v / peak * 0.9 for v in samples]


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

"""Cleaning of the voice segments before the video is assembled.

The voice model sometimes adds something after what it was asked to say: a stray syllable, a long
quiet noise (babbling, a rumble). The levels of the segment tell: after the real speech there is a
silence, then something that should not be there. We cut the segment after the last real sound.
Pure functions on the levels, plus ffmpeg for decoding and cutting.
"""
from __future__ import annotations

import array
import math
import re
import shutil
import subprocess
from pathlib import Path
from typing import Callable, Sequence

from .episode import Episode
from .voice import plan_jobs

HOP_SECONDS = 0.01
WINDOW_SECONDS = 0.02
ANALYSIS_RATE = 8000
FLOOR_DB = -120.0
RELATIVE_THRESHOLD_DB = 20.0  # what is more than this below the loud parts is not speech
MERGE_GAP_SECONDS = 0.12  # a shorter silence is inside a group (between two words)
KEYWORD_GAP_SECONDS = 0.15  # between the two words of "var dump": a longer silence ends the keyword
TAIL_GAP_SECONDS = 0.3  # after a silence this long, something that is not covered by the text is a tail
PAD_SECONDS = 0.12  # kept after the last sound (the end of a word, a breath)
FADE_SECONDS = 0.04
CHARACTERS_PER_SECOND = 17.0  # French, measured on the generated voice
COVERED = 0.75  # the speech before the tail already lasts this much of what the text needs
AUDIBLE_DB = 40.0  # what is less than this below the speech is heard
SHORT_TAIL_SECONDS = 0.6
QUIET_TAIL_DB = 6.0  # a tail this much quieter than the speech is noise
END_MARGIN_SECONDS = 0.1  # no cut in the last moments: nothing to gain

Decoder = Callable[[Path], tuple[Sequence[int], int]]
Runner = Callable[[list[str]], int]


def frame_levels(samples: Sequence[int], rate: int) -> list[float]:
    """Level in dB (re full scale) of every 10 ms, on a window of 20 ms."""
    hop, window = max(1, int(rate * HOP_SECONDS)), max(2, int(rate * WINDOW_SECONDS))
    levels = []
    for start in range(0, len(samples) - window + 1, hop):
        energy = sum(value * value for value in samples[start:start + window]) / window
        levels.append(max(FLOOR_DB, 10 * math.log10(energy / 32768 ** 2)) if energy > 0 else FLOOR_DB)
    return levels


def _groups(levels: Sequence[float], threshold: float, merge: float) -> list[tuple[float, float]]:
    """Runs of loud frames as (start, end) seconds; a silence shorter than `merge` does not split a run."""
    groups: list[list[float]] = []
    for number, level in enumerate(levels):
        if level < threshold:
            continue
        start, end = number * HOP_SECONDS, (number + 1) * HOP_SECONDS
        if groups and start - groups[-1][1] < merge:
            groups[-1][1] = end
        else:
            groups.append([start, end])
    return [(a, b) for a, b in groups]


def _mean(levels: Sequence[float], start: float, end: float) -> float:
    frames = levels[int(start / HOP_SECONDS):int(math.ceil(end / HOP_SECONDS))] or [FLOOR_DB]
    return sum(frames) / len(frames)


def _weighted_mean(levels: Sequence[float], groups: list[tuple[float, float]]) -> float:
    seconds = sum(b - a for a, b in groups)
    return sum(_mean(levels, a, b) * (b - a) for a, b in groups) / seconds


def cut_point(levels: Sequence[float], text: str, lang: str) -> float | None:
    """Where to cut the segment (seconds), or None when it is clean."""
    if not levels:
        return None
    ordered = sorted(levels)
    reference = ordered[int(len(ordered) * 0.95)] if len(ordered) > 1 else ordered[0]
    if reference <= FLOOR_DB + 20:
        return None
    threshold = reference - RELATIVE_THRESHOLD_DB
    total = len(levels) * HOP_SECONDS
    if lang != "fr":  # a keyword: a word or two, nothing after a pause
        groups = _groups(levels, threshold, KEYWORD_GAP_SECONDS)
        keep = min(1, len(groups))
    else:
        groups = _groups(levels, threshold, MERGE_GAP_SECONDS)
        keep = len(groups)
        letters = len(re.findall(r"\w", text))
        needed = COVERED * letters / CHARACTERS_PER_SECOND
        for number in range(1, len(groups)):
            if groups[number][0] - groups[number - 1][1] < TAIL_GAP_SECONDS:
                continue
            before, rest = groups[:number], groups[number:]
            spoken = sum(b - a for a, b in before)
            rest_seconds = sum(b - a for a, b in rest)
            if spoken < needed:
                continue  # the text is not said yet: what follows the pause is the end of the sentence
            if rest_seconds <= SHORT_TAIL_SECONDS or _weighted_mean(levels, rest) <= _weighted_mean(levels, before) - QUIET_TAIL_DB:
                keep = number  # the first pause after which only a stray syllable or a noise follows
                break
    if not groups:
        return None
    cut = groups[keep - 1][1] + PAD_SECONDS
    if cut >= total - END_MARGIN_SECONDS:
        return None
    # something audible after the cut (a dropped group, or a noise too quiet to be a group): a tail
    return cut if max(levels[int(cut / HOP_SECONDS):]) > reference - AUDIBLE_DB else None


def ffmpeg_decoder(ffmpeg: str) -> Decoder:
    def decode(path: Path) -> tuple[Sequence[int], int]:
        samples = array.array("h")
        try:  # best effort: a segment that cannot be analysed is kept as it is
            result = subprocess.run(  # list argv: no shell
                [ffmpeg, "-v", "error", "-i", str(path), "-f", "s16le", "-ac", "1", "-ar", str(ANALYSIS_RATE), "pipe:1"],
                capture_output=True, check=False, timeout=300,
            )
            samples.frombytes(result.stdout[: len(result.stdout) // 2 * 2])
        except (OSError, subprocess.SubprocessError):
            pass
        return samples, ANALYSIS_RATE
    return decode


def cut_argv(ffmpeg: str, source: Path, target: Path, seconds: float) -> list[str]:
    fade = max(seconds - FADE_SECONDS, 0.0)
    return [ffmpeg, "-y", "-loglevel", "error", "-i", str(source), "-t", f"{seconds:.3f}",
            "-af", f"afade=t=out:st={fade:.3f}:d={FADE_SECONDS}", "-c:a", "libmp3lame", "-q:a", "2", str(target)]


def clean_audio(episode: Episode, audio_dir: Path, clean_dir: Path, *, decoder: Decoder, runner: Runner,
                ffmpeg: str, log: Callable[[str], None] = lambda message: None) -> dict[str, float]:
    """Copy every segment to clean_dir, cut where it has a tail. Returns the cuts made (file name -> seconds)."""
    clean_dir.mkdir(parents=True, exist_ok=True)
    cuts: dict[str, float] = {}
    for job in plan_jobs(episode):
        source, target = audio_dir / job.filename, clean_dir / job.filename
        if not source.is_file():
            continue  # the video step lists the missing files
        samples, rate = decoder(source)
        cut = cut_point(frame_levels(samples, rate), job.text, job.lang)
        if cut is not None:
            target.unlink(missing_ok=True)
            code = runner(cut_argv(ffmpeg, source, target, cut))
            if code == 0 and target.is_file():
                cuts[job.filename] = cut
                log(f"{job.stem}: tail removed ({len(samples) / rate:.1f} s -> {cut:.1f} s)")
                continue
            log(f"{job.stem}: the tail could not be cut (ffmpeg exited with code {code}), the segment is kept as it is")
        shutil.copyfile(source, target)
    return cuts

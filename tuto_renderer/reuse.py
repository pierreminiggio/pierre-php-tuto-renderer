"""Which voices of an episode were already said by an earlier one.

The voice cache reuses them by itself (same voice, language, text and settings). This report only reads the
scripts, so that the author of a new episode can see it: it does not look at the private cache.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from .cache import cache_key
from .episode import Episode, EpisodeError, load_episode, parse_episode_name
from .voice import DEFAULT_VOICE, VoiceJob, plan_jobs


@dataclass(frozen=True)
class ReuseReport:
    reused: list[tuple[VoiceJob, str]]  # voice, name of the first episode that says it
    new: list[VoiceJob]
    translation_mismatches: list[tuple[str, str, str, str, str]]  # french, language, here, before, episode


def earlier_episodes(root: Path, episode: Episode) -> list[Episode]:
    found = []
    for folder in (root / "episodes").iterdir():
        try:
            number, _ = parse_episode_name(folder.name)
        except EpisodeError:
            continue
        if number < episode.number:
            found.append(load_episode(root, folder.name))
    return sorted(found, key=lambda other: other.number)


def reuse_report(root: Path, episode: Episode, languages: Sequence[str] = ()) -> ReuseReport:
    said: dict[str, str] = {}  # cache key -> first episode
    translated: dict[tuple[str, str], tuple[str, str]] = {}  # (french line, language) -> (translation, episode)
    for other in earlier_episodes(root, episode):
        spoken = tuple(code for code in languages if all(code in step.translations for step in other.steps))
        for job in plan_jobs(other, spoken):
            said.setdefault(cache_key(job, DEFAULT_VOICE), other.name)
        for step in other.steps:
            for code, lines in step.translations.items():
                for french, line in zip(step.narration, lines):
                    translated[french, code] = (line, other.name)  # the latest one is the reference

    reused, new, seen = [], [], set()
    for job in plan_jobs(episode, languages):
        key = cache_key(job, DEFAULT_VOICE)
        if key in seen:
            continue
        seen.add(key)
        if key in said:
            reused.append((job, said[key]))
        else:
            new.append(job)

    mismatches = []
    for step in episode.steps:
        for code in languages:
            for french, line in zip(step.narration, step.translations.get(code, [])):
                before = translated.get((french, code))
                if before and before[0] != line:
                    mismatches.append((french, code, line, *before))
    return ReuseReport(reused, new, mismatches)

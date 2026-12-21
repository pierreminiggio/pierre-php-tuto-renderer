"""Episode data: name, loading, validation and step resolution.

An episode is `episodes/<number>-<slug>/episode.json`. Pure code, no network, no browser.
"""
from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass
from pathlib import Path

FIRST_EPISODE_NUMBER = 8  # 7 episodes were published before this repository existed

LEFT_TYPES = ("tutorials", "files")
MIDDLE_TYPES = ("code", "terminal")
RIGHT_TYPES = ("doc", "web")
BAND_TYPES = {"left": LEFT_TYPES, "middle": MIDDLE_TYPES, "right": RIGHT_TYPES}
BANDS = tuple(BAND_TYPES)

_NAME = re.compile(r"([1-9][0-9]*)-([a-z0-9]+(?:-[a-z0-9]+)*)")
_STEP_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,39}")


class EpisodeError(Exception):
    def __init__(self, problems: list[str] | str):
        self.problems = [problems] if isinstance(problems, str) else list(problems)
        super().__init__("; ".join(self.problems))


@dataclass(frozen=True)
class Step:
    id: str
    narration: list[str]
    left: dict | None
    middle: dict | None
    right: dict | None


@dataclass(frozen=True)
class Episode:
    number: int
    slug: str
    title: str
    title_file: str
    steps: tuple[Step, ...]

    @property
    def name(self) -> str:
        return f"{self.number}-{self.slug}"


@dataclass
class ResolvedStep:
    index: int
    id: str
    narration: list[str]
    left: dict
    middle: dict
    right: dict


def parse_episode_name(name: str) -> tuple[int, str]:
    match = _NAME.fullmatch(name or "")
    if not match:
        raise EpisodeError(f"episode: '{name}' does not follow the [number]-[slug] format (e.g. 8-conditions)")
    number = int(match.group(1))
    if number < FIRST_EPISODE_NUMBER:
        raise EpisodeError(f"episode: number must be at least {FIRST_EPISODE_NUMBER}, got {number}")
    return number, match.group(2)


def episode_dir(root: Path, name: str) -> Path:
    return root / "episodes" / name


def _check_band(step_label: str, band: str, state, problems: list[str]) -> None:
    if not isinstance(state, dict):
        problems.append(f"{step_label}: '{band}' must be an object")
        return
    allowed = BAND_TYPES[band]
    if state.get("type") not in allowed:
        problems.append(f"{step_label}: {band}.type '{state.get('type')}' is not one of {', '.join(allowed)}")


def load_episode(root: Path, name: str) -> Episode:
    number, slug = parse_episode_name(name)
    path = episode_dir(root, name) / "episode.json"
    if not path.is_file():
        raise EpisodeError(f"episode: '{name}' not found (expected {path.relative_to(root).as_posix()})")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise EpisodeError(f"{name}/episode.json is not valid JSON: {error}") from error
    if not isinstance(data, dict):
        raise EpisodeError(f"{name}/episode.json must contain an object")

    problems: list[str] = []
    if data.get("number") != number or data.get("slug") != slug:
        problems.append(f"number/slug in episode.json does not match the folder name '{name}'")
    title = data.get("title")
    if not isinstance(title, str) or not title.strip():
        problems.append("title: must be a non-empty text")
    title_file = data.get("title_file")
    if not isinstance(title_file, str) or not title_file.strip() or "/" in title_file or "\\" in title_file:
        problems.append("title_file: must be a file name (no folder)")

    raw_steps = data.get("steps")
    steps: list[Step] = []
    if not isinstance(raw_steps, list) or not raw_steps:
        problems.append("steps: at least one step is required")
        raw_steps = []
    seen: set[str] = set()
    for position, raw in enumerate(raw_steps, start=1):
        label = f"step {position}"
        if not isinstance(raw, dict):
            problems.append(f"{label}: must be an object")
            continue
        step_id = raw.get("id")
        if not isinstance(step_id, str) or not _STEP_ID.fullmatch(step_id):
            problems.append(f"{label}: id must be lowercase letters, digits, - or _ (got {step_id!r})")
        elif step_id in seen:
            problems.append(f"{label}: duplicate id '{step_id}'")
        else:
            seen.add(step_id)
            label = f"step {position} ({step_id})"
        narration = raw.get("narration")
        if (not isinstance(narration, list) or not narration
                or not all(isinstance(line, str) and line.strip() for line in narration)):
            problems.append(f"{label}: narration must be a non-empty list of non-empty lines")
            narration = []
        bands = {}
        for band in BANDS:
            if band in raw:
                _check_band(label, band, raw[band], problems)
            bands[band] = raw.get(band)
        if position == 1:
            for band in BANDS:
                if raw.get(band) is None:
                    problems.append(f"first step must define the {band} band")
        steps.append(Step(id=str(step_id), narration=narration, **bands))

    if problems:
        raise EpisodeError(problems)
    return Episode(number=number, slug=slug, title=title, title_file=title_file, steps=tuple(steps))


def resolve_steps(episode: Episode) -> list[ResolvedStep]:
    """Fill each band that a step leaves out with the state of the previous step."""
    resolved: list[ResolvedStep] = []
    current: dict[str, dict] = {}
    for index, step in enumerate(episode.steps, start=1):
        for band in BANDS:
            state = getattr(step, band)
            if state is not None:
                current[band] = state
        resolved.append(ResolvedStep(
            index=index, id=step.id, narration=list(step.narration),
            **{band: copy.deepcopy(current[band]) for band in BANDS},
        ))
    return resolved

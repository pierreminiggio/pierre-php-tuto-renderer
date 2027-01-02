"""Episode data: name, loading, validation and step resolution.

An episode is `episodes/<number>-<slug>/episode.json`. Pure code, no network, no browser.
"""
from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence

from .languages import BASE_LANGUAGE, EXTRA_LANGUAGES, split_languages
from .videos import load_videos
from .youtube import check as check_youtube, documentation_links

FIRST_EPISODE_NUMBER = 8  # 7 episodes were published before this repository existed

LEFT_TYPES = ("tutorials", "files")
MIDDLE_TYPES = ("code", "terminal")
RIGHT_TYPES = ("doc", "web", "video")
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
    pointer: tuple | None = None  # where the mouse goes: [{"band", "line" | "target", "at"}]
    type_line: int | None = None  # narration line (1-based) during which the typing happens
    translations: dict[str, list[str]] = field(default_factory=dict)  # language -> one line per narration line

    def lines(self, language: str) -> list[str]:
        return self.narration if language == BASE_LANGUAGE else self.translations[language]


@dataclass(frozen=True)
class Episode:
    number: int
    slug: str
    title: str
    title_file: str
    steps: tuple[Step, ...]
    youtube: dict | None = None
    videos: dict[int, dict] = field(default_factory=dict)  # the other videos it shows, by number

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
    pointer: tuple | None = None
    type_line: int | None = None


def parse_episode_name(name: str) -> tuple[int, str]:
    match = _NAME.fullmatch(name or "")
    if not match:
        raise EpisodeError(f"episode: '{name}' does not follow the [number]-[slug] format (e.g. 8-conditions)")
    number = int(match.group(1))
    if number < FIRST_EPISODE_NUMBER:
        raise EpisodeError(f"episode: number must be at least {FIRST_EPISODE_NUMBER}, got {number}")
    return number, match.group(2)


def parse_languages(text: str) -> tuple[str, ...]:
    languages = split_languages(text)
    unknown = [code for code in languages if code not in EXTRA_LANGUAGES]
    if unknown:
        raise EpisodeError(f"languages: {', '.join(unknown)} cannot be spoken (choose among {', '.join(EXTRA_LANGUAGES)})")
    return languages


def missing_translations(episode: Episode, languages: Sequence[str]) -> list[str]:
    """One problem per language that some steps are not translated into."""
    problems = []
    for language in languages:
        missing = [step.id for step in episode.steps if language not in step.translations]
        if missing:
            problems.append(f"languages: no '{language}' translation for the step(s) {', '.join(missing)}")
    return problems


def _check_translations(label: str, raw, lines: int, problems: list[str]) -> dict[str, list[str]]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        problems.append(f"{label}: translations must be an object, language -> lines")
        return {}
    for language, translated in raw.items():
        if language not in EXTRA_LANGUAGES:
            problems.append(f"{label}: translations: '{language}' cannot be spoken")
        elif (not isinstance(translated, list) or len(translated) != lines
                or not all(isinstance(line, str) and line.strip() for line in translated)):
            problems.append(f"{label}: translations.{language} must have one line per narration line ({lines})")
    return raw


def episode_dir(root: Path, name: str) -> Path:
    return root / "episodes" / name


def _check_band(step_label: str, band: str, state, problems: list[str]) -> None:
    if not isinstance(state, dict):
        problems.append(f"{step_label}: '{band}' must be an object")
        return
    allowed = BAND_TYPES[band]
    if state.get("type") not in allowed:
        problems.append(f"{step_label}: {band}.type '{state.get('type')}' is not one of {', '.join(allowed)}")
    if "save_as" in state:
        name = state["save_as"]
        if not (isinstance(name, str) and name.strip() and name == state.get("active_tab")):
            problems.append(f"{step_label}: {band}.save_as must be the file name of the active tab")


def _check_pointer(label: str, raw, lines: int, problems: list[str]) -> tuple | None:
    if raw is None:
        return None
    items = [raw] if isinstance(raw, dict) else raw
    if not isinstance(items, list) or not items or not all(isinstance(item, dict) for item in items):
        problems.append(f"{label}: pointer must be an object or a list of objects")
        return None
    valid = True
    for item in items:
        line, target, at = item.get("line"), item.get("target"), item.get("at", 1)
        if item.get("band") not in BANDS:
            problems.append(f"{label}: pointer.band must be one of {', '.join(BANDS)}")
            valid = False
        if not ((isinstance(line, int) and not isinstance(line, bool) and line >= 1 and target is None)
                or (isinstance(target, str) and target.strip() and line is None)):
            problems.append(f"{label}: pointer needs a line (number, from 1) or a target (name)")
            valid = False
        if not (isinstance(at, int) and not isinstance(at, bool) and 1 <= at <= lines):
            problems.append(f"{label}: pointer.at must be a line of the narration (1 to {lines})")
            valid = False
    return tuple(items) if valid else None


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
    if "ready" in data and not isinstance(data["ready"], bool):
        problems.append("ready: must be true or false")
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
        pointer = _check_pointer(label, raw.get("pointer"), len(narration), problems)
        type_line = raw.get("type_line")
        if type_line is not None and not (isinstance(type_line, int) and not isinstance(type_line, bool)
                                          and 1 <= type_line <= len(narration)):
            problems.append(f"{label}: type_line must be a line of the narration (1 to {len(narration)})")
            type_line = None
        translations = _check_translations(label, raw.get("translations"), len(narration), problems)
        bands = {}
        for band in BANDS:
            if band in raw:
                _check_band(label, band, raw[band], problems)
            bands[band] = raw.get(band)
        if position == 1:
            for band in BANDS:
                if raw.get(band) is None:
                    problems.append(f"first step must define the {band} band")
        steps.append(Step(id=str(step_id), narration=narration, pointer=pointer, type_line=type_line,
                          translations=translations, **bands))

    known = load_videos(root)
    videos = {}
    for step in steps:
        if step.right and step.right.get("type") == "video":
            wanted = step.right.get("episode")
            if wanted in known:
                videos[wanted] = known[wanted]
            else:
                problems.append(f"step '{step.id}': the video of episode {wanted} is not in assets/videos/videos.json")
    if problems:
        raise EpisodeError(problems)
    youtube = data.get("youtube")
    if youtube is not None:
        problems = check_youtube(youtube, [step.id for step in steps],
                                 documentation_links(step.right for step in steps), set(videos))
        if problems:
            raise EpisodeError(problems)
    return Episode(number=number, slug=slug, title=title, title_file=title_file, steps=tuple(steps), youtube=youtube,
                   videos=videos)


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
            index=index, id=step.id, narration=list(step.narration), pointer=step.pointer, type_line=step.type_line,
            **{band: copy.deepcopy(current[band]) for band in BANDS},
        ))
    return resolved

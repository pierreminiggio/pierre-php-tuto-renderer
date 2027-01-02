"""Titles and descriptions for YouTube, one text file per language, ready to paste.

The texts are written in the episode ("youtube"). "{chapters}" in a description is replaced by the list of
chapters, timed from the video: YouTube wants it to start at 00:00, with 3 chapters or more of 10 seconds or more.
"{docs}" is replaced by the links of the php.net pages shown on screen.
"""
from __future__ import annotations

import re

from pathlib import Path

LANGUAGES = ("fr", "en", "es", "de", "it", "zh-Hans", "zh-Hant")
MAX_TITLE, MAX_DESCRIPTION = 100, 5000
CHAPTER_SECONDS = 10
CHAPTER_LINE = 80  # room for one chapter line in the description


def documentation_links(screens) -> list[str]:
    """The php.net pages shown in the right band, each once, in the order they appear."""
    urls = [s["url"] for s in screens if s and s.get("type") == "doc" and s.get("url", "").startswith("php.net/")]
    return ["https://www." + url for url in dict.fromkeys(urls)]


def check(raw, step_ids: list[str], links: list[str] = (),
          shown: set[int] = frozenset()) -> list[str]:
    """The problems of the "youtube" block of an episode."""
    if not isinstance(raw, dict) or not isinstance(raw.get("languages"), dict):
        return ["youtube: must be an object with 'chapters' and 'languages'"]
    problems = []
    chapters = raw.get("chapters") or []
    for step_id in chapters:
        if step_id not in step_ids:
            problems.append(f"youtube: chapter '{step_id}' is not a step")
    order = [step_ids.index(c) for c in chapters if c in step_ids]
    if chapters and (order != sorted(set(order)) or order[:1] != [0]):
        problems.append("youtube: chapters must follow the steps and start with the first one")
    room = CHAPTER_LINE * len(chapters) + sum(len(link) + 1 for link in links)
    for code in LANGUAGES:
        text = raw["languages"].get(code)
        if not isinstance(text, dict):
            problems.append(f"youtube: language '{code}' is missing")
            continue
        for key, limit in (("title", MAX_TITLE), ("description", MAX_DESCRIPTION - room)):
            value = text.get(key)
            if not isinstance(value, str) or not value.strip() or len(value) > limit or set("<>") & set(value):
                problems.append(f"youtube: {code} {key} must be 1 to {limit} characters, without < or >")
        for number in sorted({int(n) for n in re.findall(r"lien-episode-([0-9]+)", str(text.get("description")))} - shown):
            problems.append(f"youtube: {code} description: lien-episode-{number} is linked but its video is never shown")
        if links and "{docs}" not in str(text.get("description")):
            problems.append(f"youtube: {code} description needs {{docs}}, the links of the documentation shown")
        if len(text.get("chapters") or []) != len(chapters):
            problems.append(f"youtube: {code} chapters must have {len(chapters)} names")
    return problems


def description(episode, language: str, starts: dict[str, float], total: float) -> str:
    text = episode.youtube["languages"][language]
    kept: list[tuple[int, str]] = []
    for step_id, name in zip(episode.youtube["chapters"], text["chapters"]):
        second = int(starts[step_id])
        if total - second >= CHAPTER_SECONDS and (not kept or second - kept[-1][0] >= CHAPTER_SECONDS):
            kept.append((second, name))
    listed = "\n".join(f"{s // 60:02d}:{s % 60:02d} {name}" for s, name in kept) if len(kept) >= 3 else ""
    links = "\n".join(documentation_links(step.right for step in episode.steps))
    return text["description"].replace("{chapters}", listed).replace("{docs}", links)


def write_metadata(episode, starts: dict[str, float], total: float, folder: Path) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for language in LANGUAGES:
        path = folder / f"{language}.txt"
        title = episode.youtube["languages"][language]["title"]
        path.write_text(f"{title}\n\n{description(episode, language, starts, total)}\n", encoding="utf-8")
        paths.append(path)
    return paths

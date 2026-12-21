"""Entry points used by the GitHub Actions workflow.

The episode name comes from the EPISODE environment variable (never interpolated in a shell).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Callable, Mapping

from .episode import Episode, EpisodeError, load_episode
from .render import RenderError, Runner, render_frames

Out = Callable[[str], None]


def _error(problems: list[str], out: Out) -> int:
    for problem in problems:
        out(f"::error::{problem}")
    return 1


def _append(path: str | None, text: str) -> None:
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(text)


def _check(env: Mapping[str, str], root: Path, out: Out) -> Episode | None:
    name = (env.get("EPISODE") or "").strip()
    if not name:
        _error(["EPISODE is not set: give the episode name, e.g. 8-conditions"], out)
        return None
    try:
        return load_episode(root, name)
    except EpisodeError as error:
        _error(error.problems, out)
        return None


def validate(env: Mapping[str, str], root: Path, out: Out) -> int:
    episode = _check(env, root, out)
    if episode is None:
        return 1
    count = len(episode.steps)
    out(f"Episode {episode.name}: {count} {'step' if count == 1 else 'steps'}")
    return 0


def frames(env: Mapping[str, str], root: Path, out: Out, runner: Runner | None, chrome: str | None) -> int:
    if _check(env, root, out) is None:
        return 1
    name = env["EPISODE"].strip()
    out_dir = Path(env.get("OUT_DIR") or "out")
    try:
        rendered = render_frames(root, name, out_dir, runner=runner, chrome=chrome)
    except (EpisodeError, RenderError) as error:
        return _error(getattr(error, "problems", None) or [str(error)], out)
    count = len(rendered)
    noun = "frame" if count == 1 else "frames"
    _append(env.get("GITHUB_STEP_SUMMARY"), f"### Episode {name}\n\n{count} {noun} rendered.\n")
    out(f"{count} {noun} written in {out_dir / 'frames'}")
    return 0


def main(argv: list[str], env: Mapping[str, str], root: Path | None = None, runner: Runner | None = None,
         chrome: str | None = None, out: Out = print) -> int:
    root = root or Path.cwd()
    if len(argv) != 1 or argv[0] not in ("validate", "frames"):
        out("usage: python -m tuto_renderer validate|frames")
        return 2
    if argv[0] == "validate":
        return validate(env, root, out)
    return frames(env, root, out, runner, chrome)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], os.environ))

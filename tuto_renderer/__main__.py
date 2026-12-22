"""Entry points used by the GitHub Actions workflow.

The episode name comes from the EPISODE environment variable (never interpolated in a shell).
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Callable, Mapping

from .episode import Episode, EpisodeError, load_episode
from .github import GitHub
from .render import Dumper, RenderError, Runner, render_animation, render_frames
from .pointer import PointerError
from .video import Probe, VideoError, build_video
from .voice import (
    DEFAULT_REF, DEFAULT_VOICE, VoiceError, collect_audio, generate_segment, generate_voices, plan_jobs,
)

MAX_MATRIX_JOBS = 256  # the limit of a GitHub Actions matrix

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


def frames(env: Mapping[str, str], root: Path, out: Out, runner: Runner | None, chrome: str | None,
           dumper: Dumper | None = None) -> int:
    if _check(env, root, out) is None:
        return 1
    name = env["EPISODE"].strip()
    out_dir = Path(env.get("OUT_DIR") or "out")
    try:
        rendered = render_frames(root, name, out_dir, runner=runner, chrome=chrome)
        render_animation(root, name, out_dir, runner=runner, chrome=chrome, dumper=dumper)
    except (EpisodeError, RenderError, PointerError) as error:
        return _error(getattr(error, "problems", None) or [str(error)], out)
    count = len(rendered)
    noun = "frame" if count == 1 else "frames"
    _append(env.get("GITHUB_STEP_SUMMARY"), f"### Episode {name}\n\n{count} {noun} rendered.\n")
    out(f"{count} {noun} written in {out_dir / 'frames'}")
    return 0


def _plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def _voice_context(env: Mapping[str, str], root: Path, out: Out, github: GitHub | None):
    """The episode, the token and the private repository: or None after the error lines."""
    private_repo = (env.get("VOICE_CLONER_REPO") or "").strip()
    if private_repo:
        out(f"::add-mask::{private_repo}")  # first of all: the name of the private repository must never show
    episode = _check(env, root, out)
    if episode is None:
        return None
    token = (env.get("GH_TOKEN") or "").strip()
    problems = []
    if not token and github is None:
        problems.append("GH_TOKEN is not set: it needs the secret VOICE_GENERATOR_TOKEN")
    if not private_repo:
        problems.append("VOICE_CLONER_REPO is not set: it needs the secret VOICE_CLONER_REPO (owner/name)")
    if problems:
        _error(problems, out)
        return None
    return episode, github or GitHub(token), private_repo


def plan(env: Mapping[str, str], root: Path, out: Out) -> int:
    """The segments to voice, as the JSON matrix of the voice jobs (GITHUB_OUTPUT: segments=[...])."""
    episode = _check(env, root, out)
    if episode is None:
        return 1
    stems = [job.stem for job in plan_jobs(episode)]
    if len(stems) > MAX_MATRIX_JOBS:
        return _error([f"{len(stems)} voice segments: a matrix is limited to {MAX_MATRIX_JOBS} jobs"], out)
    target = env.get("GITHUB_OUTPUT")
    if target:
        with open(target, "a", encoding="utf-8") as handle:
            handle.write(f"segments={json.dumps(stems)}\n")
    out(f"{_plural(len(stems), 'voice segment')}")
    return 0


def voice(env: Mapping[str, str], root: Path, out: Out, github: GitHub | None,
          sleep: Callable[[float], None] | None, clock: Callable[[], float] | None) -> int:
    context = _voice_context(env, root, out, github)
    if context is None:
        return 1
    episode, client, private_repo = context
    options = {}
    if sleep:
        options["sleep"] = sleep
    if clock:
        options["clock"] = clock
    settings = {"voice": env.get("VOICE_NAME") or DEFAULT_VOICE, "ref": env.get("VOICE_GENERATOR_REF") or DEFAULT_REF}

    segment = (env.get("SEGMENT") or "").strip()
    if segment:  # one job of the workflow = one segment, so that it can be re-run alone
        job = next((j for j in plan_jobs(episode) if j.stem == segment), None)
        if job is None:
            return _error([f"SEGMENT '{segment}' is not a segment of {episode.name}"], out)
        try:
            generate_segment(job, client, private_repo, log=out, **settings, **options)
        except VoiceError as error:
            return _error([str(error)], out)
        return 0

    try:
        result = generate_voices(episode, client, private_repo, Path(env.get("OUT_DIR") or "out"), log=out,
                                 **settings, **options)
    except VoiceError as error:
        return _error([str(error)], out)
    return _voice_report(env, episode, result, out)


def collect(env: Mapping[str, str], root: Path, out: Out, github: GitHub | None) -> int:
    context = _voice_context(env, root, out, github)
    if context is None:
        return 1
    episode, client, private_repo = context
    try:
        result = collect_audio(episode, client, private_repo, Path(env.get("OUT_DIR") or "out"), log=out)
    except VoiceError as error:
        return _error([str(error)], out)
    return _voice_report(env, episode, result, out)


def _voice_report(env: Mapping[str, str], episode, result, out: Out) -> int:
    problems = [f"segment '{stem}': {reason}" for stem, reason in result.failed.items()]
    problems += [f"release {tag} could not be deleted from the private repository: delete it by hand"
                 for tag in result.undeleted]
    problems += [f"run {run_id} of voice-generator could not be deleted: delete it by hand"
                 for run_id in result.undeleted_runs]
    count = len(result.files)
    _append(env.get("GITHUB_STEP_SUMMARY"),
            f"### Voices of {episode.name}\n\n{_plural(count, 'audio file')} downloaded, "
            f"{len(plan_jobs(episode)) - count} missing.\n")
    if problems:
        return _error(problems, out)
    out(f"{_plural(count, 'audio file')} written, private releases and voice-generator runs deleted")
    return 0


def video(env: Mapping[str, str], root: Path, out: Out, runner: Runner | None, ffmpeg: str | None,
          probe: Probe | None) -> int:
    episode = _check(env, root, out)
    if episode is None:
        return 1
    out_dir = Path(env.get("OUT_DIR") or "out")
    try:
        result = build_video(episode, out_dir, runner=runner, probe=probe, ffmpeg=ffmpeg)
    except VideoError as error:
        return _error(error.problems, out)
    minutes, seconds = divmod(round(result.total_seconds), 60)
    _append(env.get("GITHUB_STEP_SUMMARY"),
            f"### Video of {episode.name}\n\nepisode.mp4, {minutes}:{seconds:02d}, {_plural(len(result.clips), 'step')}.\n")
    out(f"episode.mp4 written in {out_dir / 'video'} ({minutes}:{seconds:02d})")
    return 0


def main(argv: list[str], env: Mapping[str, str], root: Path | None = None, runner: Runner | None = None,
         chrome: str | None = None, out: Out = print, github: GitHub | None = None,
         sleep: Callable[[float], None] | None = None, clock: Callable[[], float] | None = None,
         ffmpeg: str | None = None, probe: Probe | None = None, dumper: Dumper | None = None) -> int:
    root = root or Path.cwd()
    if len(argv) != 1 or argv[0] not in ("validate", "plan", "frames", "voice", "collect", "video"):
        out("usage: python -m tuto_renderer validate|plan|frames|voice|collect|video")
        return 2
    if argv[0] == "validate":
        return validate(env, root, out)
    if argv[0] == "plan":
        return plan(env, root, out)
    if argv[0] == "voice":
        return voice(env, root, out, github, sleep, clock)
    if argv[0] == "collect":
        return collect(env, root, out, github)
    if argv[0] == "video":
        return video(env, root, out, runner, ffmpeg, probe)
    return frames(env, root, out, runner, chrome, dumper)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], os.environ))

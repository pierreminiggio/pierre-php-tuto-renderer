"""Entry points used by the GitHub Actions workflow.

The episode name comes from the EPISODE environment variable (never interpolated in a shell).
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Callable, Mapping

from .audio import Decoder, ffmpeg_decoder
from .cache import (
    APPROVED, CACHE_BRANCH, CacheError, VoiceCache, cache_key, jobs_to_generate, merge_generated, parse_stems,
    pending_jobs, unique_jobs, unknown_stems,
)
from .episode import Episode, EpisodeError, load_episode, missing_translations, parse_languages
from .github import GitHub, GitHubError
from .reuse import reuse_report
from .render import Dumper, RenderError, Runner, render_animation, render_frames
from .pointer import PointerError
from .review import ReviewItem, build_review, tail_warning
from .video import Probe, VideoError, build_video
from .voice import (
    DEFAULT_REF, DEFAULT_VOICE, VoiceError, batch_from_payload, batch_payload, collect_generated, delete_releases,
    generate_batch, plan_batches, plan_jobs,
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
        episode = load_episode(root, name)
        problems = missing_translations(episode, _languages(env))
    except EpisodeError as error:
        problems = error.problems
    if problems:
        _error(problems, out)
        return None
    return episode


def _languages(env: Mapping[str, str]) -> tuple[str, ...]:
    """The extra languages of the run (LANGUAGES); _check reports those that cannot be used."""
    return parse_languages(env.get("LANGUAGES") or "")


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


def _voice_name(env: Mapping[str, str]) -> str:
    return (env.get("VOICE_NAME") or "").strip() or DEFAULT_VOICE


def _write_output(env: Mapping[str, str], name: str, value: str) -> None:
    _append(env.get("GITHUB_OUTPUT"), f"{name}={value}\n")


def plan(env: Mapping[str, str], root: Path, out: Out, github: GitHub | None = None) -> int:
    """The batches of voices that are not in the cache yet (GITHUB_OUTPUT: batches=[{name, stems}, ...])."""
    if (env.get("VOICE") or "").strip().lower() == "false":
        if _check(env, root, out) is None:
            return 1
        _write_output(env, "batches", "[]")
        out("Voices are skipped: the cache is used as it is")
        return 0
    context = _voice_context(env, root, out, github)
    if context is None:
        return 1
    episode, client, private_repo = context
    jobs = plan_jobs(episode, _languages(env))
    regenerate = parse_stems(env.get("REGENERATE") or "")
    unknown = unknown_stems(jobs, regenerate)
    if unknown:
        return _error([f"regenerate: unknown segment(s) {', '.join(unknown)}"], out)
    voice_name = _voice_name(env)
    try:
        entries = VoiceCache(client, private_repo).load()
    except (CacheError, GitHubError) as error:
        return _error([str(error)], out)
    missing = jobs_to_generate(jobs, entries, voice_name, regenerate)
    batches = plan_batches(missing, episode.name, (env.get("GITHUB_RUN_ID") or "local").strip())
    if len(batches) > MAX_MATRIX_JOBS:
        return _error([f"{len(batches)} voice batches: a matrix is limited to {MAX_MATRIX_JOBS} jobs"], out)
    _write_output(env, "batches", json.dumps([batch_payload(batch) for batch in batches]))
    keys = {cache_key(job, voice_name) for job in jobs}
    approved = sum(1 for key in keys if entries.get(key, {}).get("status") == APPROVED)
    out(f"{_plural(len(jobs), 'voice segment')}: {approved} approved in the cache, "
        f"{len(keys & set(entries)) - approved} pending, {len(missing)} to generate in {_plural(len(batches), 'batch')}")
    return 0


def voice(env: Mapping[str, str], root: Path, out: Out, github: GitHub | None,
          sleep: Callable[[float], None] | None, clock: Callable[[], float] | None) -> int:
    """One job of the workflow = one batch of voices, so that it can be re-run alone."""
    context = _voice_context(env, root, out, github)
    if context is None:
        return 1
    episode, client, private_repo = context
    options = {}
    if sleep:
        options["sleep"] = sleep
    if clock:
        options["clock"] = clock
    settings = {"voice": _voice_name(env), "ref": env.get("VOICE_GENERATOR_REF") or DEFAULT_REF}

    text = (env.get("BATCH") or "").strip()
    if not text:
        return _error(["BATCH is not set: it takes the batch of the matrix"], out)
    try:
        batch = batch_from_payload(plan_jobs(episode, _languages(env)), json.loads(text))
    except (ValueError, KeyError, TypeError) as error:
        return _error([f"BATCH is not a batch of {episode.name}: {error}"], out)
    try:
        generate_batch(batch, client, private_repo, log=out, **settings, **options)
    except VoiceError as error:
        return _error([str(error)], out)
    return 0


def _batches(env: Mapping[str, str], jobs, out: Out):
    text = (env.get("BATCHES") or "").strip() or "[]"
    try:
        return [batch_from_payload(jobs, payload) for payload in json.loads(text)]
    except (ValueError, KeyError, TypeError) as error:
        _error([f"BATCHES is not the list of batches of the plan: {error}"], out)
        return None


def store(env: Mapping[str, str], root: Path, out: Out, github: GitHub | None,
          decoder: Decoder | None = None, ffmpeg: str | None = None) -> int:
    """Put the new voices in the cache (pending), build the review bundle, apply `approve`, clean the releases."""
    context = _voice_context(env, root, out, github)
    if context is None:
        return 1
    episode, client, private_repo = context
    jobs = plan_jobs(episode, _languages(env))
    batches = _batches(env, jobs, out)
    if batches is None:
        return 1
    regenerate = parse_stems(env.get("REGENERATE") or "")
    unknown = unknown_stems(jobs, regenerate)
    if unknown:
        return _error([f"regenerate: unknown segment(s) {', '.join(unknown)}"], out)
    approve = (env.get("APPROVE") or "").strip().lower() == "true"
    voice_name = _voice_name(env)
    try:
        collected = collect_generated(batches, client, private_repo, episode.name, log=out)
    except VoiceError as error:
        return _error([str(error)], out)
    if collected.failed:
        return _error([f"segment '{stem}': {reason}" for stem, reason in collected.failed.items()], out)

    cache = VoiceCache(client, private_repo)
    try:
        entries = cache.load()
        merged, new_audio = merge_generated(jobs, entries, collected.audio, voice_name, regenerate, approve)
        waiting = pending_jobs(jobs, merged, voice_name)
        items, problems = [], []
        ffmpeg = ffmpeg or shutil.which("ffmpeg")
        decoder = decoder or (ffmpeg_decoder(ffmpeg) if ffmpeg else None)
        to_review = {cache_key(job, voice_name) for job in waiting}
        # the page holds every voice of the episode, so that an approved one can be listened to again
        for job in unique_jobs(jobs, voice_name) if waiting else ():
            key = cache_key(job, voice_name)
            data = new_audio.get(key) or cache.audio(key)
            if not data:
                if key in to_review:  # an approved voice without audio is reported by `fetch`
                    problems.append(f"segment '{job.stem}': no audio in the cache: generate it (voice enabled)")
                continue
            warning = tail_warning(data, job, decoder) if decoder and key in to_review else None
            items.append(ReviewItem(job, data, warning, new=key in new_audio, approved=key not in to_review))
        if problems:
            return _error(problems, out)
        extra = {f"review/{episode.name}.zip": build_review(episode, items)} if items else {}
        if merged != entries or new_audio or extra:
            cache.save(merged, new_audio, extra, f"voices of {episode.name}: {_plural(len(new_audio), 'new voice')}, "
                                                 f"{len(waiting)} to review")
    except (CacheError, GitHubError) as error:
        return _error([str(error)], out)

    _write_output(env, "pending", str(len(waiting)))
    _write_status(env, episode.name, len(waiting))
    _append(env.get("GITHUB_STEP_SUMMARY"), _store_summary(episode.name, len(new_audio), len(waiting), approve))
    out(f"{_plural(len(new_audio), 'new voice')} cached, {len(waiting)} to review")
    undeleted = delete_releases(client, private_repo, collected.releases)
    if undeleted:
        return _error([f"release {tag} could not be deleted from the private repository: delete it by hand"
                       for tag in undeleted], out)
    return 0


def _write_status(env: Mapping[str, str], name: str, pending: int) -> None:
    """OUT_DIR/status/status.json, uploaded by the workflow: pierre-youtube-content-manager waits while pending > 0."""
    if not env.get("OUT_DIR"):
        return
    folder = Path(env["OUT_DIR"]) / "status"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "status.json").write_text(json.dumps({"episode": name, "pending": pending}) + "\n", encoding="utf-8")


def _store_summary(name: str, generated: int, pending: int, approve: bool) -> str:
    text = f"### Voices of {name}\n\n{_plural(generated, 'new voice')} generated, {pending} waiting for review.\n"
    if pending:
        text += (f"\nThe video is built anyway: a red overlay marks the new voices of this run while they are heard.\n\n"
                 f"1. In the private voice repository, branch `{CACHE_BRANCH}`, download `review/{name}.zip`, "
                 "unzip it and open `review.html`.\n"
                 "2. Listen to each voice, tick **Bad** for those with a stray sound, then copy the list.\n"
                 "3. Run this workflow again: paste the list in `regenerate` (the bad ones are generated again) "
                 "and tick `approve` (all the other pending voices are approved).\n"
                 "4. Repeat until nothing is pending.\n")
    elif not approve:
        text += "\nEvery voice is approved.\n"
    return text


def fetch(env: Mapping[str, str], root: Path, out: Out, github: GitHub | None) -> int:
    """Write the audio of the episode under out/audio, from the cache: approved or not."""
    context = _voice_context(env, root, out, github)
    if context is None:
        return 1
    episode, client, private_repo = context
    jobs = plan_jobs(episode, _languages(env))
    voice_name = _voice_name(env)
    cache = VoiceCache(client, private_repo)
    try:
        entries = cache.load()
        target = Path(env.get("OUT_DIR") or "out") / "audio"
        files = {}
        for job in jobs:
            key = cache_key(job, voice_name)
            data = cache.audio(key) if key in entries else None
            if not data:
                return _error([f"segment '{job.stem}': its audio is missing from the cache"], out)
            files[job.filename] = data
    except (CacheError, GitHubError) as error:
        return _error([str(error)], out)
    target.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (target / name).write_bytes(data)
    out(f"{_plural(len(files), 'audio file')} written from the cache")
    return 0


def video(env: Mapping[str, str], root: Path, out: Out, runner: Runner | None, ffmpeg: str | None,
          probe: Probe | None) -> int:
    episode = _check(env, root, out)
    if episode is None:
        return 1
    out_dir = Path(env.get("OUT_DIR") or "out")
    ffmpeg = ffmpeg or shutil.which("ffmpeg")
    jobs = plan_jobs(episode, _languages(env))
    batches = _batches(env, jobs, out)
    if batches is None:
        return 1
    # "new" as on the review page: generated by this run (the batches of the plan), whatever line says the same
    voice_name = _voice_name(env)
    generated = {cache_key(job, voice_name) for batch in batches for job in batch.jobs}
    new = {job.filename for job in jobs if cache_key(job, voice_name) in generated}
    try:
        result = build_video(episode, out_dir, runner=runner, probe=probe, ffmpeg=ffmpeg, languages=_languages(env),
                             new=new)
    except VideoError as error:
        return _error(error.problems, out)
    minutes, seconds = divmod(round(result.total_seconds), 60)
    _append(env.get("GITHUB_STEP_SUMMARY"),
            f"### Video of {episode.name}\n\nepisode.mp4, {minutes}:{seconds:02d}, {_plural(len(result.clips), 'step')}.\n")
    out(f"episode.mp4 written in {out_dir / 'video'} ({minutes}:{seconds:02d})")
    return 0


def reuse(env: Mapping[str, str], root: Path, out: Out) -> int:
    """What the episode says that an earlier one already said: nothing to generate or approve again."""
    episode = _check(env, root, out)
    if episode is None:
        return 1
    report = reuse_report(root, episode, _languages(env))
    for job, name in report.reused:
        out(f"reused from {name} [{job.track}] {job.text}")
    for french, language, here, before, name in report.translation_mismatches:
        out(f"same French line as in {name}, other '{language}' translation: {french!r}: {here!r} instead of {before!r}")
    out(f"{_plural(len(report.reused), 'voice')} reused, {len(report.new)} new")
    return 0


def main(argv: list[str], env: Mapping[str, str], root: Path | None = None, runner: Runner | None = None,
         chrome: str | None = None, out: Out = print, github: GitHub | None = None,
         sleep: Callable[[float], None] | None = None, clock: Callable[[], float] | None = None,
         ffmpeg: str | None = None, probe: Probe | None = None, dumper: Dumper | None = None,
         decoder: Decoder | None = None) -> int:
    root = root or Path.cwd()
    commands = ("validate", "plan", "frames", "voice", "store", "fetch", "video", "reuse")
    if len(argv) != 1 or argv[0] not in commands:
        out(f"usage: python -m tuto_renderer {'|'.join(commands)}")
        return 2
    if argv[0] == "validate":
        return validate(env, root, out)
    if argv[0] == "reuse":
        return reuse(env, root, out)
    if argv[0] == "plan":
        return plan(env, root, out, github)
    if argv[0] == "voice":
        return voice(env, root, out, github, sleep, clock)
    if argv[0] == "store":
        return store(env, root, out, github, decoder, ffmpeg)
    if argv[0] == "fetch":
        return fetch(env, root, out, github)
    if argv[0] == "video":
        return video(env, root, out, runner, ffmpeg, probe)
    return frames(env, root, out, runner, chrome, dumper)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], os.environ))

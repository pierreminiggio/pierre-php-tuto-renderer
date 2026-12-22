"""Voices of an episode: one voice-generator run per step, all started at once.

Each run publishes its audio as a release of the PRIVATE repository. We download it, then delete the
release and its tag. The private repository name never goes in a message (the logs may be public).
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .episode import Episode
from .github import GitHub, GitHubError
from .narration import segment_stem
from .speech import speak

VOICE_GENERATOR_REPO = "pierreminiggio/voice-generator"
VOICE_GENERATOR_WORKFLOW = "generate.yml"
DEFAULT_REF = "main"
DEFAULT_VOICE = "pierre"
POLL_SECONDS = 30
TIMEOUT_SECONDS = 150 * 60
MAX_POLL_ERRORS = 5


class VoiceError(Exception):
    pass


@dataclass(frozen=True)
class VoiceJob:
    """One spoken segment: a part of a narration line, in one language."""
    step_index: int
    step_id: str
    line: int
    part: int
    lang: str
    stem: str
    text: str

    @property
    def filename(self) -> str:
        return f"step-{self.step_index:02d}-{self.step_id}-l{self.line}s{self.part}.mp3"


@dataclass
class VoiceResult:
    files: dict[str, Path] = field(default_factory=dict)  # segment stem -> audio file
    failed: dict[str, str] = field(default_factory=dict)  # segment stem -> reason
    undeleted: list[str] = field(default_factory=list)  # tags of releases that are still there
    undeleted_runs: list[int] = field(default_factory=list)  # voice-generator runs that are still there

    @property
    def ok(self) -> bool:
        return not self.failed and not self.undeleted and not self.undeleted_runs


def plan_jobs(episode: Episode) -> list[VoiceJob]:
    jobs = []
    for index, step in enumerate(episode.steps, start=1):
        for line, text in enumerate(step.narration, start=1):
            for part, segment in enumerate(speak(text), start=1):
                stem = segment_stem(episode, index, step.id, line, part)
                jobs.append(VoiceJob(index, step.id, line, part, segment.lang, stem, segment.text))
    return jobs


def dispatch_inputs(job: VoiceJob, voice: str = DEFAULT_VOICE) -> dict[str, str]:
    inputs = {
        "voice": voice, "text": job.text, "language": job.lang, "format": "mp3",
        "delivery": "private-release", "output_name": job.stem,
    }
    if job.lang != "fr":  # 0 limits the French accent on the English keywords
        inputs["cfg_weight"] = "0"
    return inputs


def generate_voices(
    episode: Episode,
    github: GitHub,
    private_repo: str,
    out_dir: Path,
    *,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
    voice: str = DEFAULT_VOICE,
    workflow_repo: str = VOICE_GENERATOR_REPO,
    workflow_file: str = VOICE_GENERATOR_WORKFLOW,
    ref: str = DEFAULT_REF,
    poll_seconds: float = POLL_SECONDS,
    timeout_seconds: float = TIMEOUT_SECONDS,
    log: Callable[[str], None] = lambda message: None,
) -> VoiceResult:
    jobs = plan_jobs(episode)
    runs: dict[str, tuple[VoiceJob, int]] = {}
    for job in jobs:
        try:
            run_id = github.dispatch(workflow_repo, workflow_file, ref, dispatch_inputs(job, voice))
        except GitHubError as error:
            started = [run for _, run in runs.values()]
            for started_id in started:
                _cancel(github, workflow_repo, started_id)
            note = (f"; the runs already started ({', '.join(map(str, started))}) were cancelled, delete them by hand"
                    if started else "")
            raise VoiceError(f"step {job.step_index} ({job.step_id}), {job.stem}: {error}{note}") from error
        runs[job.stem] = (job, run_id)
        log(f"{job.stem}: voice run {run_id} started")

    audio_dir = out_dir / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    result = VoiceResult()
    pending = dict(runs)
    poll_errors = {step_id: 0 for step_id in runs}
    started = clock()
    while pending:
        for step_id, (job, run_id) in list(pending.items()):
            try:
                status, conclusion = github.run_state(workflow_repo, run_id)
            except GitHubError as error:  # a hiccup of the API is not a failed run
                poll_errors[step_id] += 1
                if poll_errors[step_id] >= MAX_POLL_ERRORS:
                    del pending[step_id]
                    result.failed[step_id] = f"cannot read the run state: {error}"
                    _cancel(github, workflow_repo, run_id)
                    result.undeleted_runs.append(run_id)
                continue
            poll_errors[step_id] = 0
            if status != "completed":
                continue
            del pending[step_id]
            if conclusion == "success":
                _collect(github, private_repo, job, run_id, audio_dir, result)
            else:
                result.failed[step_id] = f"the voice-generator run ended with '{conclusion}'"
            # finished, successful or not: its inputs (the narration) are public, so the run goes away
            try:
                github.delete_run(workflow_repo, run_id)
            except GitHubError:
                result.undeleted_runs.append(run_id)
            log(f"{job.stem}: " + ("audio downloaded" if step_id in result.files else "failed"))
        if not pending:
            break
        if clock() - started >= timeout_seconds:
            for step_id, (_, run_id) in pending.items():
                result.failed[step_id] = "timed out waiting for the voice-generator run"
                _cancel(github, workflow_repo, run_id)  # a running run cannot be deleted: it is reported
                result.undeleted_runs.append(run_id)
            break
        sleep(poll_seconds)

    _write_manifest(episode, jobs, result, audio_dir)
    return result


def generate_segment(
    job: VoiceJob,
    github: GitHub,
    private_repo: str,
    *,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
    voice: str = DEFAULT_VOICE,
    workflow_repo: str = VOICE_GENERATOR_REPO,
    workflow_file: str = VOICE_GENERATOR_WORKFLOW,
    ref: str = DEFAULT_REF,
    poll_seconds: float = POLL_SECONDS,
    timeout_seconds: float = TIMEOUT_SECONDS,
    log: Callable[[str], None] = lambda message: None,
) -> int:
    """One voice-generator run for one segment (one job of the workflow, so that it can be re-run alone).

    The audio stays in the private release until collect_audio picks it up. The run itself is deleted
    as soon as it has finished, success or not. Returns the run id; raises VoiceError.
    """
    try:
        run_id = github.dispatch(workflow_repo, workflow_file, ref, dispatch_inputs(job, voice))
    except GitHubError as error:
        raise VoiceError(f"{job.stem}: {error}") from error
    log(f"{job.stem}: voice run {run_id} started")

    started, errors = clock(), 0
    while True:
        try:
            status, conclusion = github.run_state(workflow_repo, run_id)
            errors = 0
        except GitHubError as error:  # a hiccup of the API is not a failed run
            errors += 1
            if errors >= MAX_POLL_ERRORS:
                _cancel(github, workflow_repo, run_id)
                raise VoiceError(f"{job.stem}: cannot read the run state ({error}); run {run_id} was cancelled, "
                                 "delete it by hand") from error
            status, conclusion = "in_progress", None
        if status == "completed":
            break
        if clock() - started >= timeout_seconds:
            _cancel(github, workflow_repo, run_id)
            raise VoiceError(f"{job.stem}: timed out waiting for the voice-generator run {run_id} (cancelled, "
                             "delete it by hand)")
        sleep(poll_seconds)

    problem = None
    if conclusion != "success":
        problem = f"{job.stem}: the voice-generator run ended with '{conclusion}' (the end of its log is above)"
        try:  # the run is deleted just below: this is the only time its log can be read
            for line in github.failed_job_log(workflow_repo, run_id):
                log(f"  voice-generator log | {line}")
        except GitHubError as error:
            log(f"  voice-generator log | not readable: {error}")
    else:
        tag = f"voice-{job.stem}-{run_id}"
        try:
            if github.release_by_tag(private_repo, tag) is None:
                problem = f"{job.stem}: release {tag} not found in the private repository"
        except GitHubError as error:
            problem = f"{job.stem}: {error}"
    try:  # finished, successful or not: its inputs (the narration) are public, so the run goes away
        github.delete_run(workflow_repo, run_id)
    except GitHubError:
        problem = (problem or f"{job.stem}: audio generated") + f"; run {run_id} of voice-generator could not be " \
            "deleted: delete it by hand"
    if problem:
        raise VoiceError(problem)
    log(f"{job.stem}: audio ready")
    return run_id


def collect_audio(episode: Episode, github: GitHub, private_repo: str, out_dir: Path,
                  log: Callable[[str], None] = lambda message: None) -> VoiceResult:
    """Download the audio of every segment from the private repository, then delete the releases.

    If a segment was generated several times (a re-run), the latest release is used and all are deleted.
    """
    jobs = plan_jobs(episode)
    audio_dir = out_dir / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    result = VoiceResult()
    try:
        releases = github.list_releases(private_repo)
    except GitHubError as error:
        raise VoiceError(f"cannot list the releases of the private repository: {error}") from error
    for job in jobs:
        pattern = re.compile(rf"voice-{re.escape(job.stem)}-(\d+)")
        found = sorted(((int(m.group(1)), r) for r in releases
                        if (m := pattern.fullmatch(r.get("tag_name") or ""))), key=lambda item: item[0])
        if not found:
            result.failed[job.stem] = "no audio found in the private repository: re-run the voice job of this segment"
            continue
        _, release = found[-1]
        asset_name = f"{job.stem}.mp3"
        asset = next((a for a in release.get("assets", []) if a.get("name") == asset_name), None)
        if asset is None:
            result.failed[job.stem] = f"audio file {asset_name} not found in the release {release['tag_name']}"
            continue
        try:
            data = github.download_asset(private_repo, asset["id"])
        except GitHubError as error:
            result.failed[job.stem] = str(error)
            continue
        if not data:
            result.failed[job.stem] = f"audio file {asset_name} is empty"
            continue
        target = audio_dir / job.filename
        target.write_bytes(data)
        result.files[job.stem] = target
        log(f"{job.stem}: audio downloaded")
        for _, old in found:
            try:  # the audio of the private release must not stay there once it is downloaded
                github.delete_release(private_repo, old["id"])
                github.delete_tag(private_repo, old["tag_name"])
            except GitHubError:
                result.undeleted.append(old["tag_name"])
    _write_manifest(episode, jobs, result, audio_dir)
    return result


def _cancel(github: GitHub, repo: str, run_id: int) -> None:
    try:
        github.cancel_run(repo, run_id)
    except GitHubError:
        pass  # best effort: the run is reported anyway


def _collect(github: GitHub, private_repo: str, job: VoiceJob, run_id: int, audio_dir: Path, result: VoiceResult) -> None:
    tag = f"voice-{job.stem}-{run_id}"
    asset_name = f"{job.stem}.mp3"
    try:
        release = github.release_by_tag(private_repo, tag)
        if release is None:
            result.failed[job.stem] = f"release {tag} not found in the private repository"
            return
        asset = next((a for a in release.get("assets", []) if a.get("name") == asset_name), None)
        if asset is None:
            result.failed[job.stem] = f"audio file {asset_name} not found in the release {tag}"
            return
        data = github.download_asset(private_repo, asset["id"])
    except GitHubError as error:
        result.failed[job.stem] = str(error)
        return
    if not data:
        result.failed[job.stem] = f"audio file {asset_name} is empty"
        return
    target = audio_dir / job.filename
    target.write_bytes(data)
    result.files[job.stem] = target
    try:  # the audio of the private release must not stay there once it is downloaded
        github.delete_release(private_repo, release["id"])
        github.delete_tag(private_repo, tag)
    except GitHubError:
        result.undeleted.append(tag)


def _write_manifest(episode: Episode, jobs: list[VoiceJob], result: VoiceResult, audio_dir: Path) -> None:
    segments = [
        {"id": job.step_id, "line": job.line, "part": job.part, "lang": job.lang,
         "file": result.files[job.stem].name, "bytes": result.files[job.stem].stat().st_size}
        for job in jobs if job.stem in result.files
    ]
    (audio_dir / "manifest.json").write_text(
        json.dumps({"episode": episode.name, "segments": segments}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )

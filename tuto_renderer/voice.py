"""Voices of an episode: one voice-generator run per step, all started at once.

Each run publishes its audio as a release of the PRIVATE repository. We download it, then delete the
release and its tag. The private repository name never goes in a message (the logs may be public).
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .episode import Episode
from .github import GitHub, GitHubError
from .narration import audio_stem, spoken_text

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
    step_index: int
    step_id: str
    stem: str
    text: str


@dataclass
class VoiceResult:
    files: dict[str, Path] = field(default_factory=dict)  # step id -> audio file
    failed: dict[str, str] = field(default_factory=dict)  # step id -> reason
    undeleted: list[str] = field(default_factory=list)  # tags of releases that are still there
    undeleted_runs: list[int] = field(default_factory=list)  # voice-generator runs that are still there

    @property
    def ok(self) -> bool:
        return not self.failed and not self.undeleted and not self.undeleted_runs


def plan_jobs(episode: Episode) -> list[VoiceJob]:
    return [
        VoiceJob(index, step.id, audio_stem(episode, index, step.id), spoken_text(step.narration))
        for index, step in enumerate(episode.steps, start=1)
    ]


def dispatch_inputs(job: VoiceJob, voice: str = DEFAULT_VOICE, language: str = "fr") -> dict[str, str]:
    return {
        "voice": voice, "text": job.text, "language": language, "format": "mp3",
        "delivery": "private-release", "output_name": job.stem,
    }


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
            raise VoiceError(f"step {job.step_index} ({job.step_id}): {error}{note}") from error
        runs[job.step_id] = (job, run_id)
        log(f"step {job.step_index} ({job.step_id}): voice run {run_id} started")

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
            log(f"step {job.step_index} ({job.step_id}): " + ("audio downloaded" if step_id in result.files else "failed"))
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
            result.failed[job.step_id] = f"release {tag} not found in the private repository"
            return
        asset = next((a for a in release.get("assets", []) if a.get("name") == asset_name), None)
        if asset is None:
            result.failed[job.step_id] = f"audio file {asset_name} not found in the release {tag}"
            return
        data = github.download_asset(private_repo, asset["id"])
    except GitHubError as error:
        result.failed[job.step_id] = str(error)
        return
    if not data:
        result.failed[job.step_id] = f"audio file {asset_name} is empty"
        return
    target = audio_dir / f"step-{job.step_index:02d}-{job.step_id}.mp3"
    target.write_bytes(data)
    result.files[job.step_id] = target
    try:  # the audio of the private release must not stay there once it is downloaded
        github.delete_release(private_repo, release["id"])
        github.delete_tag(private_repo, tag)
    except GitHubError:
        result.undeleted.append(tag)


def _write_manifest(episode: Episode, jobs: list[VoiceJob], result: VoiceResult, audio_dir: Path) -> None:
    steps = [
        {"id": job.step_id, "file": result.files[job.step_id].name, "bytes": result.files[job.step_id].stat().st_size}
        for job in jobs if job.step_id in result.files
    ]
    (audio_dir / "manifest.json").write_text(
        json.dumps({"episode": episode.name, "steps": steps}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )

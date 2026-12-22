import json
from pathlib import Path

import pytest

from tuto_renderer.episode import Episode, Step
from tuto_renderer.github import GitHubError
from tuto_renderer.voice import VoiceError, dispatch_inputs, generate_voices, plan_jobs

PRIVATE = "owner/private-repo"
I, R, E = "8-01-intro-l1s1", "8-02-run-l1s1", "8-03-end-l1s1"


def episode() -> Episode:
    steps = (
        Step("intro", ["J'ouvre un éditeur de code."], None, None, None),
        Step("run", ["Si j'exécute, on voit le message."], None, None, None),
        Step("end", ["Voilà."], None, None, None),
    )
    return Episode(number=8, slug="conditions", title="t", title_file="t.txt", steps=steps)


class Clock:
    def __init__(self):
        self.now = 0.0
        self.sleeps: list[float] = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


class FakeGitHub:
    def __init__(self, states=None, missing_release=(), missing_asset=(), fail_dispatch=None, fail_delete=False,
                 fail_delete_run=False):
        self.calls: list[tuple] = []
        self.dispatched: dict[int, str] = {}
        self.inputs: dict[str, dict] = {}
        self.states = states or {}
        self.missing_release, self.missing_asset = set(missing_release), set(missing_asset)
        self.fail_dispatch, self.fail_delete, self.fail_delete_run = fail_dispatch, fail_delete, fail_delete_run

    def dispatch(self, repo, workflow, ref, inputs):
        stem = inputs["output_name"]
        self.calls.append(("dispatch", stem, repo, workflow, ref))
        if stem == self.fail_dispatch:
            raise GitHubError("dispatch failed: HTTP 401")
        run_id = 1000 + len(self.dispatched)
        self.dispatched[run_id] = stem
        self.inputs[stem] = inputs
        return run_id

    def run_state(self, repo, run_id):
        self.calls.append(("state", run_id))
        script = self.states.get(self.dispatched[run_id], [("completed", "success")])
        return script.pop(0) if len(script) > 1 else script[0]

    def release_by_tag(self, repo, tag):
        self.calls.append(("release", repo, tag))
        stem = tag.removeprefix("voice-").rsplit("-", 1)[0]
        if stem in self.missing_release:
            return None
        assets = [] if stem in self.missing_asset else [{"id": 50, "name": f"{stem}.mp3"}, {"id": 51, "name": "other.txt"}]
        return {"id": 9, "assets": assets, "stem": stem}

    def download_asset(self, repo, asset_id):
        self.calls.append(("download", repo, asset_id))
        return b"AUDIO"

    def delete_release(self, repo, release_id):
        self.calls.append(("delete_release", repo, release_id))
        if self.fail_delete:
            raise GitHubError("delete failed: HTTP 403")

    def delete_tag(self, repo, tag):
        self.calls.append(("delete_tag", repo, tag))

    def delete_run(self, repo, run_id):
        self.calls.append(("delete_run", repo, run_id))
        if self.fail_delete_run:
            raise GitHubError("delete failed: HTTP 403")

    log_lines = ["Traceback (most recent call last):", "RuntimeError: boom"]

    def failed_job_log(self, repo, run_id, lines=25):
        self.calls.append(("log", run_id))
        return list(self.log_lines)

    def cancel_run(self, repo, run_id):
        self.calls.append(("cancel_run", repo, run_id))


def run(github, tmp_path, clock=None, **options):
    clock = clock or Clock()
    return generate_voices(episode(), github, PRIVATE, tmp_path / "out", sleep=clock.sleep, clock=clock, **options)


class TestPlan:
    def test_one_job_per_step(self):
        jobs = plan_jobs(episode())
        assert [(j.step_index, j.step_id, j.stem) for j in jobs] == [
            (1, "intro", "8-01-intro-l1s1"), (2, "run", "8-02-run-l1s1"), (3, "end", "8-03-end-l1s1"),
        ]
        assert jobs[0].text == "J'ouvre un éditeur de code."

    def test_dispatch_inputs_of_voice_generator(self):
        job = plan_jobs(episode())[0]
        assert dispatch_inputs(job, voice="pierre") == {
            "voice": "pierre", "text": job.text, "language": "fr", "format": "mp3",
            "delivery": "private-release", "output_name": "8-01-intro-l1s1",
        }

    def test_a_line_is_cut_into_one_job_per_segment_and_language(self):
        steps = (Step("cond", ["Je mets \"if\" puis \"$age >= 18\"", "Et voilà."], None, None, None),)
        jobs = plan_jobs(Episode(number=8, slug="conditions", title="t", title_file="t.txt", steps=steps))
        assert [(j.line, j.part, j.lang, j.text) for j in jobs] == [
            (1, 1, "fr", "Je mets"), (1, 2, "en", "if"), (1, 3, "fr", "puis dollar age supérieur ou égal 18."),
            (2, 1, "fr", "Et voilà."),
        ]
        assert [j.stem for j in jobs][:2] == ["8-01-cond-l1s1", "8-01-cond-l1s2"]
        assert jobs[1].filename == "step-01-cond-l1s2.mp3"

    def test_english_segments_are_dispatched_in_english_with_no_accent_transfer(self):
        steps = (Step("cond", ["Je mets \"if\" ici"], None, None, None),)
        jobs = plan_jobs(Episode(number=8, slug="conditions", title="t", title_file="t.txt", steps=steps))
        assert dispatch_inputs(jobs[1])["language"] == "en" and dispatch_inputs(jobs[1])["cfg_weight"] == "0"
        assert dispatch_inputs(jobs[0])["language"] == "fr" and "cfg_weight" not in dispatch_inputs(jobs[0])


class TestGenerate:
    def test_all_runs_are_dispatched_before_any_is_polled(self, tmp_path):
        github = FakeGitHub()
        run(github, tmp_path)
        kinds = [call[0] for call in github.calls]
        assert kinds[:3] == ["dispatch"] * 3
        assert kinds.index("state") > 2

    def test_dispatch_targets_the_voice_generator_workflow(self, tmp_path):
        github = FakeGitHub()
        run(github, tmp_path)
        assert github.calls[0] == ("dispatch", "8-01-intro-l1s1", "pierreminiggio/voice-generator", "generate.yml", "main")

    def test_audio_files_are_downloaded_by_step(self, tmp_path):
        result = run(FakeGitHub(), tmp_path)
        audio = tmp_path / "out" / "audio"
        assert sorted(p.name for p in audio.glob("*.mp3")) == ["step-01-intro-l1s1.mp3", "step-02-run-l1s1.mp3", "step-03-end-l1s1.mp3"]
        assert (audio / "step-01-intro-l1s1.mp3").read_bytes() == b"AUDIO"
        assert result.ok and set(result.files) == {I, R, E}

    def test_the_release_is_found_by_the_tag_of_voice_generator(self, tmp_path):
        github = FakeGitHub()
        run(github, tmp_path)
        assert ("release", PRIVATE, "voice-8-01-intro-l1s1-1000") in github.calls
        assert ("download", PRIVATE, 50) in github.calls

    def test_release_and_tag_are_deleted_after_the_download(self, tmp_path):
        github = FakeGitHub()
        run(github, tmp_path)
        names = [call[0] for call in github.calls if call[0] in ("download", "delete_release", "delete_tag")]
        assert names == ["download", "delete_release", "delete_tag"] * 3
        assert ("delete_tag", PRIVATE, "voice-8-01-intro-l1s1-1000") in github.calls

    def test_manifest(self, tmp_path):
        run(FakeGitHub(), tmp_path)
        manifest = json.loads((tmp_path / "out" / "audio" / "manifest.json").read_text(encoding="utf-8"))
        assert manifest["episode"] == "8-conditions"
        assert [s["id"] for s in manifest["segments"]] == ["intro", "run", "end"]
        assert manifest["segments"][0] == {"id": "intro", "line": 1, "part": 1, "lang": "fr",
                                           "file": "step-01-intro-l1s1.mp3", "bytes": 5}

    def test_waits_between_polls_until_the_runs_finish(self, tmp_path):
        clock = Clock()
        github = FakeGitHub(states={"8-02-run-l1s1": [("queued", None), ("in_progress", None), ("completed", "success")]})
        result = run(github, tmp_path, clock=clock, poll_seconds=30)
        assert result.ok
        assert clock.sleeps == [30, 30]

    def test_a_failed_run_is_reported_and_the_others_still_downloaded(self, tmp_path):
        github = FakeGitHub(states={"8-02-run-l1s1": [("completed", "failure")]})
        result = run(github, tmp_path)
        assert not result.ok
        assert result.failed == {R: "the voice-generator run ended with 'failure'"}
        assert set(result.files) == {I, E}
        assert not any(call[0] == "release" and "8-02-run-l1s1" in call[2] for call in github.calls)

    def test_timeout(self, tmp_path):
        github = FakeGitHub(states={"8-03-end-l1s1": [("in_progress", None)]})
        result = run(github, tmp_path, poll_seconds=30, timeout_seconds=100)
        assert result.failed == {E: "timed out waiting for the voice-generator run"}
        assert set(result.files) == {I, R}

    def test_missing_release_and_missing_asset(self, tmp_path):
        github = FakeGitHub(missing_release={"8-01-intro-l1s1"}, missing_asset={"8-02-run-l1s1"})
        result = run(github, tmp_path)
        assert "release" in result.failed[I]
        assert "8-02-run-l1s1.mp3" in result.failed[R]
        assert set(result.files) == {E}

    def test_a_release_that_cannot_be_deleted_is_reported(self, tmp_path):
        result = run(FakeGitHub(fail_delete=True), tmp_path)
        assert not result.ok
        assert len(result.undeleted) == 3
        assert result.undeleted[0] == "voice-8-01-intro-l1s1-1000"
        assert set(result.files) == {I, R, E}

    def test_a_failing_dispatch_stops_everything(self, tmp_path):
        github = FakeGitHub(fail_dispatch="8-02-run-l1s1")
        with pytest.raises(VoiceError, match="step 2"):
            run(github, tmp_path)
        assert [c[1] for c in github.calls if c[0] == "dispatch"] == ["8-01-intro-l1s1", "8-02-run-l1s1"]

    def test_custom_voice_and_ref(self, tmp_path):
        github = FakeGitHub()
        run(github, tmp_path, voice="marie", ref="dev")
        assert github.inputs["8-01-intro-l1s1"]["voice"] == "marie"
        assert github.calls[0][4] == "dev"


VOICE_REPO = "pierreminiggio/voice-generator"


class TestRunCleanup:
    """A voice-generator run shows the narration in its public inputs: it is deleted once it has finished."""

    def test_every_run_is_deleted_after_success(self, tmp_path):
        github = FakeGitHub()
        result = run(github, tmp_path)
        for run_id in (1000, 1001, 1002):
            assert ("delete_run", VOICE_REPO, run_id) in github.calls
        assert result.ok and result.undeleted_runs == []

    def test_the_run_is_deleted_after_its_release(self, tmp_path):
        github = FakeGitHub()
        run(github, tmp_path)
        assert github.calls.index(("delete_tag", PRIVATE, "voice-8-01-intro-l1s1-1000")) < github.calls.index(
            ("delete_run", VOICE_REPO, 1000))

    def test_a_failed_run_is_deleted_too(self, tmp_path):
        github = FakeGitHub(states={"8-02-run-l1s1": [("completed", "failure")]})
        result = run(github, tmp_path)
        assert ("delete_run", VOICE_REPO, 1001) in github.calls
        assert not result.ok and result.undeleted_runs == []

    def test_the_run_is_deleted_even_when_its_release_is_missing(self, tmp_path):
        github = FakeGitHub(missing_release={"8-01-intro-l1s1"})
        run(github, tmp_path)
        assert ("delete_run", VOICE_REPO, 1000) in github.calls

    def test_a_run_that_cannot_be_deleted_is_reported(self, tmp_path):
        result = run(FakeGitHub(fail_delete_run=True), tmp_path)
        assert not result.ok
        assert result.undeleted_runs == [1000, 1001, 1002]
        assert set(result.files) == {I, R, E}

    def test_runs_that_time_out_are_cancelled_and_reported(self, tmp_path):
        github = FakeGitHub(states={"8-03-end-l1s1": [("in_progress", None)]})
        result = run(github, tmp_path, poll_seconds=30, timeout_seconds=100)
        assert ("cancel_run", VOICE_REPO, 1002) in github.calls
        assert ("delete_run", VOICE_REPO, 1002) not in github.calls
        assert result.undeleted_runs == [1002]

    def test_a_failing_dispatch_cancels_the_runs_already_started(self, tmp_path):
        github = FakeGitHub(fail_dispatch="8-02-run-l1s1")
        with pytest.raises(VoiceError, match="1000"):
            run(github, tmp_path)
        assert ("cancel_run", VOICE_REPO, 1000) in github.calls

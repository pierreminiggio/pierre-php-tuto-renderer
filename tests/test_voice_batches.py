"""One voice job per batch of segments (re-runnable alone), then one job that collects the audio."""
import json

import pytest

from tests.test_voice import PRIVATE, Clock, E, FakeGitHub, I, R, episode
from tuto_renderer.github import GitHubError
from tuto_renderer.voice import VoiceError, collect_generated, delete_releases, generate_batch, plan_batches, plan_jobs

B1, B2 = "8-conditions-r77-batch-01", "8-conditions-r77-batch-02"
WORKFLOW_REPO = "pierreminiggio/voice-generator"


class Fake(FakeGitHub):
    """FakeGitHub plus a private repository that keeps its releases, with the report of the batch."""

    def __init__(self, existing=(), failing=(), no_report=False, **kwargs):
        super().__init__(**kwargs)
        self.releases: dict[str, dict] = {}
        self.files: dict[int, bytes] = {}
        self.failing, self.no_report = set(failing), no_report
        self.tags_deleted: list[str] = []
        self.branches: dict[str, dict[str, bytes]] = {}
        self.commits: list[tuple[str, str]] = []
        for batch, run, stems in existing:
            self.add_release(batch, run, stems)

    def add_release(self, batch, run, stems, failed=()):
        tag = f"voice-{batch}-{run}"
        assets = []
        for number, stem in enumerate(stems):
            asset_id = run * 100 + number
            self.files[asset_id] = f"audio-{stem}-{run}".encode()
            assets.append({"id": asset_id, "name": f"{stem}.mp3"})
        report = {"succeeded": [], "failed": [{"item": n, "errors": errors} for n, errors in failed]}
        if not self.no_report:
            self.files[run * 100 + 99] = json.dumps(report).encode()
            assets.append({"id": run * 100 + 99, "name": "report.json"})
        self.releases[tag] = {"id": run, "tag_name": tag, "assets": assets}

    def dispatch(self, repo, workflow, ref, inputs):
        run_id = super().dispatch(repo, workflow, ref, inputs)
        batch = inputs["output_name"]
        items = json.loads(inputs["items"])
        stems = [item["output_name"] for item in items if item["output_name"] not in self.failing]
        failed = [(n, ["synthesis failed (exit code 1)", "RuntimeError: boom"])
                  for n, item in enumerate(items, start=1) if item["output_name"] in self.failing]
        if batch not in self.missing_release:
            self.add_release(batch, run_id, stems, failed)
        return run_id

    def release_by_tag(self, repo, tag):
        self.calls.append(("release", repo, tag))
        return self.releases.get(tag)

    def get_file(self, repo, path, branch):
        return self.branches.get(branch, {}).get(path)

    def commit_files(self, repo, branch, files, message):
        self.branches.setdefault(branch, {}).update(files)
        self.commits.append((branch, message))
        return "sha"

    def list_releases(self, repo, max_pages=10):
        return list(self.releases.values())

    def download_asset(self, repo, asset_id):
        self.calls.append(("download", repo, asset_id))
        return self.files.get(asset_id, b"AUDIO")

    def delete_release(self, repo, release_id):
        super().delete_release(repo, release_id)
        if not self.fail_delete:
            self.releases = {t: r for t, r in self.releases.items() if r["id"] != release_id}

    def delete_tag(self, repo, tag):
        super().delete_tag(repo, tag)
        self.tags_deleted.append(tag)


def batches(size=2):
    return plan_batches(plan_jobs(episode()), "8-conditions", "77", size=size)


def batch(name=B1, size=2):
    return next(b for b in batches(size) if b.name == name)


def generate(github, clock=None, name=B1, **options):
    clock = clock or Clock()
    return generate_batch(batch(name), github, PRIVATE, sleep=clock.sleep, clock=clock, **options)


class TestGenerateBatch:
    def test_one_run_of_the_batch_workflow_is_started_for_the_whole_batch_and_deleted_at_the_end(self):
        github = Fake()
        run_id = generate(github)
        assert [c for c in github.calls if c[0] == "dispatch"] == [("dispatch", B1, WORKFLOW_REPO,
                                                                    "generate-batch.yml", "main")]
        assert [i["output_name"] for i in json.loads(github.inputs[B1]["items"])] == [I, R]
        assert ("delete_run", WORKFLOW_REPO, run_id) in github.calls

    def test_the_audio_stays_in_the_private_release_for_the_collect_job(self):
        github = Fake()
        run_id = generate(github)
        assert f"voice-{B1}-{run_id}" in github.releases
        assert not [c for c in github.calls if c[0] in ("delete_release", "delete_tag")]

    def test_it_says_how_many_audio_files_are_ready(self):
        lines = []
        generate(Fake(), log=lines.append)
        assert "2/2 audio ready" in " ".join(lines)

    def test_it_waits_for_the_run(self):
        github = Fake(states={B1: [("queued", None), ("in_progress", None), ("completed", "success")]})
        clock = Clock()
        generate(github, clock)
        assert len(clock.sleeps) == 2

    def test_a_failed_run_fails_the_job_and_is_deleted(self):
        github = Fake(states={B1: [("completed", "failure")]})
        with pytest.raises(VoiceError, match=f"{B1}.*'failure'"):
            generate(github)
        assert any(c[0] == "delete_run" for c in github.calls)

    def test_the_end_of_the_log_of_a_failed_run_is_printed_before_the_run_is_deleted(self):
        github = Fake(states={B1: [("completed", "failure")]})
        lines = []
        with pytest.raises(VoiceError):
            generate(github, log=lines.append)
        assert "  voice-generator log | RuntimeError: boom" in lines
        assert [c[0] for c in github.calls].index("log") < [c[0] for c in github.calls].index("delete_run")

    def test_an_unreadable_log_does_not_hide_the_failure(self):
        github = Fake(states={B1: [("completed", "failure")]})

        def boom(repo, run_id, lines=25):
            raise GitHubError("HTTP 403")

        github.failed_job_log = boom
        lines = []
        with pytest.raises(VoiceError, match="'failure'"):
            generate(github, log=lines.append)
        assert any("not readable" in line for line in lines)

    def test_a_failed_item_is_shown_with_its_errors_and_fails_the_job(self):
        github = Fake(failing=[R])
        lines = []
        with pytest.raises(VoiceError, match=rf"1 of 2.*{R}"):
            generate(github, log=lines.append)
        assert f"  {R}: synthesis failed (exit code 1)" in lines
        assert f"  {R}: RuntimeError: boom" in lines
        assert any(f"{I}" in line and "ready" in line for line in lines)

    def test_the_good_audio_of_a_partly_failed_batch_stays_for_the_collect_job(self):
        github = Fake(failing=[R])
        with pytest.raises(VoiceError):
            generate(github)
        assert len(github.releases) == 1
        assert not [c for c in github.calls if c[0] == "delete_release"]
        assert ("delete_run", WORKFLOW_REPO, 1000) in github.calls

    def test_when_every_item_fails_the_report_of_the_release_is_still_printed(self):
        github = Fake(failing=[I, R], states={B1: [("completed", "failure")]})
        lines = []
        with pytest.raises(VoiceError, match="'failure'"):
            generate(github, log=lines.append)
        assert f"  {I}: RuntimeError: boom" in lines and f"  {R}: RuntimeError: boom" in lines

    def test_without_a_report_an_item_missing_from_the_release_still_fails(self):
        github = Fake(failing=[R], no_report=True)
        lines = []
        with pytest.raises(VoiceError, match=R):
            generate(github, log=lines.append)
        assert any("report.json" in line for line in lines)

    def test_an_unreadable_report_falls_back_to_the_files_of_the_release(self):
        github = Fake(failing=[R])
        original = github.download_asset

        def flaky(repo, asset_id):
            if asset_id % 100 == 99:
                raise GitHubError("HTTP 502")
            return original(repo, asset_id)

        github.download_asset = flaky
        lines = []
        with pytest.raises(VoiceError, match=R):
            generate(github, log=lines.append)
        assert any("report.json" in line and "not readable" in line for line in lines)

    def test_a_missing_release_fails_the_job(self):
        github = Fake(missing_release=[B1])
        with pytest.raises(VoiceError, match="release .* not found"):
            generate(github)
        assert any(c[0] == "delete_run" for c in github.calls)

    def test_a_dispatch_error_fails_the_job(self):
        with pytest.raises(VoiceError, match=B1):
            generate(Fake(fail_dispatch=B1))

    def test_a_run_that_cannot_be_deleted_is_reported(self):
        with pytest.raises(VoiceError, match=r"run 1000 .*could not be deleted"):
            generate(Fake(fail_delete_run=True))

    def test_a_timeout_cancels_the_run(self):
        github = Fake(states={B1: [("in_progress", None)]})
        with pytest.raises(VoiceError, match="timed out"):
            generate(github, timeout_seconds=100, poll_seconds=30)
        assert ("cancel_run", WORKFLOW_REPO, 1000) in github.calls

    def test_the_run_state_is_retried_after_an_api_hiccup(self):
        github = Fake()
        original = github.run_state
        calls = []

        def flaky(repo, run_id):
            calls.append(1)
            if len(calls) == 1:
                raise GitHubError("HTTP 502")
            return original(repo, run_id)

        github.run_state = flaky
        generate(github)
        assert len(calls) == 2

    def test_a_custom_voice_and_ref(self):
        github = Fake()
        generate(github, voice="paul", ref="dev")
        assert github.inputs[B1]["voice"] == "paul"
        assert ("dispatch", B1, WORKFLOW_REPO, "generate-batch.yml", "dev") in github.calls


class TestCollectGenerated:
    def collect(self, github, size=2, **options):
        return collect_generated(batches(size), github, PRIVATE, "8-conditions", **options)

    def two_batches(self):
        return [(B1, 2000, [I, R]), (B2, 2100, [E])]

    def test_the_audio_of_every_segment_is_read_from_its_batch(self):
        github = Fake(existing=self.two_batches())
        result = self.collect(github)
        assert result.ok and result.audio == {I: b"audio-8-01-intro-l1s1-2000", R: b"audio-8-02-run-l1s1-2000",
                                              E: b"audio-8-03-end-l1s1-2100"}
        assert github.releases  # nothing is deleted yet: the audio is not safe anywhere else

    def test_the_latest_release_of_a_batch_wins(self):
        github = Fake(existing=[(B1, 2000, [I, R]), (B1, 2500, [I, R]), (B2, 2100, [E])])
        assert self.collect(github).audio[I] == b"audio-8-01-intro-l1s1-2500"

    def test_a_segment_missing_from_the_latest_release_is_taken_from_an_older_one(self):
        github = Fake(existing=[(B1, 2000, [I, R]), (B1, 2500, [I]), (B2, 2100, [E])])
        audio = self.collect(github).audio
        assert audio[I] == b"audio-8-01-intro-l1s1-2500" and audio[R] == b"audio-8-02-run-l1s1-2000"

    def test_a_segment_without_audio_is_reported_with_the_batch_to_re_run(self):
        result = self.collect(Fake(existing=[(B1, 2000, [I]), (B2, 2100, [E])]))
        assert not result.ok and list(result.failed) == [R]
        assert "re-run" in result.failed[R] and B1 in result.failed[R] and I in result.audio

    def test_a_batch_without_any_release_fails_all_its_segments(self):
        result = self.collect(Fake(existing=[(B2, 2100, [E])]))
        assert list(result.failed) == [I, R] and all(B1 in reason for reason in result.failed.values())

    def test_a_download_error_fails_the_segment(self):
        github = Fake(existing=self.two_batches())
        original = github.download_asset

        def boom(repo, asset_id):
            if asset_id == 200001:
                raise GitHubError("HTTP 500")
            return original(repo, asset_id)

        github.download_asset = boom
        assert list(self.collect(github).failed) == [R]

    def test_the_releases_of_this_run_and_the_stale_ones_of_this_episode_are_listed_for_deletion(self):
        github = Fake(existing=self.two_batches() + [("8-conditions-r12-batch-01", 3000, [I]),
                                                    ("9-x-r12-batch-01", 3100, [I]),
                                                    ("8-conditions-r770-batch-01", 3200, [I])])
        tags = {r["tag_name"] for r in self.collect(github).releases}
        assert tags == {f"voice-{B1}-2000", f"voice-{B2}-2100", "voice-8-conditions-r12-batch-01-3000",
                        "voice-8-conditions-r770-batch-01-3200"}

    def test_a_listing_error_is_a_voice_error(self):
        github = Fake()

        def boom(repo, max_pages=10):
            raise GitHubError("HTTP 403")

        github.list_releases = boom
        with pytest.raises(VoiceError, match="list"):
            self.collect(github)


class TestDeleteReleases:
    def test_releases_and_tags_are_deleted(self):
        github = Fake(existing=[(B1, 2000, [I, R])])
        assert delete_releases(github, PRIVATE, list(github.releases.values())) == []
        assert github.releases == {} and github.tags_deleted == [f"voice-{B1}-2000"]

    def test_the_tags_that_could_not_be_deleted_are_returned(self):
        github = Fake(existing=[(B1, 2000, [I, R])], fail_delete=True)
        assert delete_releases(github, PRIVATE, list(github.releases.values())) == [f"voice-{B1}-2000"]

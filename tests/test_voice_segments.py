"""One voice job per segment (re-runnable alone), then one job that collects the audio."""
import json

import pytest

from tests.test_voice import PRIVATE, Clock, FakeGitHub, I, R, episode
from tuto_renderer.github import GitHubError
from tuto_renderer.voice import VoiceError, collect_audio, generate_segment, plan_jobs


class Fake(FakeGitHub):
    """FakeGitHub plus a private repository that keeps its releases."""

    def __init__(self, existing=(), **kwargs):
        super().__init__(**kwargs)
        self.releases = {f"voice-{stem}-{run}": {"id": run, "tag_name": f"voice-{stem}-{run}",
                                                 "assets": [{"id": run + 1, "name": f"{stem}.mp3"}]}
                         for stem, run in existing}
        self.tags_deleted: list[str] = []
        self.audio: dict[int, bytes] = {run + 1: f"audio-{stem}-{run}".encode() for stem, run in existing}

    def dispatch(self, repo, workflow, ref, inputs):
        run_id = super().dispatch(repo, workflow, ref, inputs)
        stem = inputs["output_name"]
        if stem not in self.missing_release:
            self.releases[f"voice-{stem}-{run_id}"] = {"id": run_id, "tag_name": f"voice-{stem}-{run_id}",
                                                      "assets": [{"id": run_id + 1, "name": f"{stem}.mp3"}]}
        return run_id

    def release_by_tag(self, repo, tag):
        return self.releases.get(tag)

    def list_releases(self, repo, max_pages=10):
        return list(self.releases.values())

    def download_asset(self, repo, asset_id):
        return self.audio.get(asset_id, b"AUDIO")

    def delete_release(self, repo, release_id):
        super().delete_release(repo, release_id)
        self.releases = {t: r for t, r in self.releases.items() if r["id"] != release_id}

    def delete_tag(self, repo, tag):
        super().delete_tag(repo, tag)
        self.tags_deleted.append(tag)


def job(stem=I):
    return next(j for j in plan_jobs(episode()) if j.stem == stem)


def segment(github, clock=None, **options):
    clock = clock or Clock()
    return generate_segment(job(options.pop("stem", I)), github, PRIVATE, sleep=clock.sleep, clock=clock, **options)


class TestGenerateSegment:
    def test_one_run_is_started_for_this_segment_only_and_deleted_at_the_end(self):
        github = Fake()
        run_id = segment(github)
        assert [c for c in github.calls if c[0] == "dispatch"] == [("dispatch", I, "pierreminiggio/voice-generator",
                                                                    "generate.yml", "main")]
        assert ("delete_run", "pierreminiggio/voice-generator", run_id) in github.calls

    def test_the_audio_stays_in_the_private_release_for_the_collect_job(self):
        github = Fake()
        run_id = segment(github)
        assert f"voice-{I}-{run_id}" in github.releases
        assert not [c for c in github.calls if c[0] in ("download", "delete_release", "delete_tag")]

    def test_it_waits_for_the_run(self):
        github = Fake(states={I: [("queued", None), ("in_progress", None), ("completed", "success")]})
        clock = Clock()
        segment(github, clock)
        assert len(clock.sleeps) == 2

    def test_a_failed_run_fails_the_job_and_is_deleted(self):
        github = Fake(states={I: [("completed", "failure")]})
        with pytest.raises(VoiceError, match=f"{I}.*'failure'"):
            segment(github)
        assert any(c[0] == "delete_run" for c in github.calls)

    def test_the_end_of_the_log_of_a_failed_run_is_printed_before_the_run_is_deleted(self):
        github = Fake(states={I: [("completed", "failure")]})
        lines = []
        with pytest.raises(VoiceError):
            segment(github, log=lines.append)
        assert "  voice-generator log | RuntimeError: boom" in lines
        assert [c[0] for c in github.calls].index("log") < [c[0] for c in github.calls].index("delete_run")

    def test_an_unreadable_log_does_not_hide_the_failure(self):
        github = Fake(states={I: [("completed", "failure")]})

        def boom(repo, run_id, lines=25):
            raise GitHubError("HTTP 403")

        github.failed_job_log = boom
        lines = []
        with pytest.raises(VoiceError, match="'failure'"):
            segment(github, log=lines.append)
        assert any("not readable" in line for line in lines)

    def test_a_missing_release_fails_the_job(self):
        github = Fake(missing_release=[I])
        with pytest.raises(VoiceError, match="release .* not found"):
            segment(github)
        assert any(c[0] == "delete_run" for c in github.calls)

    def test_a_dispatch_error_fails_the_job(self):
        with pytest.raises(VoiceError, match=I):
            segment(Fake(fail_dispatch=I))

    def test_a_run_that_cannot_be_deleted_is_reported(self):
        with pytest.raises(VoiceError, match=r"run 1000 .*could not be deleted"):
            segment(Fake(fail_delete_run=True))

    def test_a_timeout_cancels_the_run(self):
        github = Fake(states={I: [("in_progress", None)]})
        with pytest.raises(VoiceError, match="timed out"):
            segment(github, timeout_seconds=100, poll_seconds=30)
        assert ("cancel_run", "pierreminiggio/voice-generator", 1000) in github.calls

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
        segment(github)
        assert len(calls) == 2


STEMS = [I, R, "8-03-end-l1s1"]


class TestCollectAudio:
    def collect(self, github, tmp_path):
        return collect_audio(episode(), github, PRIVATE, tmp_path / "out")

    def test_every_segment_is_downloaded_then_its_release_and_tag_deleted(self, tmp_path):
        github = Fake(existing=[(s, 2000 + n * 10) for n, s in enumerate(STEMS)])
        result = self.collect(github, tmp_path)
        assert result.ok and set(result.files) == set(STEMS)
        assert (tmp_path / "out" / "audio" / "step-01-intro-l1s1.mp3").read_bytes() == b"audio-8-01-intro-l1s1-2000"
        assert github.releases == {}
        assert sorted(github.tags_deleted) == sorted(f"voice-{s}-{2000 + n * 10}" for n, s in enumerate(STEMS))
        manifest = json.loads((tmp_path / "out" / "audio" / "manifest.json").read_text(encoding="utf-8"))
        assert [s["id"] for s in manifest["segments"]] == ["intro", "run", "end"]

    def test_the_latest_release_wins_and_older_ones_are_deleted_too(self, tmp_path):
        github = Fake(existing=[(I, 2000), (I, 2500), (R, 2100), ("8-03-end-l1s1", 2200)])
        result = self.collect(github, tmp_path)
        assert result.files[I].read_bytes() == b"audio-8-01-intro-l1s1-2500"
        assert github.releases == {}

    def test_a_segment_without_audio_is_reported_with_the_way_to_fix_it(self, tmp_path):
        github = Fake(existing=[(I, 2000), ("8-03-end-l1s1", 2200)])
        result = self.collect(github, tmp_path)
        assert not result.ok and list(result.failed) == [R]
        assert "re-run" in result.failed[R]
        assert I in result.files and f"voice-{I}-2000" not in github.releases

    def test_releases_of_other_episodes_or_segments_are_left_alone(self, tmp_path):
        github = Fake(existing=[(s, 2000 + n) for n, s in enumerate(STEMS)] + [("8-01-intro-l1s10", 3000), ("9-01-x-l1s1", 3100)])
        self.collect(github, tmp_path)
        assert set(github.releases) == {"voice-8-01-intro-l1s10-3000", "voice-9-01-x-l1s1-3100"}

    def test_a_release_that_cannot_be_deleted_is_reported(self, tmp_path):
        github = Fake(existing=[(s, 2000 + n) for n, s in enumerate(STEMS)], fail_delete=True)
        result = self.collect(github, tmp_path)
        assert not result.ok and len(result.undeleted) == 3

    def test_a_release_without_the_audio_file_is_a_failure(self, tmp_path):
        github = Fake(existing=[(s, 2000 + n) for n, s in enumerate(STEMS)])
        github.releases[f"voice-{R}-2001"]["assets"] = []
        assert list(self.collect(github, tmp_path).failed) == [R]

    def test_listing_error_is_a_voice_error(self, tmp_path):
        github = Fake()

        def boom(repo, max_pages=10):
            raise GitHubError("HTTP 403")

        github.list_releases = boom
        with pytest.raises(VoiceError, match="list"):
            self.collect(github, tmp_path)

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from tuto_renderer.episode import Episode, Step
from tuto_renderer.video import (
    LEAD_SECONDS, TAIL_SECONDS, VideoError, build_video, clip_argv, concat_list, ffprobe_seconds, plan_clips,
)


def episode() -> Episode:
    steps = tuple(Step(step_id, ["x"], None, None, None) for step_id in ("intro", "run", "end"))
    return Episode(number=8, slug="conditions", title="t", title_file="t.txt", steps=steps)


def make_inputs(tmp_path: Path, skip: tuple[str, ...] = ()) -> tuple[Path, Path]:
    frames, audio = tmp_path / "frames", tmp_path / "audio"
    frames.mkdir()
    audio.mkdir()
    for index, step_id in enumerate(("intro", "run", "end"), start=1):
        name = f"step-{index:02d}-{step_id}"
        if f"{name}.png" not in skip:
            (frames / f"{name}.png").write_bytes(b"png")
        if f"{name}.mp3" not in skip:
            (audio / f"{name}.mp3").write_bytes(b"mp3")
    return frames, audio


class TestPlan:
    def test_duration_is_audio_plus_lead_and_tail(self, tmp_path):
        frames, audio = make_inputs(tmp_path)
        clips = plan_clips(episode(), frames, audio, probe=lambda path: 2.0)
        assert [c.step_id for c in clips] == ["intro", "run", "end"]
        assert clips[0].duration == pytest.approx(2.0 + LEAD_SECONDS + TAIL_SECONDS)
        assert clips[0].audio_seconds == 2.0

    def test_clips_follow_each_other(self, tmp_path):
        frames, audio = make_inputs(tmp_path)
        clips = plan_clips(episode(), frames, audio, probe=lambda path: 2.0)
        length = 2.0 + LEAD_SECONDS + TAIL_SECONDS
        assert [c.start for c in clips] == pytest.approx([0, length, 2 * length])

    def test_each_step_uses_its_own_frame_and_audio(self, tmp_path):
        frames, audio = make_inputs(tmp_path)
        clip = plan_clips(episode(), frames, audio, probe=lambda path: 1.0)[1]
        assert clip.frame == frames / "step-02-run.png"
        assert clip.audio == audio / "step-02-run.mp3"

    def test_every_missing_file_is_listed_at_once(self, tmp_path):
        frames, audio = make_inputs(tmp_path, skip=("step-02-run.mp3", "step-03-end.png"))
        with pytest.raises(VideoError) as error:
            plan_clips(episode(), frames, audio, probe=lambda path: 1.0)
        assert "step 2 (run)" in str(error.value) and "step-02-run.mp3" in str(error.value)
        assert "step 3 (end)" in str(error.value) and "step-03-end.png" in str(error.value)


def test_clip_command(tmp_path):
    frames, audio = make_inputs(tmp_path)
    clip = plan_clips(episode(), frames, audio, probe=lambda path: 2.0)[0]
    argv = clip_argv("ffmpeg", clip, tmp_path / "clip.mp4")
    assert isinstance(argv, list) and argv[0] == "ffmpeg"
    assert argv[argv.index("-loop") + 1] == "1"
    assert str(clip.frame) in argv and str(clip.audio) in argv
    assert argv[argv.index("-t") + 1] == f"{clip.duration:.3f}"
    assert argv[argv.index("-pix_fmt") + 1] == "yuv420p"
    assert f"adelay={int(LEAD_SECONDS * 1000)}:all=1,apad" in argv
    assert argv[-1] == str(tmp_path / "clip.mp4")


def test_concat_list_quotes_paths():
    text = concat_list([Path("/a/b.mp4"), Path("/it's/c.mp4")])
    assert text == "file '/a/b.mp4'\nfile '/it'\\''s/c.mp4'\n"


class TestBuild:
    def runner(self, calls, fail_on=None):
        def run(argv):
            calls.append(argv)
            if fail_on and any(fail_on in part for part in argv):
                return 1
            Path(argv[-1]).write_bytes(b"video")
            return 0
        return run

    def test_one_clip_per_step_then_a_concat(self, tmp_path):
        frames, audio = make_inputs(tmp_path)
        calls = []
        result = build_video(episode(), frames, audio, tmp_path / "video", runner=self.runner(calls),
                             probe=lambda path: 2.0, ffmpeg="ffmpeg")
        assert len(calls) == 4
        assert "concat" in calls[-1] and calls[-1][-1] == str(tmp_path / "video" / "episode.mp4")
        assert result.video == tmp_path / "video" / "episode.mp4" and result.video.is_file()
        assert (tmp_path / "video" / "clips" / "step-01-intro.mp4").is_file()

    def test_timeline(self, tmp_path):
        frames, audio = make_inputs(tmp_path)
        result = build_video(episode(), frames, audio, tmp_path / "video", runner=self.runner([]),
                             probe=lambda path: 2.0, ffmpeg="ffmpeg")
        length = 2.0 + LEAD_SECONDS + TAIL_SECONDS
        assert result.total_seconds == pytest.approx(3 * length)
        timeline = json.loads((tmp_path / "video" / "timeline.json").read_text(encoding="utf-8"))
        assert timeline["episode"] == "8-conditions"
        assert timeline["total_seconds"] == pytest.approx(3 * length, abs=0.01)
        assert [s["id"] for s in timeline["steps"]] == ["intro", "run", "end"]
        assert timeline["steps"][1]["start"] == pytest.approx(length, abs=0.01)

    def test_a_failing_clip_is_reported(self, tmp_path):
        frames, audio = make_inputs(tmp_path)
        with pytest.raises(VideoError, match=r"step 2 \(run\)"):
            build_video(episode(), frames, audio, tmp_path / "video", runner=self.runner([], fail_on="step-02-run"),
                        probe=lambda path: 2.0, ffmpeg="ffmpeg")

    def test_a_failing_concat_is_reported(self, tmp_path):
        frames, audio = make_inputs(tmp_path)
        with pytest.raises(VideoError, match="concat"):
            build_video(episode(), frames, audio, tmp_path / "video", runner=self.runner([], fail_on="clips.txt"),
                        probe=lambda path: 2.0, ffmpeg="ffmpeg")


needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
                                  reason="ffmpeg not installed")


def _ffmpeg(*args):
    result = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        pytest.skip(f"ffmpeg cannot generate the test media: {result.stderr[:200]}")


@needs_ffmpeg
def test_real_ffmpeg_builds_a_full_hd_video_of_the_right_length(tmp_path):
    frames, audio = tmp_path / "frames", tmp_path / "audio"
    frames.mkdir()
    audio.mkdir()
    for index, step_id in enumerate(("intro", "run", "end"), start=1):
        name = f"step-{index:02d}-{step_id}"
        _ffmpeg("-f", "lavfi", "-i", "color=c=0x202030:s=1920x1080", "-frames:v", "1", str(frames / f"{name}.png"))
        _ffmpeg("-f", "lavfi", "-i", "sine=frequency=440:duration=1.5", "-c:a", "libmp3lame", str(audio / f"{name}.mp3"))

    assert ffprobe_seconds(audio / "step-01-intro.mp3") == pytest.approx(1.5, abs=0.15)
    result = build_video(episode(), frames, audio, tmp_path / "video")
    expected = 3 * (ffprobe_seconds(audio / "step-01-intro.mp3") + LEAD_SECONDS + TAIL_SECONDS)
    assert ffprobe_seconds(result.video) == pytest.approx(expected, abs=0.4)
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_name,width,height",
         "-of", "csv=p=0", str(result.video)], capture_output=True, text=True, check=True)
    assert probe.stdout.strip() == "h264,1920,1080"
    audio_probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=codec_name", "-of", "csv=p=0",
         str(result.video)], capture_output=True, text=True, check=True)
    assert audio_probe.stdout.strip() == "aac"

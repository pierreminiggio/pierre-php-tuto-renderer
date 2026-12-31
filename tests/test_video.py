import json
import shutil
import subprocess
from pathlib import Path

import pytest

from tuto_renderer.episode import Episode, Step
from tuto_renderer.video import (
    AFTER_TYPING_SECONDS, COMMA_GAP_SECONDS, LEAD_SECONDS, LINE_GAP_SECONDS, MOVE_SECONDS, PART_GAP_SECONDS, START_POSITION,
    SETTLE_SECONDS, TAIL_SECONDS, VideoError, build_video, clip_argv, concat_list, ffprobe_seconds, frames_list,
    plan_clips, pointer_expression,
)

STEPS = (
    Step("intro", ["Une phrase."], None, None, None),
    Step("type", ["Je mets \"if\" ici.", "Et je tape."], None, None, None),
    Step("end", ["Fin."], None, None, None),
)


def episode() -> Episode:
    return Episode(number=8, slug="conditions", title="t", title_file="t.txt", steps=STEPS)


ANIMATION = {
    "episode": "8-conditions",
    "steps": [
        {"id": "intro", "index": 1, "type_line": 1, "pointer": [],
         "beats": [{"delay": 0.0, "frame": "frames/step-01-intro.png", "sound": None}]},
        {"id": "type", "index": 2, "type_line": 2,
         "pointer": [{"at": 1, "x": 600, "y": 300}, {"at": 2, "x": 1500, "y": 700}],
         "beats": [{"delay": 0.0, "frame": "states/step-02-type/000.png", "sound": None},
                   {"delay": 0.5, "frame": "states/step-02-type/001.png", "sound": "enter"},
                   {"delay": 0.1, "frame": "frames/step-02-type.png", "sound": "key"}]},
        {"id": "end", "index": 3, "type_line": 1, "pointer": [],
         "beats": [{"delay": 0.0, "frame": "frames/step-03-end.png", "sound": None}]},
    ],
}
AUDIO = ["step-01-intro-l1s1", "step-02-type-l1s1", "step-02-type-l1s2", "step-02-type-l1s3",
         "step-02-type-l2s1", "step-03-end-l1s1"]


def make_inputs(tmp_path: Path, skip: tuple[str, ...] = (), animation=ANIMATION) -> Path:
    out = tmp_path / "out"
    (out / "audio").mkdir(parents=True)
    (out / "frames").mkdir()
    (out / "states" / "step-02-type").mkdir(parents=True)
    (out / "animation.json").write_text(json.dumps(animation), encoding="utf-8")
    for step in animation["steps"]:
        for beat in step["beats"]:
            if beat["frame"] not in skip:
                (out / beat["frame"]).write_bytes(b"png")
    for name in AUDIO:
        if f"{name}.mp3" not in skip:
            (out / "audio" / f"{name}.mp3").write_bytes(b"mp3")
    return out


def plan(out, seconds=2.0, **options):
    return plan_clips(episode(), out, probe=lambda path: seconds, **options)


class TestPlan:
    def test_the_lines_follow_each_other_after_the_lead(self, tmp_path):
        clip = plan(make_inputs(tmp_path))[1]
        first = 2.0 * 3 + 2 * PART_GAP_SECONDS
        assert clip.line_starts == pytest.approx([LEAD_SECONDS, LEAD_SECONDS + first + LINE_GAP_SECONDS])
        assert [s.start for s in clip.segments] == pytest.approx(
            [LEAD_SECONDS, LEAD_SECONDS + 2 + PART_GAP_SECONDS, LEAD_SECONDS + 2 * (2 + PART_GAP_SECONDS),
             clip.line_starts[1]])
        assert clip.segments[0].path.name == "step-02-type-l1s1.mp3"

    def test_a_plain_step_lasts_the_narration_plus_lead_and_tail(self, tmp_path):
        clips = plan(make_inputs(tmp_path))
        assert [c.step_id for c in clips] == ["intro", "type", "end"]
        assert clips[0].duration == pytest.approx(LEAD_SECONDS + 2.0 + TAIL_SECONDS)
        assert clips[2].start == pytest.approx(clips[0].duration + clips[1].duration)

    def test_typing_starts_with_its_line_and_gives_frames_and_keys(self, tmp_path):
        clip = plan(make_inputs(tmp_path))[1]
        start = clip.line_starts[1]
        assert [t for t, _ in clip.frames] == pytest.approx([0.0, start + 0.5, start + 0.6])
        assert clip.frames[0][1].name == "000.png" and clip.frames[-1][1].name == "step-02-type.png"
        assert clip.keys == [(pytest.approx(start + 0.5), "enter"), (pytest.approx(start + 0.6), "key")]

    def test_a_step_waits_for_the_end_of_its_typing(self, tmp_path):
        animation = json.loads(json.dumps(ANIMATION))
        animation["steps"][1]["beats"][1]["delay"] = 9.0
        clip = plan(make_inputs(tmp_path, animation=animation), seconds=0.5)[1]
        assert clip.duration == pytest.approx(clip.line_starts[1] + 9.1 + AFTER_TYPING_SECONDS)

    def test_the_line_after_the_typing_line_waits_until_everything_is_typed_and_shown(self, tmp_path):
        animation = json.loads(json.dumps(ANIMATION))
        animation["steps"][1]["type_line"] = 1
        clip = plan(make_inputs(tmp_path, animation=animation), seconds=0.1)[1]
        typing_end = clip.line_starts[0] + 0.5 + 0.1
        assert clip.line_starts[1] == pytest.approx(typing_end + SETTLE_SECONDS)
        assert clip.segments[-1].start == pytest.approx(clip.line_starts[1])
        assert clip.frames[1][0] == pytest.approx(clip.line_starts[0] + 0.5)  # typing starts with its line

    def test_a_line_that_is_already_long_enough_does_not_wait_more(self, tmp_path):
        animation = json.loads(json.dumps(ANIMATION))
        animation["steps"][1]["type_line"] = 1
        clip = plan(make_inputs(tmp_path, animation=animation), seconds=2.0)[1]
        assert clip.line_starts[1] == pytest.approx(LEAD_SECONDS + 6 + 2 * PART_GAP_SECONDS + LINE_GAP_SECONDS)

    def test_a_line_ending_with_a_comma_is_followed_by_a_comma_pause(self, tmp_path):
        steps = (Step("x", ["Si j'exécute,", "ça marche.", "Voilà."], None, None, None),)
        animation = {"episode": "8-conditions", "steps": [{"id": "x", "index": 1, "type_line": 3, "pointer": [],
                     "beats": [{"delay": 0.0, "frame": "frames/step-01-x.png", "sound": None}]}]}
        out = tmp_path / "out"
        (out / "audio").mkdir(parents=True)
        (out / "frames").mkdir()
        (out / "animation.json").write_text(json.dumps(animation), encoding="utf-8")
        (out / "frames" / "step-01-x.png").write_bytes(b"png")
        for line in (1, 2, 3):
            (out / "audio" / f"step-01-x-l{line}s1.mp3").write_bytes(b"mp3")
        clip = plan_clips(Episode(number=8, slug="conditions", title="t", title_file="t.txt", steps=steps), out,
                          probe=lambda path: 1.0)[0]
        assert clip.line_starts == pytest.approx([LEAD_SECONDS, LEAD_SECONDS + 1 + COMMA_GAP_SECONDS,
                                                  LEAD_SECONDS + 2 + COMMA_GAP_SECONDS + LINE_GAP_SECONDS])

    def test_the_pointer_moves_when_its_line_starts_and_arrives_later(self, tmp_path):
        clips = plan(make_inputs(tmp_path))
        clip = clips[1]
        assert clip.origin == START_POSITION and clips[0].moves == []
        first, second = clip.moves
        assert (first.t0, first.x, first.y) == (pytest.approx(max(0.0, LEAD_SECONDS - 0.15)), 600, 300)
        assert first.t1 - first.t0 == pytest.approx(MOVE_SECONDS)
        assert second.t0 == pytest.approx(clip.line_starts[1] - 0.15) and (second.x, second.y) == (1500, 700)
        assert clips[2].origin == (1500, 700)  # the mouse stays where it was

    def test_every_missing_file_is_listed_at_once(self, tmp_path):
        out = make_inputs(tmp_path, skip=("step-02-type-l1s2.mp3", "states/step-02-type/001.png"))
        with pytest.raises(VideoError) as error:
            plan(out)
        assert "step 2 (type)" in str(error.value)
        assert "step-02-type-l1s2.mp3" in str(error.value) and "001.png" in str(error.value)

    def test_the_animation_must_match_the_episode(self, tmp_path):
        out = make_inputs(tmp_path)
        data = json.loads((out / "animation.json").read_text(encoding="utf-8"))
        data["episode"] = "9-other"
        (out / "animation.json").write_text(json.dumps(data), encoding="utf-8")
        with pytest.raises(VideoError, match="animation.json"):
            plan(out)

    def test_no_animation_file_is_an_error(self, tmp_path):
        with pytest.raises(VideoError, match="animation.json"):
            plan(tmp_path)


def test_the_frames_list_gives_each_screen_its_time_and_repeats_the_last_one(tmp_path):
    clip = plan(make_inputs(tmp_path))[1]
    lines = frames_list(clip).splitlines()
    assert lines[0].startswith("file '") and lines[1].startswith("duration ")
    assert lines[-1].startswith("file '") and lines[-1].endswith("step-02-type.png'")
    durations = [float(line.split()[1]) for line in lines if line.startswith("duration ")]
    assert sum(durations) == pytest.approx(clip.duration, abs=0.01)


class TestPointerExpression:
    def test_without_moves_the_pointer_stays_where_it_is(self):
        assert pointer_expression(960, [], "x") == "960"

    def test_between_two_moves_the_pointer_waits(self, tmp_path):
        moves = plan(make_inputs(tmp_path))[1].moves
        expression = pointer_expression(960, moves, "x")
        assert expression.startswith("if(lt(t,") and expression.endswith("1500))))")
        assert "600" in expression and "(3-2*" in expression  # eased
        assert " " not in expression


def test_clip_command(tmp_path):
    out = make_inputs(tmp_path)
    clip = plan(out)[1]
    argv = clip_argv("ffmpeg", clip, out / "clip.mp4", out / "cursor.png", out / "typing.wav", out / "frames.txt")
    assert isinstance(argv, list) and argv[0] == "ffmpeg"
    assert argv[argv.index("-f") + 1] == "concat" and str(out / "frames.txt") in argv
    assert str(out / "cursor.png") in argv and str(out / "typing.wav") in argv
    for segment in clip.segments:
        assert str(segment.path) in argv
    graph = argv[argv.index("-filter_complex") + 1]
    assert "overlay=" in graph and graph.count("adelay=") == len(clip.segments)
    assert f"amix=inputs={len(clip.segments) + 1}:normalize=0" in graph
    assert argv[argv.index("-t") + 1] == f"{clip.duration:.3f}"
    assert argv[-1] == str(out / "clip.mp4")


def test_a_clip_without_typing_has_no_typing_input(tmp_path):
    out = make_inputs(tmp_path)
    clip = plan(out)[0]
    argv = clip_argv("ffmpeg", clip, out / "clip.mp4", out / "cursor.png", None, out / "frames.txt")
    assert "amix=inputs=1" in argv[argv.index("-filter_complex") + 1]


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

    def build(self, tmp_path, runner, **kwargs):
        out = make_inputs(tmp_path)
        return out, build_video(episode(), out, runner=runner, probe=lambda path: 2.0, ffmpeg="ffmpeg", **kwargs)

    def test_cursor_typing_sound_clips_then_a_concat(self, tmp_path):
        calls = []
        out, result = self.build(tmp_path, self.runner(calls))
        assert len(calls) == 4
        assert "concat" in calls[-1] and calls[-1][-1] == str(out / "video" / "episode.mp4")
        assert result.video.is_file() and (out / "video" / "clips" / "step-01-intro.mp4").is_file()
        assert (out / "video" / "cursor.png").read_bytes()[:4] == b"\x89PNG"
        assert (out / "video" / "clips" / "step-02-type.typing.wav").is_file()
        assert not (out / "video" / "clips" / "step-01-intro.typing.wav").exists()

    def test_timeline(self, tmp_path):
        out, result = self.build(tmp_path, self.runner([]))
        timeline = json.loads((out / "video" / "timeline.json").read_text(encoding="utf-8"))
        assert timeline["episode"] == "8-conditions"
        assert timeline["total_seconds"] == pytest.approx(result.total_seconds, abs=0.01)
        assert [s["id"] for s in timeline["steps"]] == ["intro", "type", "end"]
        step = timeline["steps"][1]
        assert step["start"] == pytest.approx(result.clips[1].start, abs=0.01)
        assert [line["start"] for line in step["lines"]] == pytest.approx(
            [step["start"] + t for t in result.clips[1].line_starts], abs=0.01)

    def test_a_failing_clip_is_reported(self, tmp_path):
        with pytest.raises(VideoError, match=r"step 2 \(type\)"):
            self.build(tmp_path, self.runner([], fail_on="step-02-type.mp4"))

    def test_a_failing_concat_is_reported(self, tmp_path):
        with pytest.raises(VideoError, match="concat"):
            self.build(tmp_path, self.runner([], fail_on="clips.txt"))


needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
                                  reason="ffmpeg not installed")


def _ffmpeg(*args):
    result = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        pytest.skip(f"ffmpeg cannot generate the test media: {result.stderr[:200]}")


@needs_ffmpeg
def test_real_ffmpeg_builds_a_full_hd_video_with_typing_and_a_pointer(tmp_path):
    out = tmp_path / "out"
    (out / "audio").mkdir(parents=True)
    (out / "frames").mkdir()
    (out / "states" / "step-02-type").mkdir(parents=True)
    colors = ["0x202030", "0x302020", "0x203020"]
    for step in ANIMATION["steps"]:
        for number, beat in enumerate(step["beats"]):
            _ffmpeg("-f", "lavfi", "-i", f"color=c={colors[(step['index'] + number) % 3]}:s=1920x1080",
                    "-frames:v", "1", str(out / beat["frame"]))
    for name in AUDIO:
        _ffmpeg("-f", "lavfi", "-i", "sine=frequency=440:duration=0.8", "-c:a", "libmp3lame", str(out / "audio" / f"{name}.mp3"))
    (out / "animation.json").write_text(json.dumps(ANIMATION), encoding="utf-8")

    assert ffprobe_seconds(out / "audio" / "step-01-intro-l1s1.mp3") == pytest.approx(0.8, abs=0.15)
    result = build_video(episode(), out)
    assert ffprobe_seconds(result.video) == pytest.approx(result.total_seconds, abs=0.5)
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_name,width,height",
         "-of", "csv=p=0", str(result.video)], capture_output=True, text=True, check=True)
    assert probe.stdout.strip() == "h264,1920,1080"
    audio_probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=codec_name", "-of", "csv=p=0",
         str(result.video)], capture_output=True, text=True, check=True)
    assert audio_probe.stdout.strip() == "aac"


def bilingual() -> Episode:
    steps = tuple(Step(s.id, s.narration, None, None, None,
                       translations={"en": [f"{s.id} {n}" for n in range(len(s.narration))]}) for s in STEPS)
    return Episode(number=8, slug="conditions", title="t", title_file="t.txt", steps=steps)


def bilingual_inputs(tmp_path):
    out = make_inputs(tmp_path)
    for name in ("step-01-intro-l1s1", "step-02-type-l1s1", "step-02-type-l2s1", "step-03-end-l1s1"):
        (out / "audio" / f"{name}.en.mp3").write_bytes(b"mp3")
    return out


class TestLanguageTracks:
    def test_a_line_lasts_as_long_as_its_longest_language_and_starts_together(self, tmp_path):
        clips = plan_clips(bilingual(), bilingual_inputs(tmp_path),
                           probe=lambda p: 5.0 if p.name.endswith(".en.mp3") else 1.0, languages=("en",))
        clip = clips[0]
        assert clip.duration == pytest.approx(LEAD_SECONDS + 5.0 + TAIL_SECONDS)
        assert [s.start for s in clip.tracks["en"]] == [s.start for s in clip.segments]
        assert clips[1].line_starts[1] == pytest.approx(LEAD_SECONDS + 5.0 + LINE_GAP_SECONDS)

    def test_a_missing_translated_voice_is_reported(self, tmp_path):
        with pytest.raises(VideoError, match="l1s1.en.mp3"):
            plan_clips(bilingual(), make_inputs(tmp_path), probe=lambda p: 1.0, languages=("en",))

    def test_the_audio_track_and_the_subtitles_of_each_language(self, tmp_path):
        out = bilingual_inputs(tmp_path)
        calls = []

        def runner(argv):
            calls.append(argv)
            Path(argv[-1]).write_bytes(b"x")
            return 0

        def probe(path):
            return 3.0 if path.suffix == ".mp4" else 1.0

        build_video(bilingual(), out, runner=runner, probe=probe, ffmpeg="ffmpeg", languages=("en",))
        youtube = out / "youtube"
        assert sorted(p.relative_to(youtube).as_posix() for p in youtube.rglob("*") if p.is_file()) == [
            "audio-tracks/en.m4a", "subtitles/en.sbv", "subtitles/fr.sbv"]
        # each step of a track lasts exactly as long as the rendered clip of the video
        wavs = [c for c in calls if c[-1].endswith(".en.wav")]
        assert [c[c.index("-t") + 1] for c in wavs] == ["3.000"] * 3
        english = (youtube / "subtitles" / "en.sbv").read_text(encoding="utf-8")
        assert "type 1" in english and "0:00:03.250," in english  # second step: after the first clip
        assert "Et je tape." in (youtube / "subtitles" / "fr.sbv").read_text(encoding="utf-8")

    def test_french_subtitles_are_written_even_without_extra_language(self, tmp_path):
        out = make_inputs(tmp_path)

        def runner(argv):
            Path(argv[-1]).write_bytes(b"x")
            return 0

        build_video(episode(), out, runner=runner, probe=lambda p: 2.0, ffmpeg="ffmpeg")
        assert (out / "youtube" / "subtitles" / "fr.sbv").is_file()
        assert not (out / "youtube" / "audio-tracks").exists()


@needs_ffmpeg
def test_real_ffmpeg_audio_tracks_are_as_long_as_the_video(tmp_path):
    out = tmp_path / "out"
    (out / "audio").mkdir(parents=True)
    (out / "frames").mkdir()
    (out / "states" / "step-02-type").mkdir(parents=True)
    for step in ANIMATION["steps"]:
        for beat in step["beats"]:
            _ffmpeg("-f", "lavfi", "-i", "color=c=0x202030:s=1920x1080", "-frames:v", "1", str(out / beat["frame"]))
    english = ["step-01-intro-l1s1.en", "step-02-type-l1s1.en", "step-02-type-l2s1.en", "step-03-end-l1s1.en"]
    for name in AUDIO + english:
        _ffmpeg("-f", "lavfi", "-i", f"sine=frequency=440:duration={1.3 if name in english else 0.7}",
                "-c:a", "libmp3lame", str(out / "audio" / f"{name}.mp3"))
    (out / "animation.json").write_text(json.dumps(ANIMATION), encoding="utf-8")

    result = build_video(bilingual(), out, languages=("en",))
    track = out / "youtube" / "audio-tracks" / "en.m4a"
    assert ffprobe_seconds(track) == pytest.approx(ffprobe_seconds(result.video), abs=0.1)


class TestToBeApproved:
    def test_a_clip_knows_when_its_new_voices_are_heard(self, tmp_path):
        clips = plan(make_inputs(tmp_path), new={"step-02-type-l1s2.mp3"})
        start = clips[1].segments[1].start
        assert clips[1].to_approve == [(pytest.approx(start), pytest.approx(start + 2.0))]
        assert clips[0].to_approve == [] and clips[2].to_approve == []

    def test_the_red_overlay_and_its_text_are_shown_only_then(self, tmp_path):
        out = make_inputs(tmp_path)
        clip = plan(out, new={"step-01-intro-l1s1.mp3"})[0]
        argv = clip_argv("ffmpeg", clip, out / "clip.mp4", out / "cursor.png", None, out / "frames.txt")
        graph = argv[argv.index("-filter_complex") + 1]
        when = f"enable='gte(t,{LEAD_SECONDS:.3f})*lt(t,{LEAD_SECONDS + 2:.3f})'"
        assert "drawbox=x=0:y=0:w=iw:h=ih:color=red@0.3:t=fill:" + when in graph
        assert "text='Audio to be approved'" in graph and graph.count(when) == 2

    def test_nothing_is_added_without_a_new_voice(self, tmp_path):
        out = make_inputs(tmp_path)
        argv = clip_argv("ffmpeg", plan(out)[0], out / "clip.mp4", out / "cursor.png", None, out / "frames.txt")
        assert "drawbox" not in argv[argv.index("-filter_complex") + 1]

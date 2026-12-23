import json
from pathlib import Path

from tuto_renderer.__main__ import main


def write_episode(root: Path) -> None:
    folder = root / "episodes" / "8-conditions"
    folder.mkdir(parents=True)
    data = {
        "number": 8, "slug": "conditions", "title": "Les conditions", "title_file": "Les conditions.txt",
        "steps": [{"id": "intro", "narration": ["a"], "left": {"type": "tutorials"},
                   "middle": {"type": "code", "tabs": ["index.php"], "active_tab": "index.php", "lines": ["<?php"]},
                   "right": {"type": "doc", "heading": "if"}}],
    }
    (folder / "episode.json").write_text(json.dumps(data), encoding="utf-8")


def fake_runner(argv):
    target = next(a for a in argv if a.startswith("--screenshot=")).split("=", 1)[1]
    Path(target).write_bytes(b"png")
    return 0


def fake_dumper(argv):
    return '<script type="application/json" id="geometry">{}</script>'


def run(command, env, root, lines):
    return main([command], env, root=root, runner=fake_runner, chrome="chrome", dumper=fake_dumper, out=lines.append)


def test_validate_ok(tmp_path):
    write_episode(tmp_path)
    lines = []
    assert run("validate", {"EPISODE": "8-conditions"}, tmp_path, lines) == 0
    assert any("8-conditions" in line for line in lines)


def test_validate_reports_every_problem(tmp_path):
    lines = []
    assert run("validate", {"EPISODE": "Conditions"}, tmp_path, lines) == 1
    assert lines and all(line.startswith("::error::") for line in lines)


def test_validate_unknown_episode(tmp_path):
    lines = []
    assert run("validate", {"EPISODE": "9-nothing"}, tmp_path, lines) == 1
    assert "not found" in lines[0]


def test_missing_episode_variable(tmp_path):
    lines = []
    assert run("validate", {}, tmp_path, lines) == 1
    assert "EPISODE" in lines[0]


def test_frames_are_written_and_summarized(tmp_path):
    write_episode(tmp_path)
    summary = tmp_path / "summary.md"
    env = {"EPISODE": "8-conditions", "OUT_DIR": str(tmp_path / "out"), "GITHUB_STEP_SUMMARY": str(summary)}
    lines = []
    assert run("frames", env, tmp_path, lines) == 0
    assert (tmp_path / "out" / "frames" / "step-01-intro.png").is_file()
    text = summary.read_text(encoding="utf-8")
    assert "8-conditions" in text and "1 frame" in text


def test_frames_failure_is_an_error_line(tmp_path):
    write_episode(tmp_path)
    lines = []
    code = main(["frames"], {"EPISODE": "8-conditions", "OUT_DIR": str(tmp_path / "out")}, root=tmp_path,
                runner=lambda argv: 1, chrome="chrome", out=lines.append)
    assert code == 1
    assert lines[0].startswith("::error::")


def test_usage(tmp_path):
    lines = []
    assert main([], {}, root=tmp_path, out=lines.append) == 2
    assert main(["nope"], {}, root=tmp_path, out=lines.append) == 2


def test_frames_with_a_relative_out_dir_like_the_workflow(monkeypatch, tmp_path):
    write_episode(tmp_path)
    monkeypatch.chdir(tmp_path)
    lines = []
    code = main(["frames"], {"EPISODE": "8-conditions", "OUT_DIR": "out"}, root=Path.cwd(),
                runner=fake_runner, chrome="chrome", dumper=fake_dumper, out=lines.append)
    assert code == 0, lines
    assert (tmp_path / "out" / "frames" / "step-01-intro.png").is_file()


class TestVoiceCommand:
    ENV = {"EPISODE": "8-conditions", "GH_TOKEN": "tok", "VOICE_CLONER_REPO": "owner/private-repo",
           "BATCH": "8-conditions-batch-01"}

    def github(self, **kwargs):
        from tests.test_voice_batches import Fake
        return Fake(**kwargs)

    def test_missing_settings(self, tmp_path):
        write_episode(tmp_path)
        for missing in ("GH_TOKEN", "VOICE_CLONER_REPO"):
            env = {k: v for k, v in self.ENV.items() if k != missing}
            lines = []
            assert main(["voice"], env, root=tmp_path, out=lines.append) == 1
            assert any(missing in line and line.startswith("::error::") for line in lines)

    def test_the_private_repository_name_is_masked_first(self, tmp_path):
        write_episode(tmp_path)
        lines = []
        main(["voice"], self.ENV, root=tmp_path, github=self.github(), sleep=lambda s: None, out=lines.append)
        assert lines[0] == "::add-mask::owner/private-repo"
        assert all("owner/private-repo" not in line for line in lines[1:])

    def test_voice_generates_its_batch_in_one_run_and_leaves_the_audio_in_the_private_release(self, tmp_path):
        write_episode(tmp_path)
        github = self.github()
        lines = []
        code = main(["voice"], self.ENV, root=tmp_path, github=github, sleep=lambda s: None, out=lines.append)
        assert code == 0, lines
        assert [c for c in github.calls if c[0] == "dispatch"] == [("dispatch", "8-conditions-batch-01",
                                                                    "pierreminiggio/voice-generator",
                                                                    "generate-batch.yml", "main")]
        assert any("1/1 audio ready" in line for line in lines)
        assert len(github.releases) == 1

    def test_the_voice_and_the_ref_can_be_chosen(self, tmp_path):
        write_episode(tmp_path)
        github = self.github()
        env = {**self.ENV, "VOICE_NAME": "paul", "VOICE_GENERATOR_REF": "dev"}
        assert main(["voice"], env, root=tmp_path, github=github, sleep=lambda s: None, out=lambda m: None) == 0
        assert github.inputs["8-conditions-batch-01"]["voice"] == "paul"
        assert ("dispatch", "8-conditions-batch-01", "pierreminiggio/voice-generator", "generate-batch.yml",
                "dev") in github.calls

    def test_without_a_batch_nothing_is_dispatched(self, tmp_path):
        write_episode(tmp_path)
        github = self.github()
        lines = []
        env = {k: v for k, v in self.ENV.items() if k != "BATCH"}
        assert main(["voice"], env, root=tmp_path, github=github, out=lines.append) == 1
        assert github.calls == [] and any(line.startswith("::error::") and "BATCH" in line for line in lines)

    def test_an_unknown_batch_is_refused_before_anything_is_dispatched(self, tmp_path):
        write_episode(tmp_path)
        github = self.github()
        lines = []
        env = {**self.ENV, "BATCH": "8-conditions-batch-99"}
        assert main(["voice"], env, root=tmp_path, github=github, out=lines.append) == 1
        assert github.calls == [] and any(line.startswith("::error::") for line in lines)

    def test_a_failed_batch_fails_the_command(self, tmp_path):
        write_episode(tmp_path)
        github = self.github(states={"8-conditions-batch-01": [("completed", "failure")]})
        lines = []
        code = main(["voice"], self.ENV, root=tmp_path, github=github, sleep=lambda s: None, out=lines.append)
        assert code == 1
        assert any(line.startswith("::error::") and "failure" in line for line in lines)

    def test_a_failed_item_is_shown_in_the_log_and_fails_the_command(self, tmp_path):
        write_episode(tmp_path)
        github = self.github(failing=["8-01-intro-l1s1"])
        lines = []
        code = main(["voice"], self.ENV, root=tmp_path, github=github, sleep=lambda s: None, out=lines.append)
        assert code == 1
        assert "  8-01-intro-l1s1: RuntimeError: boom" in lines
        assert any(line.startswith("::error::") and "8-01-intro-l1s1" in line for line in lines)

    def test_a_failing_dispatch_is_an_error_line(self, tmp_path):
        write_episode(tmp_path)
        github = self.github(fail_dispatch="8-conditions-batch-01")
        lines = []
        assert main(["voice"], self.ENV, root=tmp_path, github=github, sleep=lambda s: None, out=lines.append) == 1
        assert any(line.startswith("::error::") for line in lines)

    def test_a_run_that_cannot_be_deleted_fails_the_command(self, tmp_path):
        write_episode(tmp_path)
        lines = []
        code = main(["voice"], self.ENV, root=tmp_path, github=self.github(fail_delete_run=True),
                    sleep=lambda s: None, out=lines.append)
        assert code == 1
        assert any("run 1000" in line and "could not be deleted" in line for line in lines)


class TestVideoCommand:
    def prepare(self, tmp_path):
        write_episode(tmp_path)
        out = tmp_path / "out"
        (out / "frames").mkdir(parents=True)
        (out / "audio").mkdir(parents=True)
        (out / "frames" / "step-01-intro.png").write_bytes(b"png")
        (out / "audio" / "step-01-intro-l1s1.mp3").write_bytes(b"mp3")
        animation = {"episode": "8-conditions", "steps": [{"id": "intro", "index": 1, "type_line": 1, "pointer": [],
                     "beats": [{"delay": 0.0, "frame": "frames/step-01-intro.png", "sound": None}]}]}
        (out / "animation.json").write_text(json.dumps(animation), encoding="utf-8")
        return out

    def test_video_is_built_and_summarized(self, tmp_path):
        out = self.prepare(tmp_path)
        summary = tmp_path / "summary.md"
        env = {"EPISODE": "8-conditions", "OUT_DIR": str(out), "GITHUB_STEP_SUMMARY": str(summary)}
        lines = []
        code = main(["video"], env, root=tmp_path, runner=fake_runner_any, ffmpeg="ffmpeg", probe=lambda p: 2.0,
                    out=lines.append)
        assert code == 0, lines
        assert (out / "video" / "episode.mp4").is_file()
        assert "8-conditions" in summary.read_text(encoding="utf-8")

    def test_the_tails_of_the_voices_are_cut_before_the_video_is_built(self, tmp_path):
        import array
        out = self.prepare(tmp_path)
        commands = []

        def runner(argv):
            commands.append(argv)
            Path(argv[-1]).write_bytes(b"x")
            return 0

        def decoder(path):  # 1.5 s of voice, 0.42 s of silence, then a stray syllable of 0.34 s
            return array.array("h", [1000] * 150 + [0] * 42 + [1000] * 34), 100

        env = {"EPISODE": "8-conditions", "OUT_DIR": str(out)}
        lines = []
        code = main(["video"], env, root=tmp_path, runner=runner, ffmpeg="ffmpeg", probe=lambda p: 2.0,
                    decoder=decoder, out=lines.append)
        assert code == 0, lines
        cleaned = out / "audio_clean" / "step-01-intro-l1s1.mp3"
        assert cleaned.is_file() and any("tail removed" in line for line in lines)
        assert (out / "audio" / "step-01-intro-l1s1.mp3").read_bytes() == b"mp3"  # the original is untouched
        clip = next(c for c in commands if str(out / "video" / "clips" / "step-01-intro.mp4") == c[-1])
        assert str(cleaned) in clip and str(out / "audio" / "step-01-intro-l1s1.mp3") not in clip

    def test_missing_files_fail_with_error_lines(self, tmp_path):
        write_episode(tmp_path)
        lines = []
        env = {"EPISODE": "8-conditions", "OUT_DIR": str(tmp_path / "out")}
        code = main(["video"], env, root=tmp_path, runner=fake_runner_any, ffmpeg="ffmpeg", probe=lambda p: 2.0,
                    out=lines.append)
        assert code == 1
        assert lines and all(line.startswith("::error::") for line in lines)


def fake_runner_any(argv):
    Path(argv[-1]).write_bytes(b"video")
    return 0


class TestPlanCommand:
    def test_the_batches_are_written_as_a_json_matrix_output(self, tmp_path):
        write_episode(tmp_path)
        output = tmp_path / "output.txt"
        lines = []
        code = main(["plan"], {"EPISODE": "8-conditions", "GITHUB_OUTPUT": str(output)}, root=tmp_path, out=lines.append)
        assert code == 0, lines
        text = output.read_text(encoding="utf-8")
        assert text.startswith("batches=") and json.loads(text.split("=", 1)[1]) == ["8-conditions-batch-01"]
        assert any("1 voice segment" in line and "1 batch" in line for line in lines)

    def test_without_an_output_file_the_list_is_only_printed(self, tmp_path):
        write_episode(tmp_path)
        lines = []
        assert main(["plan"], {"EPISODE": "8-conditions"}, root=tmp_path, out=lines.append) == 0

    def test_an_invalid_episode_is_an_error(self, tmp_path):
        lines = []
        assert main(["plan"], {"EPISODE": "8-nope"}, root=tmp_path, out=lines.append) == 1
        assert lines[0].startswith("::error::")

    def test_a_matrix_is_limited_to_256_jobs(self, tmp_path):
        folder = tmp_path / "episodes" / "8-many"
        folder.mkdir(parents=True)
        steps = [{"id": f"s{n}", "narration": ["a"], **({"left": {"type": "tutorials"}, "middle": {
            "type": "code", "tabs": ["a.php"], "active_tab": "a.php", "lines": ["<?php"]}, "right": {
            "type": "doc", "heading": "if"}} if n == 0 else {})} for n in range(2571)]
        (folder / "episode.json").write_text(json.dumps({"number": 8, "slug": "many", "title": "t",
                                                         "title_file": "t.txt", "steps": steps}), encoding="utf-8")
        lines = []
        assert main(["plan"], {"EPISODE": "8-many"}, root=tmp_path, out=lines.append) == 1
        assert any("256" in line for line in lines)

    def test_ten_segments_make_a_batch(self, tmp_path):
        folder = tmp_path / "episodes" / "8-many"
        folder.mkdir(parents=True)
        steps = [{"id": f"s{n}", "narration": ["a"], **({"left": {"type": "tutorials"}, "middle": {
            "type": "code", "tabs": ["a.php"], "active_tab": "a.php", "lines": ["<?php"]}, "right": {
            "type": "doc", "heading": "if"}} if n == 0 else {})} for n in range(25)]
        (folder / "episode.json").write_text(json.dumps({"number": 8, "slug": "many", "title": "t",
                                                         "title_file": "t.txt", "steps": steps}), encoding="utf-8")
        output = tmp_path / "output.txt"
        assert main(["plan"], {"EPISODE": "8-many", "GITHUB_OUTPUT": str(output)}, root=tmp_path, out=lambda m: None) == 0
        assert json.loads(output.read_text(encoding="utf-8").split("=", 1)[1]) == [
            "8-many-batch-01", "8-many-batch-02", "8-many-batch-03"]


class TestCollectCommand:
    ENV = {"EPISODE": "8-conditions", "GH_TOKEN": "tok", "VOICE_CLONER_REPO": "owner/private-repo"}

    def github(self):
        from tests.test_voice_batches import Fake
        return Fake()

    def test_collect_downloads_the_audio_and_summarizes(self, tmp_path):
        from tests.test_voice_batches import Fake
        write_episode(tmp_path)
        github = Fake(existing=[("8-conditions-batch-01", 2000, ["8-01-intro-l1s1"])])
        summary = tmp_path / "summary.md"
        env = {**self.ENV, "OUT_DIR": str(tmp_path / "out"), "GITHUB_STEP_SUMMARY": str(summary)}
        lines = []
        code = main(["collect"], env, root=tmp_path, github=github, out=lines.append)
        assert code == 0, lines
        assert lines[0] == "::add-mask::owner/private-repo"
        assert (tmp_path / "out" / "audio" / "step-01-intro-l1s1.mp3").is_file()
        assert github.releases == {} and "1 audio file" in summary.read_text(encoding="utf-8")

    def test_collect_with_a_missing_segment_fails(self, tmp_path):
        write_episode(tmp_path)
        lines = []
        env = {**self.ENV, "OUT_DIR": str(tmp_path / "out")}
        assert main(["collect"], env, root=tmp_path, github=self.github(), out=lines.append) == 1
        assert any(line.startswith("::error::") and "8-01-intro-l1s1" in line for line in lines)

    def test_collect_needs_the_secrets(self, tmp_path):
        write_episode(tmp_path)
        lines = []
        assert main(["collect"], {"EPISODE": "8-conditions"}, root=tmp_path, out=lines.append) == 1
        assert any("GH_TOKEN" in line for line in lines) and any("VOICE_CLONER_REPO" in line for line in lines)

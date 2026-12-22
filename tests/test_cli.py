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
    ENV = {"EPISODE": "8-conditions", "GH_TOKEN": "tok", "VOICE_CLONER_REPO": "owner/private-repo"}

    def fake_github(self):
        from tests.test_voice import FakeGitHub
        return FakeGitHub()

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
        env = {**self.ENV, "OUT_DIR": str(tmp_path / "out")}
        main(["voice"], env, root=tmp_path, github=self.fake_github(), sleep=lambda s: None, out=lines.append)
        assert lines[0] == "::add-mask::owner/private-repo"
        assert all("owner/private-repo" not in line for line in lines[1:])

    def test_voice_writes_the_audio_and_a_summary(self, tmp_path):
        write_episode(tmp_path)
        summary = tmp_path / "summary.md"
        env = {**self.ENV, "OUT_DIR": str(tmp_path / "out"), "GITHUB_STEP_SUMMARY": str(summary)}
        lines = []
        code = main(["voice"], env, root=tmp_path, github=self.fake_github(), sleep=lambda s: None, out=lines.append)
        assert code == 0, lines
        assert (tmp_path / "out" / "audio" / "step-01-intro-l1s1.mp3").is_file()
        assert "1 audio file" in summary.read_text(encoding="utf-8")

    def test_a_failed_step_fails_the_command(self, tmp_path):
        from tests.test_voice import FakeGitHub
        write_episode(tmp_path)
        github = FakeGitHub(states={"8-01-intro-l1s1": [("completed", "failure")]})
        lines = []
        env = {**self.ENV, "OUT_DIR": str(tmp_path / "out")}
        code = main(["voice"], env, root=tmp_path, github=github, sleep=lambda s: None, out=lines.append)
        assert code == 1
        assert any(line.startswith("::error::") and "intro" in line for line in lines)

    def test_a_failing_dispatch_is_an_error_line(self, tmp_path):
        from tests.test_voice import FakeGitHub
        write_episode(tmp_path)
        github = FakeGitHub(fail_dispatch="8-01-intro-l1s1")
        lines = []
        env = {**self.ENV, "OUT_DIR": str(tmp_path / "out")}
        assert main(["voice"], env, root=tmp_path, github=github, sleep=lambda s: None, out=lines.append) == 1
        assert any(line.startswith("::error::") for line in lines)


    def test_a_run_that_cannot_be_deleted_fails_the_command(self, tmp_path):
        from tests.test_voice import FakeGitHub
        write_episode(tmp_path)
        lines = []
        env = {**self.ENV, "OUT_DIR": str(tmp_path / "out")}
        code = main(["voice"], env, root=tmp_path, github=FakeGitHub(fail_delete_run=True),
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

import json
import struct
from pathlib import Path

import pytest

from tuto_renderer.render import RenderError, chrome_argv, find_chrome, render_frames

ROOT = Path(__file__).resolve().parent.parent


def write_episode(root: Path) -> None:
    folder = root / "episodes" / "8-conditions"
    folder.mkdir(parents=True)
    data = {
        "number": 8, "slug": "conditions", "title": "Les conditions", "title_file": "Les conditions.txt",
        "steps": [
            {"id": "intro", "narration": ["a"], "left": {"type": "tutorials"},
             "middle": {"type": "code", "tabs": ["index.php"], "active_tab": "index.php", "lines": ["<?php"]},
             "right": {"type": "doc", "heading": "if"}},
            {"id": "run", "narration": ["b"], "middle": {"type": "terminal", "entries": []}},
        ],
    }
    (folder / "episode.json").write_text(json.dumps(data), encoding="utf-8")


def png_size(path: Path) -> tuple[int, int]:
    header = path.read_bytes()[:24]
    assert header[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", header[16:24])


class TestFindChrome:
    def test_chrome_bin_wins(self, tmp_path):
        binary = tmp_path / "my-chrome"
        binary.write_text("")
        assert find_chrome({"CHROME_BIN": str(binary)}, which=lambda name: None) == str(binary)

    def test_chrome_bin_must_exist(self, tmp_path):
        with pytest.raises(RenderError, match="CHROME_BIN"):
            find_chrome({"CHROME_BIN": str(tmp_path / "nope")}, which=lambda name: None)

    def test_first_known_name_in_the_path(self):
        found = {"chromium": "/usr/bin/chromium", "chromium-browser": "/usr/bin/chromium-browser"}
        assert find_chrome({}, which=found.get) == "/usr/bin/chromium"

    def test_no_chrome_at_all(self):
        with pytest.raises(RenderError, match="Chrome"):
            find_chrome({}, which=lambda name: None)


def test_chrome_command_is_a_list_with_the_frame_size():
    argv = chrome_argv("/usr/bin/chrome", Path("/tmp/a.html"), Path("/tmp/a.png"))
    assert isinstance(argv, list)
    assert argv[0] == "/usr/bin/chrome"
    assert "--window-size=1920,1080" in argv
    assert "--screenshot=/tmp/a.png" in argv
    assert "--force-device-scale-factor=1" in argv
    assert argv[-1] == Path("/tmp/a.html").as_uri()


class TestRenderFrames:
    def fake_runner(self, calls):
        def run(argv):
            calls.append(argv)
            target = next(a for a in argv if a.startswith("--screenshot=")).split("=", 1)[1]
            Path(target).write_bytes(b"png")
            return 0
        return run

    def test_one_frame_per_step(self, tmp_path):
        root = tmp_path / "repo"
        write_episode(root)
        calls = []
        frames = render_frames(root, "8-conditions", tmp_path / "out", runner=self.fake_runner(calls), chrome="chrome")
        assert [f.name for f in frames] == ["step-01-intro.png", "step-02-run.png"]
        assert all(f.is_file() for f in frames)
        assert len(calls) == 2

    def test_html_uses_the_bundled_fonts(self, tmp_path):
        root = tmp_path / "repo"
        write_episode(root)
        render_frames(root, "8-conditions", tmp_path / "out", runner=self.fake_runner([]), chrome="chrome")
        html = (tmp_path / "out" / "html" / "step-01-intro.html").read_text(encoding="utf-8")
        assert (root / "assets" / "fonts").as_uri() in html

    def test_a_failing_chrome_is_reported(self, tmp_path):
        root = tmp_path / "repo"
        write_episode(root)
        with pytest.raises(RenderError, match="step 1"):
            render_frames(root, "8-conditions", tmp_path / "out", runner=lambda argv: 1, chrome="chrome")

    def test_chrome_that_writes_nothing_is_reported(self, tmp_path):
        root = tmp_path / "repo"
        write_episode(root)
        with pytest.raises(RenderError, match="no image"):
            render_frames(root, "8-conditions", tmp_path / "out", runner=lambda argv: 0, chrome="chrome")

    def test_unknown_episode(self, tmp_path):
        with pytest.raises(Exception, match="not found"):
            render_frames(tmp_path, "9-nothing", tmp_path / "out", runner=lambda argv: 0, chrome="chrome")


def test_real_chrome_produces_full_hd_frames(tmp_path):
    try:
        chrome = find_chrome()
    except RenderError:
        pytest.skip("no Chrome installed")
    root = tmp_path / "repo"
    write_episode(root)
    (root / "assets").mkdir()
    (root / "assets" / "fonts").symlink_to(ROOT / "assets" / "fonts", target_is_directory=True)
    frames = render_frames(root, "8-conditions", tmp_path / "out", chrome=chrome)
    assert len(frames) == 2
    for frame in frames:
        assert png_size(frame) == (1920, 1080)


def _fake_chrome(argv):
    target = next(a for a in argv if a.startswith("--screenshot=")).split("=", 1)[1]
    Path(target).write_bytes(b"png")
    return 0


def test_chrome_command_uses_absolute_paths_even_for_relative_ones(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    argv = chrome_argv("chrome", Path("out/html/a.html"), Path("out/frames/a.png"))
    base = tmp_path.resolve()
    assert argv[-1] == (base / "out" / "html" / "a.html").as_uri()
    assert f"--screenshot={base / 'out' / 'frames' / 'a.png'}" in argv


def test_relative_output_folder_like_the_workflow(monkeypatch, tmp_path):
    """The workflow runs with OUT_DIR=out from the repository root."""
    root = tmp_path / "repo"
    write_episode(root)
    monkeypatch.chdir(tmp_path)
    frames = render_frames(Path("repo"), "8-conditions", Path("out"), runner=_fake_chrome, chrome="chrome")
    assert len(frames) == 2
    assert all(frame.is_absolute() and frame.is_file() for frame in frames)
    assert (tmp_path / "out" / "frames" / "step-01-intro.png").is_file()

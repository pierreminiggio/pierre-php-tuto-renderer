import json
import re
from pathlib import Path

import pytest

from tuto_renderer.pointer import PointerError
from tuto_renderer.render import RenderError, chrome_argv, render_animation, render_frames

GEOMETRY = {"code-2": [500, 200, 300, 52], "heading": [1400, 100, 200, 60]}


def write_episode(root: Path, pointer=None, second_lines=("<?php", "ab")) -> None:
    folder = root / "episodes" / "8-conditions"
    folder.mkdir(parents=True)
    second = {"id": "type", "narration": ["Une phrase.", "Une autre."],
              "middle": {"type": "code", "tabs": ["index.php"], "active_tab": "index.php",
                         "lines": list(second_lines), "active_line": 2}}
    if pointer:
        second["pointer"] = pointer
    data = {
        "number": 8, "slug": "conditions", "title": "t", "title_file": "t.txt",
        "steps": [
            {"id": "intro", "narration": ["a"], "left": {"type": "tutorials"},
             "middle": {"type": "code", "tabs": ["index.php"], "active_tab": "index.php", "lines": ["<?php"],
                        "active_line": 1},
             "right": {"type": "doc", "heading": "if"}},
            second,
            {"id": "run", "narration": ["c"], "middle": {"type": "terminal", "entries": [
                {"command": "ls", "output": ["x"]}]}},
        ],
    }
    (folder / "episode.json").write_text(json.dumps(data), encoding="utf-8")


def fake_runner(calls):
    def run(argv):
        calls.append(argv)
        Path(next(a for a in argv if a.startswith("--screenshot=")).split("=", 1)[1]).write_bytes(b"png")
        return 0
    return run


def fake_dumper(argv):
    return f'<script type="application/json" id="geometry">{json.dumps(GEOMETRY)}</script>'


def run(tmp_path, **kwargs):
    render_frames(tmp_path, "8-conditions", tmp_path / "out", runner=fake_runner([]), chrome="chrome")
    calls = []
    kwargs.setdefault("dumper", fake_dumper)
    plan = render_animation(tmp_path, "8-conditions", tmp_path / "out", runner=fake_runner(calls), chrome="chrome",
                            workers=1, **kwargs)
    return plan, calls


def test_the_states_of_the_typing_are_rendered_and_the_last_one_is_the_final_frame(tmp_path):
    write_episode(tmp_path)
    plan, calls = run(tmp_path)
    step = plan["steps"][1]
    frames = [b["frame"] for b in step["beats"]]
    assert frames[-1] == "frames/step-02-type.png"
    assert frames[:-1] == [f"states/step-02-type/{n:03d}.png" for n in range(len(frames) - 1)]
    for frame in frames:
        assert (tmp_path / "out" / frame).is_file()
    assert len(step["beats"]) == 1 + 1 + 2  # start, Enter, two keys


def test_the_first_step_and_a_step_with_nothing_to_type_are_one_beat(tmp_path):
    write_episode(tmp_path)
    plan, _ = run(tmp_path)
    assert [len(s["beats"]) for s in plan["steps"]][0] == 1
    assert plan["steps"][0]["beats"] == [{"delay": 0.0, "frame": "frames/step-01-intro.png", "sound": None}]


def test_a_terminal_step_types_its_command_after_a_code_step(tmp_path):
    write_episode(tmp_path)
    plan, _ = run(tmp_path)
    sounds = [b["sound"] for b in plan["steps"][2]["beats"]]
    assert sounds.count("enter") == 1 and "key" in sounds


def test_animation_json_is_written_with_the_narration_line_of_the_typing(tmp_path):
    write_episode(tmp_path)
    plan, _ = run(tmp_path)
    written = json.loads((tmp_path / "out" / "animation.json").read_text(encoding="utf-8"))
    assert written == plan and written["episode"] == "8-conditions"
    assert [s["id"] for s in written["steps"]] == ["intro", "type", "run"]
    assert written["steps"][1]["type_line"] == 2  # the last line by default


def test_the_pointer_targets_are_resolved_with_the_geometry_of_the_final_screen(tmp_path):
    write_episode(tmp_path, pointer=[{"band": "middle", "line": 2}, {"band": "right", "target": "heading", "at": 2}])
    plan, _ = run(tmp_path)
    assert plan["steps"][1]["pointer"] == [{"at": 1, "x": 650, "y": 226}, {"at": 2, "x": 1500, "y": 130}]
    assert plan["steps"][0]["pointer"] == []


def test_an_unknown_pointer_target_stops_the_render(tmp_path):
    write_episode(tmp_path, pointer={"band": "right", "target": "nope"})
    with pytest.raises(PointerError, match="nope"):
        run(tmp_path)


def test_every_chrome_gets_its_own_profile_so_that_they_can_run_side_by_side(tmp_path):
    write_episode(tmp_path)
    _, calls = run(tmp_path)
    profiles = [a for argv in calls for a in argv if a.startswith("--user-data-dir=")]
    assert len(profiles) == len(calls) and len(set(profiles)) == len(profiles)
    assert not (tmp_path / "out" / "profiles").exists() or not list((tmp_path / "out" / "profiles").iterdir())


def test_identical_screens_are_rendered_once(tmp_path):
    write_episode(tmp_path)
    plan, calls = run(tmp_path)
    states = [b["frame"] for s in plan["steps"] for b in s["beats"] if b["frame"].startswith("states/")]
    assert len(calls) == len(set(states))


def test_a_failing_chrome_is_reported(tmp_path):
    write_episode(tmp_path)
    render_frames(tmp_path, "8-conditions", tmp_path / "out", runner=fake_runner([]), chrome="chrome")
    with pytest.raises(RenderError, match="step 2"):
        render_animation(tmp_path, "8-conditions", tmp_path / "out", runner=lambda argv: 1, chrome="chrome",
                         dumper=fake_dumper, workers=1)


def test_the_profile_option_of_chrome_argv():
    argv = chrome_argv("chrome", Path("/tmp/a.html"), Path("/tmp/a.png"), profile=Path("/tmp/p"))
    assert "--user-data-dir=/tmp/p" in argv
    assert not [a for a in chrome_argv("chrome", Path("/tmp/a.html"), Path("/tmp/a.png")) if "user-data-dir" in a]

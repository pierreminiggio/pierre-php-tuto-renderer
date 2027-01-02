"""A file is created on screen: untitled editor, "save as" popup, click on Save, then the file is in the explorer."""
import json
from pathlib import Path

import pytest

from tuto_renderer.animation import plan_beats
from tuto_renderer.episode import EpisodeError, load_episode, resolve_steps
from tuto_renderer.render import render_animation
from tuto_renderer.scenes import render_scene

ROOT = Path(__file__).resolve().parent.parent


def intro():
    episode = load_episode(ROOT, "8-conditions")
    return episode, resolve_steps(episode)[0]


def test_the_editor_is_untitled_then_the_name_is_typed_then_saved_then_the_code_is_typed():
    _, step = intro()
    beats = plan_beats(None, step.middle)
    first = beats[0].middle
    assert first["tabs"] == ["untitled file"] and first["lines"] == [""] and "dialog" not in first
    names = [b.middle["dialog"]["name"] for b in beats if "dialog" in b.middle]
    assert names[0] == "" and names[-1] == "index.php" and "ind" in names
    click = next(i for i, b in enumerate(beats) if b.click)
    assert beats[click].click == "save-button" and beats[click].middle["dialog"]["pressed"] is True
    assert beats[click].delay >= 0.6  # the time for the pointer to get there
    assert all(b.unsaved for b in beats[:click + 1]) and not any(b.unsaved for b in beats[click + 1:])
    assert beats[click + 1].middle["tabs"] == ["index.php"] and "dialog" not in beats[click + 1].middle
    assert beats[-1].middle == step.middle


def test_the_untitled_tab_and_the_popup_are_drawn():
    episode, step = intro()
    beats = plan_beats(None, step.middle)
    popup = next(b for b in beats if b.click)
    from dataclasses import replace
    html = render_scene(episode, replace(step, middle=popup.middle), "file:///fonts")
    assert 'data-tab="untitled file"' in html
    assert 'data-target="save-button"' in html and "Enregistrer sous" in html


def test_the_open_file_is_listed_and_highlighted_under_the_folder_of_the_episode():
    episode, step = intro()
    html = render_scene(episode, step, "file:///fonts")
    folder, file_, title = (html.index(mark) for mark in ('data-folder="8"', 'data-open-file="index.php"', 'data-title-file='))
    assert folder < file_ < title
    assert 'class="row file nested selected" data-open-file="index.php"' in html


def test_the_later_steps_keep_the_file_in_the_explorer():
    episode = load_episode(ROOT, "8-conditions")
    for step in resolve_steps(episode):
        if step.left["type"] == "tutorials":
            assert step.left.get("open_file") == "index.php", step.id


def test_the_animation_hides_the_file_until_saved_and_gives_the_pointer_the_save_button(tmp_path):
    def runner(argv):
        Path(next(a for a in argv if a.startswith("--screenshot=")).split("=", 1)[1]).write_bytes(b"png")
        return 0

    def dumper(argv):
        names = [f"{kind}-{n}" for kind in ("code", "command", "output") for n in range(1, 30)]
        boxes = dict.fromkeys([*names, "heading", "code", "example", "table", "description", "video", *[f"row-{n}" for n in range(1, 7)]], [0, 0, 10, 10])
        boxes["save-button"] = [800, 600, 100, 40]
        return f'<script type="application/json" id="geometry">{json.dumps(boxes)}</script>'

    plan = render_animation(ROOT, "8-conditions", tmp_path, runner=runner, chrome="chrome", dumper=dumper)
    first = plan["steps"][0]
    assert len(first["beats"]) > 10
    html = (tmp_path / "html" / "states" / "step-01-intro" / "000.html").read_text(encoding="utf-8")
    assert "data-open-file" not in html
    click = next(p for p in first["pointer"] if "beat" in p)
    assert (click["x"], click["y"]) == (850, 620) and first["beats"][click["beat"]]["frame"]


def test_the_pointer_reaches_the_button_when_it_is_clicked(tmp_path):
    import json
    from tuto_renderer.video import plan_clips
    from tuto_renderer.voice import plan_jobs
    episode = load_episode(ROOT, "8-conditions")
    (tmp_path / "audio").mkdir()
    (tmp_path / "x.png").write_bytes(b"png")
    for job in plan_jobs(episode):
        (tmp_path / "audio" / job.filename).write_bytes(b"mp3")
    steps = [{"id": s.id, "type_line": len(s.narration), "pointer": [], "beats": [{"delay": 0, "frame": "x.png"}]}
             for s in episode.steps]
    steps[0]["beats"] += [{"delay": 1.0, "frame": "x.png"}, {"delay": 2.0, "frame": "x.png"}]
    steps[0]["pointer"] = [{"beat": 2, "x": 5, "y": 6}]
    (tmp_path / "animation.json").write_text(json.dumps({"episode": episode.name, "steps": steps}), encoding="utf-8")
    clip = plan_clips(episode, tmp_path, lambda path: 1.0)[0]
    move = clip.moves[0]
    assert move.t1 == pytest.approx(clip.frames[2][0]) and move.t0 < move.t1 and (move.x, move.y) == (5, 6)


@pytest.mark.parametrize("save_as", ["", 3, "other.php"])
def test_a_file_to_save_must_be_the_active_tab(tmp_path, save_as):
    import json
    data = json.loads((ROOT / "episodes/8-conditions/episode.json").read_text(encoding="utf-8"))
    data["steps"][0]["middle"]["save_as"] = save_as
    folder = tmp_path / "episodes" / "8-conditions"
    folder.mkdir(parents=True)
    (folder / "episode.json").write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(EpisodeError, match="save_as"):
        load_episode(tmp_path, "8-conditions")

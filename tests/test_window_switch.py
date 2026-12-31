"""Going from the editor to Git Bash and back: Alt+Tab popup, a second Tab, release."""
from dataclasses import replace
from pathlib import Path

from tuto_renderer.animation import plan_beats
from tuto_renderer.episode import load_episode, resolve_steps
from tuto_renderer.scenes import render_scene

ROOT = Path(__file__).resolve().parent.parent

CODE = {"type": "code", "tabs": ["index.php"], "active_tab": "index.php", "lines": ["<?php"], "active_line": 1}
TERMINAL = {"type": "terminal", "entries": [{"command": "php index.php", "output": ["ok"]}]}


def selected(beat):
    return (beat.middle.get("switcher") or {}).get("selected")


def test_alt_tab_then_tab_then_release():
    beats = plan_beats(None, TERMINAL, outgoing=CODE)
    assert [b.middle["type"] for b in beats[:5]] == ["code"] * 4 + ["terminal"]
    assert [selected(b) for b in beats[:5]] == [None, None, "code", "terminal", None]
    assert [b.sound for b in beats[:5]] == [None, "key", "key", "key", "back"]  # -, Alt, Tab, Tab, release
    assert beats[4].middle["entries"] == [] and beats[-1].middle == TERMINAL


def test_it_works_the_other_way_around():
    target = {**CODE, "lines": ["<?php", "echo 1;"], "active_line": 2}
    beats = plan_beats(CODE, target, outgoing=TERMINAL)
    assert [selected(b) for b in beats[2:4]] == ["terminal", "code"]
    assert beats[4].middle["lines"] == ["<?php"] and beats[-1].middle == target
    assert beats[5].delay > 0.3  # a moment to look at the screen before typing


def test_a_screen_that_is_not_typed_is_switched_to_as_well():
    target = {**CODE, "typed": False}
    beats = plan_beats(CODE, target, outgoing=TERMINAL)
    assert len(beats) == 5 and beats[-1].middle == target


def test_no_popup_without_a_change_of_window():
    assert not any(selected(b) for b in plan_beats(CODE, {**CODE, "lines": ["a"]}, outgoing=CODE))


def test_the_popup_lists_both_windows_and_marks_the_selected_one():
    episode = load_episode(ROOT, "8-conditions")
    step = resolve_steps(episode)[4]
    popup = plan_beats(None, step.middle, outgoing=CODE)[3].middle
    html = render_scene(episode, replace(step, middle=popup), "file:///fonts")
    assert "Visual Studio Code" in html and "Git Bash" in html
    assert 'class="win selected" data-window="terminal"' in html and 'class="win" data-window="code"' in html


def test_every_switch_of_the_episode_happens_at_the_first_line():
    episode = load_episode(ROOT, "8-conditions")
    steps = resolve_steps(episode)
    for before, step in zip(steps, steps[1:]):
        if before.middle["type"] != step.middle["type"]:
            assert (step.type_line or len(step.narration)) == 1, step.id

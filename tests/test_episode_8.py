"""The real episode 8 must always be valid and fit on screen."""
from pathlib import Path

from tuto_renderer.episode import load_episode, resolve_steps
from tuto_renderer.scenes import MAX_CODE_COLUMNS, MAX_TERMINAL_COLUMNS, render_scene

ROOT = Path(__file__).resolve().parent.parent
NAME = "8-conditions"


def steps():
    episode = load_episode(ROOT, NAME)
    return episode, resolve_steps(episode)


def test_episode_8_is_valid():
    episode, resolved = steps()
    assert episode.number == 8
    assert episode.title_file.endswith(".txt")
    assert len(resolved) >= 15


def test_every_step_renders():
    episode, resolved = steps()
    for step in resolved:
        html = render_scene(episode, step, "file:///fonts")
        assert 'data-band="left"' in html, step.id


def test_code_lines_fit_in_the_code_band():
    _, resolved = steps()
    for step in resolved:
        if step.middle["type"] == "code":
            for line in step.middle["lines"]:
                assert len(line) <= MAX_CODE_COLUMNS, f"{step.id}: {line!r}"


def test_terminal_lines_fit_in_the_terminal_band():
    _, resolved = steps()
    for step in resolved:
        if step.middle["type"] == "terminal":
            for entry in step.middle["entries"]:
                assert len(entry["command"]) + 2 <= MAX_TERMINAL_COLUMNS, step.id
                for output in entry.get("output", []):
                    assert len(output) <= MAX_TERMINAL_COLUMNS, f"{step.id}: {output!r}"


def test_active_and_highlighted_lines_exist():
    _, resolved = steps()
    for step in resolved:
        if step.middle["type"] == "code":
            count = len(step.middle["lines"])
            active = step.middle.get("active_line")
            assert active is None or 1 <= active <= count, step.id
            highlight = step.middle.get("highlight")
            assert highlight is None or 1 <= highlight[0] <= highlight[1] <= count, step.id


def test_the_episode_is_standalone():
    """Basics tutorials do not depend on other episodes: at most one pointer to another one."""
    episode, _ = steps()
    pointers = [line for step in episode.steps for line in step.narration if "tutoriel" in line.lower()]
    assert len(pointers) <= 1


def test_the_close_up_of_the_code_changes_between_steps():
    _, resolved = steps()
    frames = {repr((s.left, s.middle, s.right)) for s in resolved}
    assert len(frames) == len(resolved), "two steps show exactly the same screen"


def test_the_title_file_starts_with_a_caret_and_a_space():
    episode, _ = steps()
    assert episode.title_file == "^ Les conditions.txt"


def test_the_outro_points_to_the_description_for_the_other_tutorial():
    episode, _ = steps()
    assert episode.steps[-1].narration[-1] == "J'ai posté un tutoriel à ce sujet, le lien est disponible dans la description."
    assert not any("j'ai fait un tutoriel" in line.lower() for step in episode.steps for line in step.narration)


def test_nothing_is_left_unspeakable():
    """No symbol is read by the voice as it is, and the keywords are spoken in English."""
    from tuto_renderer.voice import plan_jobs
    episode, _ = steps()
    jobs = plan_jobs(episode)
    for job in jobs:
        assert not any(symbol in job.text for symbol in "$=<>!&|(){}"), job.text
        assert ".php" not in job.text and ".txt" not in job.text, job.text
    english = {job.text.rstrip(".") for job in jobs if job.lang == "en"}
    assert {"if", "else", "else if", "true", "false", "echo"} <= {w for text in english for w in [text] if len(text.split()) <= 2}
    assert any("supérieur ou égal" in job.text for job in jobs)
    assert any("triple égal" in job.text for job in jobs) and any("double égal" in job.text for job in jobs)
    assert any("index point PHP" in job.text for job in jobs)


def test_the_animation_of_every_step_ends_on_its_screen():
    from tuto_renderer.animation import plan_beats
    _, resolved = steps()
    last = {}
    for step in resolved:
        beats = plan_beats(last.get(step.middle["type"]) if step.index > 1 else None, step.middle)
        assert beats[-1].middle == step.middle, step.id
        last[step.middle["type"]] = step.middle
        assert len(beats) < 120, step.id


def test_the_typing_lasts_a_reasonable_time():
    from tuto_renderer.animation import plan_beats
    _, resolved = steps()
    last = {}
    total = 0.0
    for step in resolved:
        beats = plan_beats(last.get(step.middle["type"]) if step.index > 1 else None, step.middle)
        last[step.middle["type"]] = step.middle
        total += sum(b.delay for b in beats)
    assert 20 < total < 240

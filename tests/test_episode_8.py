"""The real episode 8 must always be valid and fit on screen."""
import re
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
    spoken = [line for step in episode.steps for line in step.narration][1:]  # the greeting announces this tutorial
    pointers = [line for line in spoken if "tutoriel" in line.lower()]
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
    assert episode.steps[-1].narration[-2] == "J'ai posté un tutoriel à ce sujet, le lien est disponible dans la description."
    assert not any("j'ai fait un tutoriel" in line.lower() for step in episode.steps for line in step.narration)


def _symbols_left(text):
    text = re.sub(r"!(?=\s|$)", "", text)  # the exclamation mark of a sentence is not code
    return any(symbol in text for symbol in "$=<>!&|(){}")


def test_nothing_is_left_unspeakable():
    """No symbol is read by the voice as it is, and the keywords are spoken in English."""
    from tuto_renderer.voice import plan_jobs
    episode, _ = steps()
    jobs = plan_jobs(episode)
    for job in jobs:
        assert not _symbols_left(job.text), job.text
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


def narration(step_id):
    episode, _ = steps()
    return next(s for s in episode.steps if s.id == step_id).narration


def test_the_echo_is_not_introduced_by_an_article():
    text = " ".join(narration("if-block"))
    assert "un echo" not in text and 'echo "Tu es majeur"' in text


def test_a_run_is_announced_then_the_result_is_said_once_it_is_typed_and_shown():
    episode, _ = steps()
    runs = [s for s in episode.steps if s.id.startswith("run-")]
    assert len(runs) == 3
    for step in runs:
        assert len(step.narration) == 2 and step.narration[0].endswith(","), step.id
        assert step.type_line == 1, step.id


def test_var_dump_is_said_on_the_editor_and_the_console_comes_with_the_result():
    episode, resolved = steps()
    ids = [s.id for s in episode.steps]
    said = next(i for i, s in enumerate(episode.steps) if any("var_dump" in line for line in s.narration))
    assert resolved[said].middle["type"] == "code"
    assert resolved[said + 1].middle["type"] == "terminal"
    assert episode.steps[said + 1].narration[0].startswith("on voit bien")
    assert ids[said + 1] == "boolean-run"


def test_the_operators_are_said_one_per_line_so_that_the_pauses_fall_on_the_commas():
    lines = narration("operators")
    places = [next(n for n, line in enumerate(lines) if operator in line)
              for operator in ("plus grand que", "plus petit que", "plus grand ou égal", "plus petit ou égal")]
    assert len(set(places)) == 4
    assert all(lines[n].endswith(",") for n in places[:3])
    assert not any("différent de" in line for line in lines) and any('"!="' in line for line in lines)


def test_the_video_opens_with_the_greeting():
    episode, _ = steps()
    assert episode.steps[0].narration[0] == (
        "Et salut à toutes et à tous, c'est Pierre ! Et aujourd'hui on se retrouve pour un tutoriel sur les "
        "conditions en PHP.")


def test_episode_8_is_translated_in_english_and_speakable():
    from tuto_renderer.episode import missing_translations
    from tuto_renderer.voice import plan_jobs
    episode, _ = steps()
    assert missing_translations(episode, ("en",)) == []
    for job in plan_jobs(episode, ("en",)):
        assert not _symbols_left(job.text), job.text


def test_the_english_track_does_not_explain_the_word_else():
    """"qui veut dire sinon" translates an English word for the French audience: English listeners do not need it."""
    episode, _ = steps()
    step = next(s for s in episode.steps if s.id == "else")
    assert step.translations["en"][0] == 'So I add an "else".'


def test_the_french_messages_quoted_in_the_english_track_are_said_in_french():
    from tuto_renderer.voice import plan_jobs
    episode, _ = steps()
    french = {job.text.rstrip(".,") for job in plan_jobs(episode, ("en",)) if job.track == "en" and job.lang == "fr"}
    assert french == {"Tu es majeur", "Tu es mineur", "Âge invalide", "Pierre", "Pierre!"}


def test_the_english_else_line_refers_to_the_conditions_in_the_plural():
    episode, _ = steps()
    lines = [line for step in episode.steps for line in step.translations["en"]]
    assert "Which means the else only runs if none of the conditions before were true." in lines


def test_the_video_ends_with_the_goodbye():
    episode, _ = steps()
    last = episode.steps[-1]
    assert last.narration[-1] == "C'était Pierre, merci d'avoir regardé ce tuto, et je vous dis à la prochaine !"
    assert last.translations["en"][-1] == "This was {fr:Pierre}, thanks for watching this tutorial, and see you next time!"


def test_pierre_is_said_in_french_in_the_english_track():
    from tuto_renderer.voice import plan_jobs
    episode, _ = steps()
    said = [job for job in plan_jobs(episode, ("en",)) if job.track == "en" and "Pierre" in job.text]
    assert len(said) == 2
    assert all(job.lang == "fr" and job.text.rstrip(".,!") == "Pierre" for job in said)


def test_the_comparison_operators_are_described_by_their_symbols():
    assert narration("operators")[:4] == [
        "Pour comparer on a les opérateurs plus grand que, via le chevron fermant,",
        "plus petit que, via le chevron ouvrant,",
        "plus grand ou égal, via le chevron fermant suivi d'un égal,",
        "plus petit ou égal, via le chevron ouvrant suivi d'un égal."]


def test_the_mouse_goes_down_the_table_one_row_per_operator():
    episode, _ = steps()
    step = next(s for s in episode.steps if s.id == "operators")
    assert [(p["at"], p["band"], p["target"]) for p in step.pointer] == [
        (number, "right", f"row-{number}") for number in range(1, 7)]
    for line, operator in zip(step.narration[4:], ('"=="', '"!="')):
        assert operator in line
    assert len(step.translations["en"]) == len(step.narration) == 6

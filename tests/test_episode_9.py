"""The real episode 9 must always be valid, fit on screen and follow the approved script."""
import re
from pathlib import Path

import pytest

from tuto_renderer.animation import plan_beats
from tuto_renderer.episode import load_episode, missing_translations, resolve_steps
from tuto_renderer.scenes import MAX_CODE_COLUMNS, MAX_TERMINAL_COLUMNS, render_scene
from tuto_renderer.voice import plan_jobs

ROOT = Path(__file__).resolve().parent.parent
NAME = "9-premiere-page-web"


def steps():
    episode = load_episode(ROOT, NAME)
    return episode, resolve_steps(episode)


def step(step_id):
    _, resolved = steps()
    return next(s for s in resolved if s.id == step_id)


def all_lines():
    episode, _ = steps()
    return [line for s in episode.steps for line in s.narration]


def test_episode_9_is_valid_and_every_step_renders():
    episode, resolved = steps()
    assert episode.title == "Créer sa première page web en PHP (php -S)"
    assert episode.title_file == "^ Ma première page web.txt"
    assert len(resolved) == 20
    for s in resolved:
        assert 'data-band="middle"' in render_scene(episode, s, "file:///fonts"), s.id


def test_everything_fits_on_screen():
    _, resolved = steps()
    for s in resolved:
        if s.middle["type"] == "code":
            assert all(len(line) <= MAX_CODE_COLUMNS for line in s.middle["lines"]), s.id
        else:
            for entry in s.middle["entries"]:
                assert len(entry["command"]) + 2 <= MAX_TERMINAL_COLUMNS, s.id
                assert all(len(line) <= MAX_TERMINAL_COLUMNS for line in entry.get("output", [])), s.id


def test_no_two_steps_show_the_same_screen():
    _, resolved = steps()
    assert len({repr((s.left, s.middle, s.right)) for s in resolved}) == len(resolved)


def test_the_port_is_always_8083():
    episode, resolved = steps()
    data = (ROOT / "episodes" / NAME / "episode.json").read_text(encoding="utf-8")
    assert "8000" not in data
    assert all(s.right["url"] == "localhost:8083" for s in resolved if s.right["type"] == "web")
    assert step("server").middle["entries"][-1]["command"] == "php -S localhost:8083"


def test_the_approved_sentences_are_said():
    lines = all_lines()
    for wanted in (
        "Pour commencer, avec \"echo\", j'affiche \"Bonjour\" dans une balise h1, qui est une balise HTML "
        "représentant le titre principal d'une page web.",
        "8083 c'est le port, c'est un peu comme une chaîne de télé, on peut se brancher dessus pour diffuser "
        "le projet.",
        "On peut choisir à peu près ce qu'on veut, mais je vous recommande de choisir le même que moi pour "
        "commencer.",
        "Pour plus d'informations sur les chaînes de caractères et l'interpolation de variables, j'ai déjà posté "
        "un tutoriel à ce sujet, le lien est dans la description.",
    ):
        assert wanted in lines


def test_php_runs_the_code_inside_the_file():
    assert ("Le navigateur a demandé la page, PHP a exécuté le code contenu dans le fichier index.php, "
            "et il lui a renvoyé le résultat.") in all_lines()


def test_interpolation_is_explained_with_strings():
    assert ("Ensuite j'affiche la date dans un paragraphe. Quand une chaîne de caractères est affichée en utilisant "
            "des doubles guillemets, PHP remplace la variable par sa valeur.") in all_lines()


def test_the_greeting_and_the_goodbye():
    lines = all_lines()
    assert lines[0] == ("Et salut à toutes et à tous, c'est Pierre ! Et aujourd'hui on se retrouve pour un tutoriel "
                        "sur comment créer sa première page web en PHP.")
    assert lines[-1] == "C'était Pierre, merci d'avoir regardé ce tuto, et je vous dis à la prochaine !"


def test_every_description_links_episodes_1_and_4_only():
    episode, _ = steps()
    for language, text in episode.youtube["languages"].items():
        assert sorted(re.findall(r"lien-episode-\d+", text["description"])) == [
            "lien-episode-1", "lien-episode-4"], language
        assert "#9" in text["title"], language


def test_the_english_track_is_complete_and_speakable():
    episode, _ = steps()
    assert missing_translations(episode, ("en",)) == []
    for job in plan_jobs(episode, ("en",)):
        assert not any(symbol in job.text for symbol in "$=<>&|(){}"), job.text
        assert ".php" not in job.text, job.text


def test_the_mouse_goes_down_the_date_formats():
    episode, _ = steps()
    format_step = next(s for s in episode.steps if s.id == "date-format")
    assert [(p["at"], p["target"]) for p in format_step.pointer] == [(1, "row-1"), (2, "row-2"), (3, "row-3")]


def test_the_time_is_wrong_then_right():
    assert step("wrong-time").right["text"][1] == "Il est 14:30"
    assert step("right-time").right["text"][1] == "Il est 15:30"


@pytest.mark.parametrize("step_id", ["run-console", "server", "date-variable", "stop"])
def test_a_window_switch_happens_during_the_first_line(step_id):
    episode, _ = steps()
    assert next(s for s in episode.steps if s.id == step_id).type_line == 1


def test_the_console_is_never_typed_twice():
    """Ctrl+C only adds ^C under the running server: the earlier commands are not typed again."""
    before, after = step("php-vs-html"), step("stop")
    assert before.middle["type"] == "code"
    beats = plan_beats(step("first-page").middle, after.middle, outgoing=before.middle)
    assert beats[-1].middle == after.middle
    assert not any("typing" in beat.middle for beat in beats)
    assert after.middle["entries"][-1]["output"][-1] == "^C"

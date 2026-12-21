from tuto_renderer.episode import Episode, Step
from tuto_renderer.narration import audio_stem, spoken_text


def test_every_line_becomes_a_sentence():
    assert spoken_text(["J'ouvre un éditeur de code", "Et je crée un fichier index.php."]) == (
        "J'ouvre un éditeur de code. Et je crée un fichier index.php."
    )


def test_existing_punctuation_is_kept():
    for line in ("Ça marche !", "Pourquoi ?", "Alors…", "C'est fini."):
        assert spoken_text([line]) == line


def test_punctuation_before_a_closing_quote_counts():
    assert spoken_text(['Il dit "oui."']) == 'Il dit "oui."'
    assert spoken_text(["(voir plus haut.)"]) == "(voir plus haut.)"


def test_a_line_ending_with_a_quote_gets_a_full_stop():
    assert spoken_text(['un echo "Tu es majeur"']) == 'un echo "Tu es majeur".'


def test_whitespace_is_trimmed():
    assert spoken_text(["  Bonjour  ", "  tout le monde.  "]) == "Bonjour. tout le monde."


def test_audio_stem_is_unique_per_step_and_a_valid_output_name():
    step = Step("intro", ["a"], None, None, None)
    episode = Episode(number=8, slug="conditions", title="t", title_file="t.txt", steps=(step,))
    assert audio_stem(episode, 1, "intro") == "8-01-intro"
    assert audio_stem(episode, 12, "else") == "8-12-else"

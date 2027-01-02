import pytest
from tuto_renderer.speech import Segment, shown, speak


def fr(text):
    return Segment("fr", text)


def en(text):
    return Segment("en", text)


def test_plain_french_is_one_segment_with_a_final_full_stop():
    assert speak("Je crée un fichier") == [fr("Je crée un fichier.")]


def test_an_existing_final_punctuation_is_kept():
    assert speak("Et si j'exécute ?") == [fr("Et si j'exécute ?")]


def test_file_names_are_spelled_with_point():
    assert speak("Et je crée un fichier index.php.") == [fr("Et je crée un fichier index point PHP.")]
    assert speak("J'ouvre notes.txt") == [fr("J'ouvre notes point TXT.")]


def test_comparison_symbols_are_read_in_french():
    assert speak('la condition : "$age >= 18"')[-1].text.endswith("dollar age supérieur ou égal 18.")
    text = " ".join(s.text for s in speak('avec "==" ou "===" ou "!=" ou "<=" ou ">"'))
    for words in ("double égal", "triple égal", "point d'exclamation égal", "inférieur ou égal", "supérieur à"):
        assert words in text
    assert "==" not in text and "<" not in text


def test_a_single_equal_and_variable_signs():
    text = " ".join(s.text for s in speak('un seul "=" avec "$a"'))
    assert "égal" in text and "dollar a" in text and "$" not in text and "=" not in text


def test_keywords_are_said_by_an_english_voice():
    assert speak('j\'écris "if", et entre parenthèses') == [fr("j'écris"), en("if"), fr("et entre parenthèses.")]


def test_adjacent_keywords_are_merged_into_one_english_segment():
    assert speak('soit "true", soit "false"') == [fr("soit"), en("true"), fr("soit"), en("false.")]
    assert [s.lang for s in speak('"true" "false"')] == ["en"]
    assert speak('"true" "false"')[0].text == "true false."


def test_elseif_is_said_else_if():
    assert en("else if.") in speak('un "elseif"')


def test_french_text_in_quotes_stays_french():
    assert speak('un echo "Tu es majeur"') == [fr("un"), en("echo"), fr("Tu es majeur.")]


def test_var_dump_and_bool_with_parentheses():
    segments = speak('un var_dump de "18 >= 18", on voit "bool(true)"')
    assert [s.lang for s in segments] == ["fr", "en", "fr", "en"]
    text = " ".join(s.text for s in segments)
    assert "var dump" in text and "(" not in text and ")" not in text


def test_quotes_are_never_spoken():
    for segment in speak('Il dit "bonjour" et « salut »'):
        assert '"' not in segment.text and "«" not in segment.text and "»" not in segment.text


def test_words_that_contain_a_keyword_are_left_alone():
    assert speak("c'est notifier") == [fr("c'est notifier.")]
    assert speak("il y a un affichage") == [fr("il y a un affichage.")]


def test_no_space_is_left_before_the_punctuation():
    assert speak('la condition "$age >= 18".')[-1].text.endswith("égal 18.")
    assert " ," not in " ".join(s.text for s in speak('avec "==", et "!=", voilà'))


def test_not_equal_operators_are_spelled_with_their_characters():
    assert speak('"!="')[0].text == "point d'exclamation égal."
    assert speak('"!=="')[0].text == "point d'exclamation double égal."
    assert "différent" not in " ".join(s.text for s in speak('avec "!=" ou "!=="'))


def test_a_line_ending_with_a_comma_keeps_it_so_that_the_voice_continues():
    assert speak("Si j'exécute,") == [fr("Si j'exécute,")]
    assert speak('"plus petit que",') == [fr("plus petit que,")]
    assert speak("Si j'exécute") == [fr("Si j'exécute.")]


def test_marked_french_in_a_translation_is_said_by_the_french_voice():
    assert speak('we can see the message "{fr:Tu es mineur}", which means you are a minor.', "en") == [
        en("we can see the message"), fr("Tu es mineur"), en("which means you are a minor.")]


def test_marked_french_at_the_end_of_a_line_leaves_no_segment_of_punctuation():
    assert speak('echo "{fr:Tu es majeur}".', "en") == [en("echo"), fr("Tu es majeur.")]


def test_the_marker_is_not_shown_in_the_written_text():
    assert shown('the message "{fr:Tu es mineur}".') == 'the message "Tu es mineur".'


def test_the_punctuation_after_a_french_quote_stays_with_it():
    assert speak("this is {fr:Pierre}! And today", "en") == [en("this is"), fr("Pierre!"), en("And today.")]


@pytest.mark.parametrize("written, said", [
    ("dans une balise h1,", "dans une balise hache un,"),  # "h1" sounded like "a1"
    ("un h2 ou un h3.", "un hache deux ou un hache trois."),
    ("petit m pour le mois,", "petit emme pour le mois,"),  # "m" alone was read "monsieur"
    ("une balise HTML.", "une balise ache té emme elle."),
    ("il est 15h30, pas 14h.", "il est 15 heures 30, pas 14 heures."),
    ("Il est 1h05.", "Il est 1 heure 05."),
])
def test_what_the_french_voice_read_wrongly_is_spelled_for_it(written, said):
    assert " ".join(segment.text for segment in speak(written)) == said
    assert shown(written) == written  # the subtitles keep the normal writing


def test_the_other_m_and_h_are_left_alone():
    assert speak("Je m'appelle Pierre.")[0].text == "Je m'appelle Pierre."
    assert speak("An HTML tag, lowercase m.", "en")[0].text == "An HTML tag, lowercase m."


def test_loop_and_array_words_are_said_by_the_english_voice():
    for word in ("foreach", "for", "while", "array", "count"):
        segments = speak(f"La boucle {word} est là.")
        assert [(s.lang, s.text) for s in segments][1] == ("en", word), word


def test_the_list_tags_are_spelled_for_the_french_voice():
    assert speak("Une balise ul et une balise li.")[0].text == "Une balise u elle et une balise elle i."

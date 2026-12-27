"""Where the real speech of a voice segment ends: the voice model sometimes adds a stray syllable or a noise."""
import math

import pytest

from tuto_renderer.audio import cut_point, frame_levels

HOP = 0.01


def levels(*parts):
    """Levels in dB: (seconds, db) pieces, 10 ms frames."""
    out = []
    for seconds, db in parts:
        out += [db] * round(seconds / HOP)
    return out


SPEECH, QUIET, SILENCE = -20.0, -48.0, -80.0
FRENCH = "J'ouvre un éditeur de code."


class TestCutPoint:
    def test_a_clean_segment_is_kept_whole(self):
        assert cut_point(levels((1.5, SPEECH), (0.3, SILENCE)), FRENCH, "fr") is None

    def test_a_stray_syllable_after_the_sentence_is_cut(self):
        cut = cut_point(levels((1.5, SPEECH), (0.42, SILENCE), (0.34, SPEECH), (0.2, SILENCE)), FRENCH, "fr")
        assert cut == pytest.approx(1.5 + 0.12, abs=0.02)

    def test_a_pause_on_a_comma_is_not_a_tail(self):
        text = "Ensuite j'ouvre des accolades, et à l'intérieur je mets le code."
        assert cut_point(levels((1.4, SPEECH), (0.35, SILENCE), (2.0, SPEECH)), text, "fr") is None

    def test_a_short_last_word_is_kept_when_the_text_is_not_yet_covered(self):
        text = "Du coup j'ajoute un else qui veut dire sinon."
        assert cut_point(levels((0.8, SPEECH), (0.4, SILENCE), (0.4, SPEECH)), text, "fr") is None

    def test_a_quiet_noise_after_the_sentence_is_cut(self):
        cut = cut_point(levels((1.5, SPEECH), (0.1, SILENCE), (3.0, QUIET)), FRENCH, "fr")
        assert cut == pytest.approx(1.5 + 0.12, abs=0.02)

    def test_a_long_rumble_after_a_pause_is_cut_when_the_text_is_covered(self):
        text = "PHP teste les conditions dans l'ordre, et il s'arrête à la première qui est vraie."
        parts = (4.2, SPEECH), (0.8, SILENCE), (3.0, -31.0)
        assert cut_point(levels(*parts), text, "fr") == pytest.approx(4.2 + 0.12, abs=0.02)

    def test_a_long_loud_continuation_after_a_pause_is_speech_and_stays(self):
        text = "Ce qui fait que le else, lui, ne s'exécute que si aucune des conditions avant n'était vraie."
        assert cut_point(levels((1.5, SPEECH), (0.5, SILENCE), (3.0, SPEECH)), text, "fr") is None

    def test_an_english_keyword_keeps_only_its_word(self):
        cut = cut_point(levels((0.3, SPEECH), (0.2, SILENCE), (3.0, -26.0)), "if", "en")
        assert cut == pytest.approx(0.3 + 0.12, abs=0.02)

    def test_an_english_keyword_alone_is_kept(self):
        assert cut_point(levels((0.4, SPEECH), (0.2, SILENCE)), "true", "en") is None

    def test_the_two_words_of_a_keyword_phrase_stay_together(self):
        cut = cut_point(levels((0.3, SPEECH), (0.12, SILENCE), (0.4, SPEECH), (0.5, SILENCE), (2.0, SPEECH)),
                        "var dump", "en")
        assert cut == pytest.approx(0.82 + 0.12, abs=0.02)

    def test_silence_only_is_left_alone(self):
        assert cut_point(levels((1.0, SILENCE)), FRENCH, "fr") is None
        assert cut_point([], FRENCH, "fr") is None

    def test_a_cut_at_the_very_end_is_no_cut(self):
        assert cut_point(levels((1.5, SPEECH), (0.05, SILENCE)), FRENCH, "fr") is None


def test_frame_levels_of_a_tone_and_of_silence():
    rate = 8000
    tone = [int(8000 * math.sin(2 * math.pi * 200 * n / rate)) for n in range(rate)]
    found = frame_levels(tone + [0] * rate, rate)
    assert len(found) == pytest.approx(200, abs=3)
    assert found[50] == pytest.approx(20 * math.log10(8000 / math.sqrt(2) / 32768), abs=0.5)
    assert found[150] < -90


def test_a_whole_sentence_in_another_language_is_not_taken_for_a_keyword():
    sentence = levels((0.6, SPEECH), (0.2, SILENCE), (0.9, SPEECH), (0.2, SILENCE))
    assert cut_point(sentence, "I open a code editor.", "en", keyword=False) is None
    assert cut_point(sentence, "if", "en") is not None

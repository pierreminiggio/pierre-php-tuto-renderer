"""The extra languages of a video: which ones can be picked, their translations, how they are spoken."""
import json

import pytest

from tuto_renderer.__main__ import main
from tuto_renderer.episode import Episode, EpisodeError, Step, load_episode, missing_translations, parse_languages
from tuto_renderer.speech import speak
from tuto_renderer.voice import plan_jobs

FR = ["Si j'exécute,", "ça marche."]
EN = ["If I run it,", "it works."]


def episode() -> Episode:
    return Episode(number=8, slug="x", title="t", title_file="t.txt",
                   steps=(Step("run", list(FR), None, None, None, translations={"en": list(EN)}),))


def write_episode(root, translations):
    folder = root / "episodes" / "8-x"
    folder.mkdir(parents=True)
    step = {"id": "run", "narration": FR, "left": {"type": "tutorials"},
            "middle": {"type": "code", "tabs": ["a.php"], "active_tab": "a.php", "lines": ["<?php"]},
            "right": {"type": "doc", "heading": "if"}}
    if translations is not None:
        step["translations"] = translations
    data = {"number": 8, "slug": "x", "title": "t", "title_file": "t.txt", "steps": [step]}
    (folder / "episode.json").write_text(json.dumps(data), encoding="utf-8")


class TestPick:
    def test_a_list_separated_by_commas_or_spaces(self):
        assert parse_languages(" en, DE\nes,en ") == ("en", "de", "es")

    def test_french_is_always_there_and_is_not_an_extra(self):
        assert parse_languages("fr,en") == ("en",)
        assert parse_languages("") == ()

    def test_a_language_the_voice_cannot_speak_is_refused(self):
        with pytest.raises(EpisodeError, match="xx"):
            parse_languages("en,xx")


class TestTranslations:
    def test_they_are_read_from_the_episode(self, tmp_path):
        write_episode(tmp_path, {"en": EN})
        assert load_episode(tmp_path, "8-x").steps[0].translations == {"en": EN}

    @pytest.mark.parametrize("bad", [{"en": ["one line only"]}, {"en": ["a", ""]}, {"xx": EN}, ["a"]])
    def test_a_translation_has_one_line_per_narration_line(self, tmp_path, bad):
        write_episode(tmp_path, bad)
        with pytest.raises(EpisodeError, match="translations"):
            load_episode(tmp_path, "8-x")

    def test_a_picked_language_needs_every_step_translated(self):
        assert missing_translations(episode(), ("en",)) == []
        (problem,) = missing_translations(episode(), ("en", "de"))
        assert "de" in problem and "run" in problem

    def test_validate_refuses_a_language_without_translation(self, tmp_path):
        write_episode(tmp_path, {"en": EN})
        lines = []
        assert main(["validate"], {"EPISODE": "8-x", "LANGUAGES": "en"}, root=tmp_path, out=lines.append) == 0, lines
        assert main(["validate"], {"EPISODE": "8-x", "LANGUAGES": "de"}, root=tmp_path, out=lines.append) == 1
        assert any(line.startswith("::error::") and "de" in line for line in lines)


class TestSpeech:
    def test_english_reads_code_in_english_with_one_voice(self):
        (segment,) = speak('I open index.php and write "if ($age >= 18)", then "elseif".', "en")
        assert segment.lang == "en"
        assert segment.text == "I open index dot PHP and write if dollar age greater than or equal to 18, then else if."

    def test_another_language_keeps_its_words_and_leaves_the_keywords_to_english(self):
        segments = speak('Ich schreibe "if" hier.', "de")
        assert [(s.lang, s.text) for s in segments] == [("de", "Ich schreibe"), ("en", "if"), ("de", "hier.")]


class TestJobs:
    def test_french_alone_is_unchanged_by_default(self):
        assert [j.stem for j in plan_jobs(episode())] == ["8-01-run-l1s1", "8-01-run-l2s1"]

    def test_each_picked_language_adds_its_own_segments_after_french(self):
        jobs = plan_jobs(episode(), ("en",))
        assert [(j.track, j.lang, j.stem) for j in jobs] == [
            ("fr", "fr", "8-01-run-l1s1"), ("fr", "fr", "8-01-run-l2s1"),
            ("en", "en", "8-01-run-l1s1-en"), ("en", "en", "8-01-run-l2s1-en")]
        assert jobs[2].text == "If I run it,"
        assert jobs[2].filename == "step-01-run-l1s1.en.mp3"

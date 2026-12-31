"""Which voices of a new episode were already said by an earlier one (no network: the scripts only)."""
import json
from pathlib import Path

from tuto_renderer.__main__ import main
from tuto_renderer.episode import load_episode
from tuto_renderer.reuse import earlier_episodes, reuse_report

ROOT = Path(__file__).resolve().parent.parent


def write(root, number, narration, english):
    name = f"{number}-test"
    band = {"left": {"type": "tutorials"}, "middle": {"type": "code", "lines": [""]}, "right": {"type": "doc"}}
    data = {"number": number, "slug": "test", "title": "T", "title_file": "t.txt",
            "steps": [{"id": "one", "narration": narration, "translations": {"en": english}, **band}]}
    folder = root / "episodes" / name
    folder.mkdir(parents=True)
    (folder / "episode.json").write_text(json.dumps(data), encoding="utf-8")
    return name


def test_only_the_episodes_with_a_smaller_number_are_earlier(tmp_path):
    for number in (10, 8, 9):
        write(tmp_path, number, ["Bonjour."], ["Hello."])
    assert [e.number for e in earlier_episodes(tmp_path, load_episode(tmp_path, "10-test"))] == [8, 9]


def test_the_exact_same_voices_are_reported_with_the_episode_that_said_them_first(tmp_path):
    write(tmp_path, 8, ["Au revoir.", "Une phrase."], ["Bye.", "A sentence."])
    write(tmp_path, 9, ["Au revoir.", "Une autre phrase."], ["Bye.", "Another sentence."])
    report = reuse_report(tmp_path, load_episode(tmp_path, "9-test"), ("en",))
    assert [(job.text, name) for job, name in report.reused] == [("Au revoir.", "8-test"), ("Bye.", "8-test")]
    assert [job.text for job in report.new] == ["Une autre phrase.", "Another sentence."]
    assert report.translation_mismatches == []


def test_the_same_french_line_translated_differently_is_reported(tmp_path):
    write(tmp_path, 8, ["Au revoir."], ["Bye."])
    write(tmp_path, 9, ["Au revoir."], ["Goodbye."])
    report = reuse_report(tmp_path, load_episode(tmp_path, "9-test"), ("en",))
    assert report.translation_mismatches == [("Au revoir.", "en", "Goodbye.", "Bye.", "8-test")]


def test_the_command_prints_the_report(tmp_path):
    write(tmp_path, 8, ["Au revoir."], ["Bye."])
    write(tmp_path, 9, ["Au revoir.", "Une autre."], ["Goodbye.", "Another."])
    lines = []
    assert main(["reuse"], {"EPISODE": "9-test", "LANGUAGES": "en"}, root=tmp_path, out=lines.append) == 0
    text = "\n".join(lines)
    assert "1 voice reused, 3 new" in text and "8-test" in text and "Au revoir." in text and "Bye." in text


def test_the_real_episodes_translate_the_same_lines_the_same_way():
    for folder in (ROOT / "episodes").iterdir():
        report = reuse_report(ROOT, load_episode(ROOT, folder.name), ("en",))
        assert report.translation_mismatches == [], folder.name

"""Titles and descriptions for YouTube, written with the video."""
import json
import shutil
from pathlib import Path

import pytest
import yaml

from tuto_renderer.episode import EpisodeError, load_episode
from tuto_renderer.youtube import LANGUAGES, description, write_metadata

ROOT = Path(__file__).resolve().parent.parent


def episode():
    return load_episode(ROOT, "8-conditions")


def starts(every=20.0):
    return {step.id: index * every for index, step in enumerate(episode().steps)}


def test_the_seven_languages_have_a_title_and_a_description(tmp_path):
    assert LANGUAGES == ("fr", "en", "es", "de", "it", "zh-Hans", "zh-Hant")
    paths = write_metadata(episode(), starts(), 400.0, tmp_path)
    assert [p.name for p in paths] == [f"{code}.txt" for code in LANGUAGES]
    for path in paths:
        title, blank, body = path.read_text(encoding="utf-8").split("\n", 2)
        assert 0 < len(title) <= 100 and blank == "" and len(body) <= 5000
        assert not set("<>") & set(title + body)
        assert "PHP" in title and "00:00" in body and "#PHP" in body


def test_the_chapters_have_the_time_of_their_step():
    text = description(episode(), "en", starts(), 400.0)
    wanted = episode().youtube["chapters"][1]
    seconds = int(starts()[wanted])
    assert f"{seconds // 60:02d}:{seconds % 60:02d} " in text


def test_chapters_closer_than_ten_seconds_are_left_out():
    text = description(episode(), "en", starts(every=2.0), 40.0)
    times = [int(line[:2]) * 60 + int(line[3:5]) for line in text.splitlines() if line[2:3] == ":"]
    assert not times or (times[0] == 0 and len(times) >= 3 and all(b - a >= 10 for a, b in zip(times, times[1:])))


@pytest.mark.parametrize("change, message", [
    (lambda y: y["languages"].pop("de"), "de"),
    (lambda y: y["languages"]["fr"].update(title="x" * 101), "title"),
    (lambda y: y["languages"]["fr"].update(description="a <b>"), "description"),
    (lambda y: y["languages"]["fr"]["chapters"].pop(), "chapters"),
    (lambda y: y["chapters"].__setitem__(1, "nope"), "nope"),
])
def test_wrong_metadata_is_refused(tmp_path, change, message):
    data = json.loads((ROOT / "episodes/8-conditions/episode.json").read_text(encoding="utf-8"))
    change(data["youtube"])
    folder = tmp_path / "episodes" / "8-conditions"
    folder.mkdir(parents=True)
    (folder / "episode.json").write_text(json.dumps(data), encoding="utf-8")
    shutil.copytree(ROOT / "assets" / "videos", tmp_path / "assets" / "videos")
    with pytest.raises(EpisodeError, match=message):
        load_episode(tmp_path, "8-conditions")


def test_the_workflow_uploads_the_titles_and_descriptions():
    workflow = yaml.safe_load((ROOT / ".github/workflows/render.yml").read_text(encoding="utf-8"))
    paths = [s.get("with", {}).get("path") for s in workflow["jobs"]["video"]["steps"]]
    assert "out/youtube/metadata" in paths


def test_every_description_points_to_the_link_of_episode_7():
    for language in LANGUAGES:
        text = description(episode(), language, starts(), 400.0)
        assert "lien-episode-7" in text and "LIEN" not in text, language


def _on_screen(name):
    """The documentation pages of an episode, read from its file, in the order they appear."""
    data = json.loads((ROOT / "episodes" / name / "episode.json").read_text(encoding="utf-8"))
    urls = [s["right"]["url"] for s in data["steps"] if s.get("right", {}).get("type") == "doc"]
    return ["https://www." + url for url in dict.fromkeys(urls)]


@pytest.mark.parametrize("name", ["8-conditions", "9-premiere-page-web"])
def test_every_description_links_each_documentation_page_once_towards_the_end(name):
    found = load_episode(ROOT, name)
    times = {step.id: 20.0 * index for index, step in enumerate(found.steps)}
    pages = _on_screen(name)
    assert pages
    for language in LANGUAGES:
        text = description(found, language, times, 400.0)
        lines = text.split("\n")
        assert [line for line in lines if line.startswith("https://")] == pages, language
        assert "{docs}" not in text
        assert lines.index(pages[0]) > max(i for i, line in enumerate(lines) if "lien-episode-" in line)
        assert lines[-1].startswith("#")  # the hashtags stay last


def test_a_description_without_the_documentation_links_is_refused(tmp_path):
    data = json.loads((ROOT / "episodes" / "8-conditions" / "episode.json").read_text(encoding="utf-8"))
    text = data["youtube"]["languages"]["es"]
    text["description"] = text["description"].replace("{docs}", "")
    folder = tmp_path / "episodes" / "8-conditions"
    folder.mkdir(parents=True)
    (folder / "episode.json").write_text(json.dumps(data), encoding="utf-8")
    shutil.copytree(ROOT / "assets" / "videos", tmp_path / "assets" / "videos")
    with pytest.raises(EpisodeError, match=r"es description.*\{docs\}"):
        load_episode(tmp_path, "8-conditions")

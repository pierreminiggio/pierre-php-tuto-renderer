"""Titles and descriptions for YouTube, written with the video."""
import json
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

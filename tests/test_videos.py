"""Another video that is mentioned is shown on screen: its thumbnail and its title."""
import json
import re
from pathlib import Path

import pytest

from tuto_renderer.episode import EpisodeError, load_episode, resolve_steps
from tuto_renderer.scenes import render_scene

ROOT = Path(__file__).resolve().parent.parent
EPISODES = ["8-conditions", "9-premiere-page-web"]


def test_the_titles_are_those_of_the_published_videos():
    videos = json.loads((ROOT / "assets" / "videos" / "videos.json").read_text(encoding="utf-8"))
    assert videos["1"]["title"] == "Comment installer PHP 8 - Apprendre PHP"
    assert videos["4"]["title"] == "Comment construire un string en PHP (Les 4 façons) - Apprendre PHP"
    assert videos["7"]["title"] == "PHP Ligne de commande - Récupérer l'entrée d'un utilisateur"
    assert all((ROOT / "assets" / "videos" / video["thumbnail"]).is_file() for video in videos.values())


@pytest.mark.parametrize("name, step_id, number, sentence", [
    ("8-conditions", "outro-input", 7, "J'ai posté un tutoriel à ce sujet"),
    ("9-premiere-page-web", "link-strings", 4, "Pour plus d'informations sur les chaînes"),
    ("9-premiere-page-web", "outro-install", 1, "Si PHP n'est pas encore installé"),
])
def test_the_card_is_on_screen_when_the_video_is_mentioned(name, step_id, number, sentence):
    episode = load_episode(ROOT, name)
    step = next(s for s in resolve_steps(episode) if s.id == step_id)
    assert step.narration[0].startswith(sentence)
    assert step.right == {"type": "video", "episode": number}
    html = render_scene(episode, step, "file:///fonts")
    title = episode.videos[number]["title"].replace("'", "&#x27;")
    assert title in html and 'src="data:image/jpeg;base64,' in html and 'data-target="video"' in html


@pytest.mark.parametrize("name", EPISODES)
def test_every_video_linked_in_a_description_is_shown(name):
    episode = load_episode(ROOT, name)
    shown = {s.right["episode"] for s in resolve_steps(episode) if s.right["type"] == "video"}
    for language, text in episode.youtube["languages"].items():
        assert {int(n) for n in re.findall(r"lien-episode-(\d+)", text["description"])} == shown, language


def _copy(tmp_path, change):
    data = json.loads((ROOT / "episodes" / "8-conditions" / "episode.json").read_text(encoding="utf-8"))
    change(data)
    folder = tmp_path / "episodes" / "8-conditions"
    folder.mkdir(parents=True)
    (folder / "episode.json").write_text(json.dumps(data), encoding="utf-8")
    videos = tmp_path / "assets" / "videos"
    videos.mkdir(parents=True)
    for source in (ROOT / "assets" / "videos").iterdir():
        (videos / source.name).write_bytes(source.read_bytes())


def test_a_linked_video_that_is_never_shown_is_refused(tmp_path):
    def change(data):
        for step in data["steps"]:
            if step.get("right", {}).get("type") == "video":
                del step["right"]

    _copy(tmp_path, change)
    with pytest.raises(EpisodeError, match="lien-episode-7 is linked but its video is never shown"):
        load_episode(tmp_path, "8-conditions")


def test_an_unknown_video_is_refused(tmp_path):
    def change(data):
        data["steps"][-1]["right"] = {"type": "video", "episode": 99}

    _copy(tmp_path, change)
    with pytest.raises(EpisodeError, match="video of episode 99.*videos.json"):
        load_episode(tmp_path, "8-conditions")

"""Episodes 10 to 12 must be valid, fit on screen and have a speakable English track."""
import json
from pathlib import Path

import pytest

from tuto_renderer.episode import load_episode, missing_translations, resolve_steps
from tuto_renderer.reuse import reuse_report
from tuto_renderer.scenes import MAX_CODE_COLUMNS, MAX_TERMINAL_COLUMNS, render_scene
from tuto_renderer.speech import ENGLISH_KEYWORDS
from tuto_renderer.voice import plan_jobs

ROOT = Path(__file__).resolve().parent.parent
NAMES = ("10-html-et-php", "11-tableaux", "12-boucles")


@pytest.mark.parametrize("name", NAMES)
def test_every_step_renders_and_fits_on_screen(name):
    episode = load_episode(ROOT, name)
    resolved = resolve_steps(episode)
    for s in resolved:
        assert 'data-band="middle"' in render_scene(episode, s, "file:///fonts"), s.id
        if s.middle["type"] == "code":
            assert all(len(line) <= MAX_CODE_COLUMNS for line in s.middle["lines"]), s.id
        else:
            for entry in s.middle["entries"]:
                assert len(entry["command"]) + 2 <= MAX_TERMINAL_COLUMNS, s.id
                assert all(len(line) <= MAX_TERMINAL_COLUMNS for line in entry.get("output", [])), s.id
    assert len({repr((s.left, s.middle, s.right)) for s in resolved}) == len(resolved)


@pytest.mark.parametrize("name", NAMES)
def test_the_script_follows_the_style_guide(name):
    episode = load_episode(ROOT, name)
    lines = [line for s in episode.steps for line in s.narration]
    assert lines[0].startswith("Et salut à toutes et à tous, c'est Pierre !")
    assert lines[-1] == "C'était Pierre, merci d'avoir regardé ce tuto, et je vous dis à la prochaine !"
    for line in lines:
        assert line.rstrip(' .,:!?"').split()[-1].strip('"') not in ENGLISH_KEYWORDS, line


@pytest.mark.parametrize("name", NAMES)
def test_the_english_track_is_complete_speakable_and_reuses_audio(name):
    episode = load_episode(ROOT, name)
    assert missing_translations(episode, ("en",)) == []
    for job in plan_jobs(episode, ("en",)):
        assert not any(symbol in job.text for symbol in "$=<>&|(){}[]"), job.text
    assert not reuse_report(ROOT, episode, ("en",)).translation_mismatches


@pytest.mark.parametrize("name", NAMES)
def test_a_new_episode_is_not_ready_to_be_posted(name):
    data = json.loads((ROOT / "episodes" / name / "episode.json").read_text(encoding="utf-8"))
    assert data["ready"] is False

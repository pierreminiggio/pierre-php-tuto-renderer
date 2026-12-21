import json
from pathlib import Path

import pytest

from tuto_renderer.episode import (
    EpisodeError,
    episode_dir,
    load_episode,
    parse_episode_name,
    resolve_steps,
)


def write_episode(root: Path, name: str, data: dict) -> None:
    folder = root / "episodes" / name
    folder.mkdir(parents=True)
    (folder / "episode.json").write_text(json.dumps(data), encoding="utf-8")


def minimal(**overrides) -> dict:
    data = {
        "number": 8,
        "slug": "conditions",
        "title": "Les conditions",
        "title_file": "Les conditions.txt",
        "steps": [
            {
                "id": "intro",
                "narration": ["J'ouvre un éditeur de code"],
                "left": {"type": "tutorials"},
                "middle": {"type": "code", "tabs": ["index.php"], "active_tab": "index.php", "lines": ["<?php"]},
                "right": {"type": "doc", "heading": "if"},
            },
            {"id": "second", "narration": ["Et je crée un fichier"], "middle": {"type": "terminal", "entries": []}},
        ],
    }
    data.update(overrides)
    return data


class TestEpisodeName:
    def test_valid_name(self):
        assert parse_episode_name("8-conditions") == (8, "conditions")

    def test_slug_with_dashes_and_digits(self):
        assert parse_episode_name("12-les-int-64") == (12, "les-int-64")

    @pytest.mark.parametrize(
        "name",
        ["", "conditions", "8", "8-", "-conditions", "08-conditions", "0-conditions", "8-Conditions",
         "8-con ditions", "8-conditions-", "8--conditions", "8-../x", "8-conditions\n", "a-b", "8_conditions"],
    )
    def test_invalid_names_are_refused(self, name):
        with pytest.raises(EpisodeError):
            parse_episode_name(name)

    def test_first_episode_of_this_repository_is_8(self):
        with pytest.raises(EpisodeError, match="at least 8"):
            parse_episode_name("7-old-one")


class TestLoadEpisode:
    def test_loads_a_valid_episode(self, tmp_path):
        write_episode(tmp_path, "8-conditions", minimal())
        episode = load_episode(tmp_path, "8-conditions")
        assert episode.number == 8
        assert episode.slug == "conditions"
        assert episode.name == "8-conditions"
        assert episode.title == "Les conditions"
        assert [step.id for step in episode.steps] == ["intro", "second"]
        assert episode.steps[0].narration == ["J'ouvre un éditeur de code"]

    def test_missing_episode_is_reported(self, tmp_path):
        with pytest.raises(EpisodeError, match="not found"):
            load_episode(tmp_path, "9-nothing")

    def test_invalid_json_is_reported(self, tmp_path):
        folder = tmp_path / "episodes" / "8-conditions"
        folder.mkdir(parents=True)
        (folder / "episode.json").write_text("{nope", encoding="utf-8")
        with pytest.raises(EpisodeError, match="not valid JSON"):
            load_episode(tmp_path, "8-conditions")

    def test_number_and_slug_must_match_the_folder_name(self, tmp_path):
        write_episode(tmp_path, "8-conditions", minimal(number=9))
        with pytest.raises(EpisodeError, match="does not match"):
            load_episode(tmp_path, "8-conditions")

    def test_all_problems_are_listed_at_once(self, tmp_path):
        data = minimal(title="")
        data["steps"][0]["narration"] = []
        data["steps"][1]["id"] = "intro"
        write_episode(tmp_path, "8-conditions", data)
        with pytest.raises(EpisodeError) as error:
            load_episode(tmp_path, "8-conditions")
        text = str(error.value)
        assert "title" in text
        assert "narration" in text
        assert "duplicate" in text

    def test_first_step_must_define_the_three_bands(self, tmp_path):
        data = minimal()
        del data["steps"][0]["right"]
        write_episode(tmp_path, "8-conditions", data)
        with pytest.raises(EpisodeError, match="first step.*right"):
            load_episode(tmp_path, "8-conditions")

    def test_unknown_band_type_is_refused(self, tmp_path):
        data = minimal()
        data["steps"][0]["left"] = {"type": "webcam"}
        write_episode(tmp_path, "8-conditions", data)
        with pytest.raises(EpisodeError, match="webcam"):
            load_episode(tmp_path, "8-conditions")

    def test_a_step_needs_at_least_one_step(self, tmp_path):
        write_episode(tmp_path, "8-conditions", minimal(steps=[]))
        with pytest.raises(EpisodeError, match="steps"):
            load_episode(tmp_path, "8-conditions")

    def test_step_ids_are_safe_file_names(self, tmp_path):
        data = minimal()
        data["steps"][0]["id"] = "../evil"
        write_episode(tmp_path, "8-conditions", data)
        with pytest.raises(EpisodeError, match="id"):
            load_episode(tmp_path, "8-conditions")


class TestResolveSteps:
    def test_a_missing_band_keeps_the_previous_state(self, tmp_path):
        write_episode(tmp_path, "8-conditions", minimal())
        resolved = resolve_steps(load_episode(tmp_path, "8-conditions"))
        assert resolved[1].left == {"type": "tutorials"}
        assert resolved[1].middle["type"] == "terminal"
        assert resolved[1].right == {"type": "doc", "heading": "if"}

    def test_resolved_steps_are_numbered_from_one(self, tmp_path):
        write_episode(tmp_path, "8-conditions", minimal())
        resolved = resolve_steps(load_episode(tmp_path, "8-conditions"))
        assert [step.index for step in resolved] == [1, 2]

    def test_states_are_independent_copies(self, tmp_path):
        write_episode(tmp_path, "8-conditions", minimal())
        resolved = resolve_steps(load_episode(tmp_path, "8-conditions"))
        resolved[1].left["type"] = "files"
        assert resolved[0].left["type"] == "tutorials"


def test_episode_dir(tmp_path):
    assert episode_dir(tmp_path, "8-conditions") == tmp_path / "episodes" / "8-conditions"

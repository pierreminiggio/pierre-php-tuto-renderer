import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
RENDER = ROOT / ".github" / "workflows" / "render.yml"


def load(path: Path) -> dict:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["on"] = data.pop(True, data.get("on"))  # PyYAML reads the key `on` as True
    return data


def steps(workflow: dict) -> list[dict]:
    return [step for job in workflow["jobs"].values() for step in job["steps"]]


def test_there_is_a_render_workflow():
    assert RENDER.is_file()


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_manual_trigger_only(path):
    assert list(load(path)["on"]) == ["workflow_dispatch"]


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_token_is_read_only(path):
    assert load(path)["permissions"] == {"contents": "read"}


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_no_expression_inside_run_scripts(path):
    for step in steps(load(path)):
        script = step.get("run", "")
        assert not re.search(r"\$\{\{\s*(inputs|secrets|github\.event)", script), step


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_actions_are_pinned_to_a_major_version(path):
    for step in steps(load(path)):
        if "uses" in step:
            assert re.fullmatch(r"[\w./-]+@v\d+", step["uses"]), step["uses"]


def test_the_voice_inputs():
    inputs = load(RENDER)["on"]["workflow_dispatch"]["inputs"]
    assert list(inputs) == ["episode", "voice", "upload_audio", "upload_video"]
    assert inputs["upload_video"]["type"] == "boolean" and inputs["upload_video"]["default"] is True
    assert inputs["voice"]["type"] == "boolean" and inputs["voice"]["default"] is True
    # plain audio of a public repository can be downloaded by any signed-in GitHub user
    assert inputs["upload_audio"]["type"] == "boolean" and inputs["upload_audio"]["default"] is False


def test_the_voice_step_gets_its_secrets_through_env():
    voice = next(s for s in steps(load(RENDER)) if s.get("run", "").strip() == "python -m tuto_renderer voice")
    assert voice["if"] == "inputs.voice"
    assert voice["env"]["GH_TOKEN"] == "${{ secrets.VOICE_GENERATOR_TOKEN }}"
    assert voice["env"]["VOICE_CLONER_REPO"] == "${{ secrets.VOICE_CLONER_REPO }}"
    assert voice["env"]["EPISODE"] == "${{ inputs.episode }}"


def test_audio_is_only_uploaded_when_asked():
    upload = [s for s in steps(load(RENDER)) if s.get("uses", "").startswith("actions/upload-artifact")][1]
    assert upload["if"] == "inputs.voice && inputs.upload_audio"
    assert upload["with"]["path"] == "out/audio"
    assert "${{ inputs.episode }}" in upload["with"]["name"]


def test_the_video_is_assembled_after_the_voices_and_uploaded():
    workflow_steps = steps(load(RENDER))
    names = [s.get("name", "").lower() for s in workflow_steps]
    commands = [s.get("run", "").strip() for s in workflow_steps]
    assert any("ffmpeg" in name for name in names)
    assert commands.index("python -m tuto_renderer voice") < commands.index("python -m tuto_renderer video")
    video = next(s for s in workflow_steps if s.get("run", "").strip() == "python -m tuto_renderer video")
    assert video["if"] == "inputs.voice"
    assert video["env"]["EPISODE"] == "${{ inputs.episode }}"
    upload = [s for s in workflow_steps if s.get("uses", "").startswith("actions/upload-artifact")][2]
    assert upload["if"] == "inputs.voice && inputs.upload_video"
    assert upload["with"]["path"] == "out/video/episode.mp4"
    assert "${{ inputs.episode }}" in upload["with"]["name"]


def test_the_episode_input():
    inputs = load(RENDER)["on"]["workflow_dispatch"]["inputs"]
    assert inputs["episode"]["required"] is True
    assert inputs["episode"]["type"] == "string"
    assert "[number]-[slug]" in inputs["episode"]["description"]


def test_episode_is_passed_through_env_to_validate_then_frames():
    workflow_steps = steps(load(RENDER))
    commands = [s["run"].strip() for s in workflow_steps if "run" in s]
    assert commands.index("python -m tuto_renderer validate") < commands.index("python -m tuto_renderer frames")
    for step in workflow_steps:
        if step.get("run", "").startswith("python -m tuto_renderer"):
            assert step["env"]["EPISODE"] == "${{ inputs.episode }}"


def test_validation_happens_before_anything_heavy():
    names = [s.get("name", "") for s in steps(load(RENDER))]
    uses = [s.get("uses", "") for s in steps(load(RENDER))]
    validate = next(i for i, s in enumerate(steps(load(RENDER))) if s.get("run", "").strip().endswith("validate"))
    upload = next(i for i, u in enumerate(uses) if u.startswith("actions/upload-artifact"))
    assert validate < upload
    assert names[validate]


def test_frames_are_uploaded_as_an_artifact_named_after_the_episode():
    upload = next(s for s in steps(load(RENDER)) if s.get("uses", "").startswith("actions/upload-artifact"))
    assert "${{ inputs.episode }}" in upload["with"]["name"]
    assert upload["with"]["path"] == "out/frames"
    assert upload["with"]["if-no-files-found"] == "error"


def test_readme_documents_the_workflow_input():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "Render episode" in readme and "[number]-[slug]" in readme
    for name in ("`episode`", "`voice`", "`upload_audio`", "`upload_video`", "VOICE_GENERATOR_TOKEN", "VOICE_CLONER_REPO"):
        assert name in readme, name


@pytest.mark.skipif(shutil.which("actionlint") is None, reason="actionlint not installed")
def test_actionlint():
    result = subprocess.run(["actionlint", *map(str, WORKFLOWS)], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr

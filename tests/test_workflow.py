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


def jobs(workflow=None):
    return (workflow or load(RENDER))["jobs"]


def commands(job: dict) -> list[str]:
    return [step.get("run", "").strip() for step in job["steps"]]


def uploads(job: dict) -> list[dict]:
    return [s for s in job["steps"] if s.get("uses", "").startswith("actions/upload-artifact")]


def test_the_work_is_split_in_three_jobs():
    assert list(jobs()) == ["prepare", "voice", "video"]
    assert jobs()["voice"]["needs"] == "prepare"
    assert jobs()["video"]["needs"] == ["prepare", "voice"]


def test_each_voice_is_its_own_job_that_can_be_re_run_alone():
    voice = jobs()["voice"]
    assert voice["if"] == "inputs.voice"
    assert voice["strategy"]["fail-fast"] is False
    assert voice["strategy"]["matrix"] == {"segment": "${{ fromJSON(needs.prepare.outputs.segments) }}"}
    assert "${{ matrix.segment }}" in voice["name"]
    assert jobs()["prepare"]["outputs"] == {"segments": "${{ steps.plan.outputs.segments }}"}
    plan = next(s for s in jobs()["prepare"]["steps"] if s.get("id") == "plan")
    assert plan["run"].strip() == "python -m tuto_renderer plan" and "if" not in plan


def test_the_voice_job_gets_its_secrets_and_its_segment_through_env():
    step = next(s for s in jobs()["voice"]["steps"] if s.get("run", "").strip() == "python -m tuto_renderer voice")
    assert step["env"]["GH_TOKEN"] == "${{ secrets.VOICE_GENERATOR_TOKEN }}"
    assert step["env"]["VOICE_CLONER_REPO"] == "${{ secrets.VOICE_CLONER_REPO }}"
    assert step["env"]["SEGMENT"] == "${{ matrix.segment }}"
    assert step["env"]["EPISODE"] == "${{ inputs.episode }}"


def test_the_frames_are_shared_with_the_video_job_through_an_artifact():
    prepare, video = jobs()["prepare"], jobs()["video"]
    frames = uploads(prepare)[0]
    assert "${{ inputs.episode }}" in frames["with"]["name"]
    assert {"out/frames", "out/states", "out/animation.json"} <= set(frames["with"]["path"].split())
    download = next(s for s in video["steps"] if s.get("uses", "").startswith("actions/download-artifact"))
    assert download["with"] == {"name": frames["with"]["name"], "path": "out"}


def test_the_audio_is_collected_then_the_video_assembled_and_uploaded():
    video = jobs()["video"]
    run = commands(video)
    assert run.index("python -m tuto_renderer collect") < run.index("python -m tuto_renderer video")
    collect = next(s for s in video["steps"] if s.get("run", "").strip() == "python -m tuto_renderer collect")
    assert collect["env"]["GH_TOKEN"] == "${{ secrets.VOICE_GENERATOR_TOKEN }}"
    assert collect["env"]["VOICE_CLONER_REPO"] == "${{ secrets.VOICE_CLONER_REPO }}"
    assert any("ffmpeg" in s.get("name", "").lower() for s in video["steps"])
    audio, final = uploads(video)
    # plain audio of a public repository can be downloaded by any signed-in GitHub user
    assert audio["if"] == "inputs.upload_audio" and audio["with"]["path"] == "out/audio"
    assert final["if"] == "inputs.upload_video" and final["with"]["path"] == "out/video/episode.mp4"
    assert "${{ inputs.episode }}" in final["with"]["name"]


def test_the_episode_input():
    inputs = load(RENDER)["on"]["workflow_dispatch"]["inputs"]
    assert inputs["episode"]["required"] is True
    assert inputs["episode"]["type"] == "string"
    assert "[number]-[slug]" in inputs["episode"]["description"]


def test_episode_is_passed_through_env_to_every_command():
    for job in jobs().values():
        for step in job["steps"]:
            if step.get("run", "").startswith("python -m tuto_renderer"):
                assert step["env"]["EPISODE"] == "${{ inputs.episode }}"


def test_validation_happens_before_anything_heavy():
    prepare = commands(jobs()["prepare"])
    assert prepare.index("python -m tuto_renderer validate") < prepare.index("python -m tuto_renderer frames")
    assert prepare.index("python -m tuto_renderer validate") < prepare.index("python -m tuto_renderer plan")


def test_readme_documents_the_workflow_input():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "Render episode" in readme and "[number]-[slug]" in readme
    for name in ("`episode`", "`voice`", "`upload_audio`", "`upload_video`", "VOICE_GENERATOR_TOKEN", "VOICE_CLONER_REPO",
                 "Re-run failed jobs"):
        assert name in readme, name


@pytest.mark.skipif(shutil.which("actionlint") is None, reason="actionlint not installed")
def test_actionlint():
    result = subprocess.run(["actionlint", *map(str, WORKFLOWS)], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr

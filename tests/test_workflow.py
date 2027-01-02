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


def test_the_inputs():
    inputs = load(RENDER)["on"]["workflow_dispatch"]["inputs"]
    assert list(inputs) == ["episode", "languages", "voice", "regenerate", "approve", "upload_video"]
    assert inputs["languages"]["type"] == "string" and inputs["languages"]["default"] == "en"
    assert inputs["upload_video"]["type"] == "boolean" and inputs["upload_video"]["default"] is True
    assert inputs["voice"]["type"] == "boolean" and inputs["voice"]["default"] is True
    assert inputs["regenerate"]["type"] == "string" and inputs["regenerate"]["required"] is False
    # approving is a deliberate act: never by default
    assert inputs["approve"]["type"] == "boolean" and inputs["approve"]["default"] is False


def jobs(workflow=None):
    return (workflow or load(RENDER))["jobs"]


def commands(job: dict) -> list[str]:
    return [step.get("run", "").strip() for step in job["steps"]]


def uploads(job: dict) -> list[dict]:
    return [s for s in job["steps"] if s.get("uses", "").startswith("actions/upload-artifact")]


def step_running(job: dict, command: str) -> dict:
    return next(s for s in job["steps"] if s.get("run", "").strip() == f"python -m tuto_renderer {command}")


SECRETS = {"GH_TOKEN": "${{ secrets.VOICE_GENERATOR_TOKEN }}", "VOICE_CLONER_REPO": "${{ secrets.VOICE_CLONER_REPO }}"}


def test_the_work_is_split_in_four_jobs():
    assert list(jobs()) == ["prepare", "voice", "store", "video"]
    assert jobs()["voice"]["needs"] == "prepare"
    assert jobs()["store"]["needs"] == ["prepare", "voice"]
    assert jobs()["video"]["needs"] == ["prepare", "store"]


def test_the_plan_reads_the_cache_and_gives_the_batches():
    prepare = jobs()["prepare"]
    assert prepare["outputs"] == {"batches": "${{ steps.plan.outputs.batches }}"}
    plan = step_running(prepare, "plan")
    assert plan["id"] == "plan" and "if" not in plan
    assert {k: plan["env"][k] for k in SECRETS} == SECRETS
    assert plan["env"]["REGENERATE"] == "${{ inputs.regenerate }}"
    assert plan["env"]["VOICE"] == "${{ inputs.voice }}"
    assert plan["env"]["GITHUB_RUN_ID"] == "${{ github.run_id }}"


def test_each_batch_of_voices_is_its_own_job_that_can_be_re_run_alone():
    voice = jobs()["voice"]
    assert voice["if"] == "${{ inputs.voice && needs.prepare.outputs.batches != '[]' }}"
    assert voice["strategy"]["fail-fast"] is False
    assert voice["strategy"]["matrix"] == {"batch": "${{ fromJSON(needs.prepare.outputs.batches) }}"}
    assert "${{ matrix.batch.name }}" in voice["name"]
    step = step_running(voice, "voice")
    assert {k: step["env"][k] for k in SECRETS} == SECRETS
    assert step["env"]["BATCH"] == "${{ toJSON(matrix.batch) }}"


def test_the_store_job_runs_even_when_the_voices_were_skipped_but_not_when_one_failed():
    store = jobs()["store"]
    assert store["if"] == "${{ !failure() && !cancelled() }}"
    assert store["outputs"] == {"pending": "${{ steps.store.outputs.pending }}"}
    step = step_running(store, "store")
    assert step["id"] == "store"
    assert {k: step["env"][k] for k in SECRETS} == SECRETS
    assert step["env"]["BATCHES"] == "${{ needs.prepare.outputs.batches }}"
    assert step["env"]["REGENERATE"] == "${{ inputs.regenerate }}"
    assert step["env"]["APPROVE"] == "${{ inputs.approve }}"
    assert any("ffmpeg" in s.get("name", "").lower() for s in store["steps"])  # for the tail warnings


def test_the_video_is_built_even_when_voices_are_not_approved_yet():
    video = jobs()["video"]
    assert video["if"] == "${{ !failure() && !cancelled() }}"
    assert step_running(video, "video")["env"]["BATCHES"] == "${{ needs.prepare.outputs.batches }}"
    run = commands(video)
    assert run.index("python -m tuto_renderer fetch") < run.index("python -m tuto_renderer video")
    fetch = step_running(video, "fetch")
    assert {k: fetch["env"][k] for k in SECRETS} == SECRETS
    assert any("ffmpeg" in s.get("name", "").lower() for s in video["steps"])
    final, tracks, subtitles, metadata = uploads(video)
    assert final["if"] == "inputs.upload_video" and final["with"]["path"] == "out/video/episode.mp4"
    # the audio tracks hold the voice, like the video: same switch
    assert tracks["if"] == "inputs.upload_video && inputs.languages != ''"
    assert tracks["with"]["path"] == "out/youtube/audio-tracks"
    assert "if" not in subtitles and subtitles["with"]["path"] == "out/youtube/subtitles"
    assert all("${{ inputs.episode }}" in step["with"]["name"] for step in (final, tracks, subtitles, metadata))


def test_the_frames_are_shared_with_the_video_job_through_an_artifact():
    prepare, video = jobs()["prepare"], jobs()["video"]
    frames = uploads(prepare)[0]
    assert "${{ inputs.episode }}" in frames["with"]["name"]
    assert {"out/frames", "out/states", "out/animation.json"} <= set(frames["with"]["path"].split())
    download = next(s for s in video["steps"] if s.get("uses", "").startswith("actions/download-artifact"))
    assert download["with"] == {"name": frames["with"]["name"], "path": "out"}


def test_the_store_job_publishes_the_status_of_the_voices():
    store = jobs()["store"]
    assert step_running(store, "store")["env"]["OUT_DIR"] == "out"
    (status,) = uploads(store)
    assert status["with"] == {"name": "status-${{ inputs.episode }}", "path": "out/status/status.json",
                              "if-no-files-found": "error"}


def test_the_frames_artifact_is_deleted_once_the_video_is_built():
    # it has sub-folders, which the content manager's artifact downloader cannot extract
    video = jobs()["video"]
    assert video["permissions"] == {"contents": "read", "actions": "write"}
    last = video["steps"][-1]
    assert "frames-$EPISODE" in last["run"] and "-X DELETE" in last["run"]
    assert last["env"]["EPISODE"] == "${{ inputs.episode }}"
    assert last["env"]["GH_TOKEN"] == "${{ github.token }}"
    assert all("permissions" not in job for name, job in jobs().items() if name != "video")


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
                if not step["run"].strip().endswith("frames"):
                    assert step["env"]["LANGUAGES"] == "${{ inputs.languages }}", step


def test_validation_happens_before_anything_heavy():
    prepare = commands(jobs()["prepare"])
    assert prepare.index("python -m tuto_renderer validate") < prepare.index("python -m tuto_renderer frames")
    assert prepare.index("python -m tuto_renderer validate") < prepare.index("python -m tuto_renderer plan")


def test_readme_documents_the_workflow_input():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "Render episode" in readme and "[number]-[slug]" in readme
    for name in ("`episode`", "`languages`", "`voice`", "`regenerate`", "`approve`", "`upload_video`", "VOICE_GENERATOR_TOKEN",
                 "VOICE_CLONER_REPO", "Re-run failed jobs", "voice-cache", "review.html"):
        assert name in readme, name


@pytest.mark.skipif(shutil.which("actionlint") is None, reason="actionlint not installed")
def test_actionlint():
    result = subprocess.run(["actionlint", *map(str, WORKFLOWS)], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr

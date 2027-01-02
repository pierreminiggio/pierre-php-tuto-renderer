import json
from pathlib import Path

from tuto_renderer.__main__ import main


def write_episode(root: Path) -> None:
    folder = root / "episodes" / "8-conditions"
    folder.mkdir(parents=True)
    data = {
        "number": 8, "slug": "conditions", "title": "Les conditions", "title_file": "Les conditions.txt",
        "steps": [{"id": "intro", "narration": ["a"], "left": {"type": "tutorials"},
                   "middle": {"type": "code", "tabs": ["index.php"], "active_tab": "index.php", "lines": ["<?php"]},
                   "right": {"type": "doc", "heading": "if"}}],
    }
    (folder / "episode.json").write_text(json.dumps(data), encoding="utf-8")


def fake_runner(argv):
    target = next(a for a in argv if a.startswith("--screenshot=")).split("=", 1)[1]
    Path(target).write_bytes(b"png")
    return 0


def fake_dumper(argv):
    return '<script type="application/json" id="geometry">{}</script>'


def run(command, env, root, lines):
    return main([command], env, root=root, runner=fake_runner, chrome="chrome", dumper=fake_dumper, out=lines.append)


def test_validate_ok(tmp_path):
    write_episode(tmp_path)
    lines = []
    assert run("validate", {"EPISODE": "8-conditions"}, tmp_path, lines) == 0
    assert any("8-conditions" in line for line in lines)


def test_validate_reports_every_problem(tmp_path):
    lines = []
    assert run("validate", {"EPISODE": "Conditions"}, tmp_path, lines) == 1
    assert lines and all(line.startswith("::error::") for line in lines)


def test_validate_unknown_episode(tmp_path):
    lines = []
    assert run("validate", {"EPISODE": "9-nothing"}, tmp_path, lines) == 1
    assert "not found" in lines[0]


def test_missing_episode_variable(tmp_path):
    lines = []
    assert run("validate", {}, tmp_path, lines) == 1
    assert "EPISODE" in lines[0]


def test_frames_are_written_and_summarized(tmp_path):
    write_episode(tmp_path)
    summary = tmp_path / "summary.md"
    env = {"EPISODE": "8-conditions", "OUT_DIR": str(tmp_path / "out"), "GITHUB_STEP_SUMMARY": str(summary)}
    lines = []
    assert run("frames", env, tmp_path, lines) == 0
    assert (tmp_path / "out" / "frames" / "step-01-intro.png").is_file()
    text = summary.read_text(encoding="utf-8")
    assert "8-conditions" in text and "1 frame" in text


def test_frames_failure_is_an_error_line(tmp_path):
    write_episode(tmp_path)
    lines = []
    code = main(["frames"], {"EPISODE": "8-conditions", "OUT_DIR": str(tmp_path / "out")}, root=tmp_path,
                runner=lambda argv: 1, chrome="chrome", out=lines.append)
    assert code == 1
    assert lines[0].startswith("::error::")


def test_usage(tmp_path):
    lines = []
    assert main([], {}, root=tmp_path, out=lines.append) == 2
    assert main(["nope"], {}, root=tmp_path, out=lines.append) == 2


def test_frames_with_a_relative_out_dir_like_the_workflow(monkeypatch, tmp_path):
    write_episode(tmp_path)
    monkeypatch.chdir(tmp_path)
    lines = []
    code = main(["frames"], {"EPISODE": "8-conditions", "OUT_DIR": "out"}, root=Path.cwd(),
                runner=fake_runner, chrome="chrome", dumper=fake_dumper, out=lines.append)
    assert code == 0, lines
    assert (tmp_path / "out" / "frames" / "step-01-intro.png").is_file()



from tests.test_voice_batches import Fake  # noqa: E402
from tuto_renderer.cache import CACHE_BRANCH, VoiceCache, cache_key  # noqa: E402
from tuto_renderer.episode import load_episode  # noqa: E402
from tuto_renderer.voice import DEFAULT_VOICE, plan_jobs  # noqa: E402

SECRETS = {"GH_TOKEN": "tok", "VOICE_CLONER_REPO": "owner/private-repo"}
STEM = "8-01-intro-l1s1"
BATCH = "8-conditions-r77-batch-01"


def the_job(root):
    return plan_jobs(load_episode(root, "8-conditions"))[0]


def the_key(root, voice=DEFAULT_VOICE):
    return cache_key(the_job(root), voice)


def index_of(github):
    return json.loads(github.branches[CACHE_BRANCH]["index.json"])["entries"]


def seed(github, root, status="approved", audio=b"cached"):
    key = the_key(root)
    github.branches[CACHE_BRANCH] = {
        "index.json": json.dumps({"version": 1, "entries": {key: {"status": status}}}).encode(),
        f"audio/{key}.mp3": audio,
    }
    return key


class TestPlanCommand:
    ENV = {"EPISODE": "8-conditions", **SECRETS, "GITHUB_RUN_ID": "77"}

    def test_what_is_not_cached_is_planned_in_batches_of_the_run(self, tmp_path):
        write_episode(tmp_path)
        output = tmp_path / "output.txt"
        lines = []
        code = main(["plan"], {**self.ENV, "GITHUB_OUTPUT": str(output)}, root=tmp_path, github=Fake(),
                    out=lines.append)
        assert code == 0, lines
        text = output.read_text(encoding="utf-8")
        assert text.startswith("batches=")
        assert json.loads(text.split("=", 1)[1]) == [{"name": BATCH, "stems": [STEM]}]
        assert lines[0] == "::add-mask::owner/private-repo"
        assert any("1 to generate" in line for line in lines)

    def test_a_cached_voice_is_not_planned_again(self, tmp_path):
        write_episode(tmp_path)
        github = Fake()
        seed(github, tmp_path, status="pending")
        output = tmp_path / "output.txt"
        lines = []
        code = main(["plan"], {**self.ENV, "GITHUB_OUTPUT": str(output)}, root=tmp_path, github=github,
                    out=lines.append)
        assert code == 0, lines
        assert output.read_text(encoding="utf-8") == "batches=[]\n"
        assert any("0 to generate" in line for line in lines)

    def test_a_voice_to_regenerate_is_planned_even_if_cached(self, tmp_path):
        write_episode(tmp_path)
        github = Fake()
        seed(github, tmp_path)
        output = tmp_path / "output.txt"
        env = {**self.ENV, "GITHUB_OUTPUT": str(output), "REGENERATE": f" {STEM},\n"}
        assert main(["plan"], env, root=tmp_path, github=github, out=lambda m: None) == 0
        assert json.loads(output.read_text(encoding="utf-8").split("=", 1)[1])[0]["stems"] == [STEM]

    def test_an_unknown_segment_to_regenerate_is_an_error(self, tmp_path):
        write_episode(tmp_path)
        lines = []
        env = {**self.ENV, "REGENERATE": "8-09-nope-l1s1"}
        assert main(["plan"], env, root=tmp_path, github=Fake(), out=lines.append) == 1
        assert any(line.startswith("::error::") and "8-09-nope-l1s1" in line for line in lines)

    def test_without_the_voice_nothing_is_planned_and_no_secret_is_needed(self, tmp_path):
        write_episode(tmp_path)
        output = tmp_path / "output.txt"
        env = {"EPISODE": "8-conditions", "VOICE": "false", "GITHUB_OUTPUT": str(output)}
        assert main(["plan"], env, root=tmp_path, out=lambda m: None) == 0
        assert output.read_text(encoding="utf-8") == "batches=[]\n"

    def test_missing_secrets(self, tmp_path):
        write_episode(tmp_path)
        for missing in ("GH_TOKEN", "VOICE_CLONER_REPO"):
            env = {k: v for k, v in self.ENV.items() if k != missing}
            lines = []
            assert main(["plan"], env, root=tmp_path, out=lines.append) == 1
            assert any(missing in line and line.startswith("::error::") for line in lines)

    def test_an_invalid_episode_is_an_error(self, tmp_path):
        lines = []
        assert main(["plan"], {**self.ENV, "EPISODE": "8-nope"}, root=tmp_path, github=Fake(),
                    out=lines.append) == 1
        assert any(line.startswith("::error::") for line in lines)

    def test_a_corrupt_cache_index_is_an_error(self, tmp_path):
        write_episode(tmp_path)
        github = Fake()
        github.branches[CACHE_BRANCH] = {"index.json": b"{nope"}
        lines = []
        assert main(["plan"], self.ENV, root=tmp_path, github=github, out=lines.append) == 1
        assert any(line.startswith("::error::") and "index" in line for line in lines)

    def test_a_matrix_is_limited_to_256_jobs(self, tmp_path):
        folder = tmp_path / "episodes" / "8-many"
        folder.mkdir(parents=True)
        steps = [{"id": f"s{n}", "narration": [f"phrase {n}"], "left": {"type": "tutorials"}, "middle": {
            "type": "code", "tabs": ["a.php"], "active_tab": "a.php", "lines": ["<?php"]}, "right": {
            "type": "doc", "heading": "if"}} for n in range(2600)]
        data = {"number": 8, "slug": "many", "title": "t", "title_file": "t.txt", "steps": steps}
        (folder / "episode.json").write_text(json.dumps(data), encoding="utf-8")
        lines = []
        assert main(["plan"], {**self.ENV, "EPISODE": "8-many"}, root=tmp_path, github=Fake(),
                    out=lines.append) == 1
        assert any("256" in line for line in lines)


class TestVoiceCommand:
    PAYLOAD = json.dumps({"name": BATCH, "stems": [STEM]})
    ENV = {"EPISODE": "8-conditions", **SECRETS, "BATCH": PAYLOAD}

    def test_missing_settings(self, tmp_path):
        write_episode(tmp_path)
        for missing in ("GH_TOKEN", "VOICE_CLONER_REPO"):
            env = {k: v for k, v in self.ENV.items() if k != missing}
            lines = []
            assert main(["voice"], env, root=tmp_path, out=lines.append) == 1
            assert any(missing in line and line.startswith("::error::") for line in lines)

    def test_the_private_repository_name_is_masked_first(self, tmp_path):
        write_episode(tmp_path)
        lines = []
        main(["voice"], self.ENV, root=tmp_path, github=Fake(), sleep=lambda s: None, out=lines.append)
        assert lines[0] == "::add-mask::owner/private-repo"
        assert all("owner/private-repo" not in line for line in lines[1:])

    def test_the_batch_is_generated_in_one_run_and_stays_in_the_private_release(self, tmp_path):
        write_episode(tmp_path)
        github = Fake()
        lines = []
        code = main(["voice"], self.ENV, root=tmp_path, github=github, sleep=lambda s: None, out=lines.append)
        assert code == 0, lines
        assert [c for c in github.calls if c[0] == "dispatch"] == [("dispatch", BATCH, "pierreminiggio/voice-generator",
                                                                    "generate-batch.yml", "main")]
        assert any("1/1 audio ready" in line for line in lines)
        assert len(github.releases) == 1  # the release is kept until the store job has read it

    def test_the_voice_and_the_ref_can_be_chosen(self, tmp_path):
        write_episode(tmp_path)
        github = Fake()
        env = {**self.ENV, "VOICE_NAME": "paul", "VOICE_GENERATOR_REF": "dev"}
        assert main(["voice"], env, root=tmp_path, github=github, sleep=lambda s: None, out=lambda m: None) == 0
        assert github.inputs[BATCH]["voice"] == "paul"
        assert ("dispatch", BATCH, "pierreminiggio/voice-generator", "generate-batch.yml", "dev") in github.calls

    def test_without_a_batch_nothing_is_dispatched(self, tmp_path):
        write_episode(tmp_path)
        github = Fake()
        lines = []
        env = {k: v for k, v in self.ENV.items() if k != "BATCH"}
        assert main(["voice"], env, root=tmp_path, github=github, out=lines.append) == 1
        assert github.calls == [] and any("BATCH" in line for line in lines)

    def test_an_unreadable_or_unknown_batch_is_refused_before_anything_is_dispatched(self, tmp_path):
        write_episode(tmp_path)
        for payload in ("{nope", json.dumps({"name": BATCH, "stems": ["8-09-x-l1s1"]}), json.dumps(["a"])):
            github = Fake()
            lines = []
            assert main(["voice"], {**self.ENV, "BATCH": payload}, root=tmp_path, github=github,
                        out=lines.append) == 1
            assert github.calls == [] and any(line.startswith("::error::") for line in lines)

    def test_a_failed_item_is_shown_in_the_log_and_fails_the_command(self, tmp_path):
        write_episode(tmp_path)
        lines = []
        code = main(["voice"], self.ENV, root=tmp_path, github=Fake(failing=[STEM]), sleep=lambda s: None,
                    out=lines.append)
        assert code == 1
        assert any(STEM in line and "RuntimeError: boom" in line for line in lines)

    def test_a_failing_dispatch_is_an_error_line(self, tmp_path):
        write_episode(tmp_path)
        lines = []
        code = main(["voice"], self.ENV, root=tmp_path, github=Fake(fail_dispatch=BATCH), sleep=lambda s: None,
                    out=lines.append)
        assert code == 1 and any(line.startswith("::error::") for line in lines)


class TestStoreCommand:
    PAYLOADS = json.dumps([{"name": BATCH, "stems": [STEM]}])
    ENV = {"EPISODE": "8-conditions", **SECRETS, "BATCHES": PAYLOADS}

    def run_store(self, tmp_path, github, **extra):
        output, summary = tmp_path / "output.txt", tmp_path / "summary.md"
        env = {**self.ENV, "GITHUB_OUTPUT": str(output), "GITHUB_STEP_SUMMARY": str(summary), **extra}
        lines = []
        code = main(["store"], env, root=tmp_path, github=github, out=lines.append)
        return code, lines, output, summary

    def generated(self, github):
        github.add_release(BATCH, 2000, [STEM])

    def test_a_new_voice_is_cached_as_pending_and_goes_to_the_review(self, tmp_path):
        write_episode(tmp_path)
        github = Fake()
        self.generated(github)
        code, lines, output, summary = self.run_store(tmp_path, github)
        assert code == 0, lines
        key = the_key(tmp_path)
        assert lines[0] == "::add-mask::owner/private-repo"
        assert index_of(github)[key]["status"] == "pending"
        assert github.branches[CACHE_BRANCH][f"audio/{key}.mp3"] == f"audio-{STEM}-2000".encode()
        assert "review/8-conditions.zip" in github.branches[CACHE_BRANCH]
        assert output.read_text(encoding="utf-8") == "pending=1\n"
        text = summary.read_text(encoding="utf-8")
        assert "voice-cache" in text and "review/8-conditions.zip" in text and "regenerate" in text
        assert "owner/private-repo" not in text and all("owner/private-repo" not in l for l in lines[1:])

    def test_the_review_bundle_holds_the_page_and_the_audio_of_the_pending_voices(self, tmp_path):
        import io
        import zipfile
        write_episode(tmp_path)
        github = Fake()
        self.generated(github)
        self.run_store(tmp_path, github)
        bundle = zipfile.ZipFile(io.BytesIO(github.branches[CACHE_BRANCH]["review/8-conditions.zip"]))
        assert sorted(bundle.namelist()) == ["audio/" + STEM + ".mp3", "review.html", "review.json"]

    def status(self, tmp_path):
        return json.loads((tmp_path / "out" / "status" / "status.json").read_text(encoding="utf-8"))

    def test_the_status_says_how_many_voices_are_still_pending(self, tmp_path):
        write_episode(tmp_path)
        github = Fake()
        self.generated(github)
        code, lines, _, _ = self.run_store(tmp_path, github, OUT_DIR=str(tmp_path / "out"))
        assert code == 0, lines
        assert self.status(tmp_path) == {"episode": "8-conditions", "pending": 1}

    def test_the_status_says_zero_when_every_voice_is_approved(self, tmp_path):
        write_episode(tmp_path)
        github = Fake()
        seed(github, tmp_path)
        code, lines, _, _ = self.run_store(tmp_path, github, BATCHES="[]", OUT_DIR=str(tmp_path / "out"))
        assert code == 0, lines
        assert self.status(tmp_path) == {"episode": "8-conditions", "pending": 0}

    def review_rows(self, github):
        import io
        import re
        import zipfile
        bundle = zipfile.ZipFile(io.BytesIO(github.branches[CACHE_BRANCH]["review/8-conditions.zip"]))
        page = bundle.read("review.html").decode("utf-8")
        data = re.search(r'<script type="application/json" id="data">(.*?)</script>', page, re.S).group(1)
        return [(row["new"], row["approved"]) for row in json.loads(data)["items"]]

    def test_the_review_says_that_a_voice_of_this_run_is_new(self, tmp_path):
        write_episode(tmp_path)
        github = Fake()
        self.generated(github)
        self.run_store(tmp_path, github)
        assert self.review_rows(github) == [(True, False)]

    def test_the_review_says_that_a_pending_voice_of_an_earlier_run_comes_from_the_cache(self, tmp_path):
        write_episode(tmp_path)
        github = Fake()
        seed(github, tmp_path, status="pending")
        self.run_store(tmp_path, github, BATCHES="[]")
        assert self.review_rows(github) == [(False, False)]

    def test_the_releases_are_deleted_once_the_audio_is_in_the_cache(self, tmp_path):
        write_episode(tmp_path)
        github = Fake()
        self.generated(github)
        code, lines, *_ = self.run_store(tmp_path, github)
        assert code == 0, lines
        assert github.releases == {} and github.commits  # saved before deleting

    def test_releases_that_cannot_be_deleted_are_an_error_to_fix_by_hand(self, tmp_path):
        write_episode(tmp_path)
        github = Fake(fail_delete=True)
        self.generated(github)
        code, lines, *_ = self.run_store(tmp_path, github)
        assert code == 1
        assert any(line.startswith("::error::") and "delete it by hand" in line for line in lines)

    def test_a_failed_batch_saves_nothing_and_keeps_the_releases(self, tmp_path):
        write_episode(tmp_path)
        github = Fake()
        lines = []
        code, lines, output, _ = self.run_store(tmp_path, github)
        assert code == 1 and github.commits == []
        assert any(line.startswith("::error::") and STEM in line for line in lines)

    def test_approve_approves_the_other_pending_voices(self, tmp_path):
        write_episode(tmp_path)
        github = Fake()
        key = seed(github, tmp_path, status="pending")
        code, lines, output, _ = self.run_store(tmp_path, github, BATCHES="[]", APPROVE="true")
        assert code == 0, lines
        assert index_of(github)[key]["status"] == "approved"
        assert output.read_text(encoding="utf-8") == "pending=0\n"

    def test_without_approve_a_pending_voice_stays_pending(self, tmp_path):
        write_episode(tmp_path)
        github = Fake()
        key = seed(github, tmp_path, status="pending")
        code, lines, output, _ = self.run_store(tmp_path, github, BATCHES="[]", APPROVE="false")
        assert code == 0, lines
        assert index_of(github)[key]["status"] == "pending"
        assert output.read_text(encoding="utf-8") == "pending=1\n"

    def test_a_regenerated_voice_is_pending_again_even_with_approve(self, tmp_path):
        write_episode(tmp_path)
        github = Fake()
        key = seed(github, tmp_path)
        self.generated(github)
        code, lines, output, _ = self.run_store(tmp_path, github, REGENERATE=STEM, APPROVE="true")
        assert code == 0, lines
        assert index_of(github)[key]["status"] == "pending"
        assert github.branches[CACHE_BRANCH][f"audio/{key}.mp3"] == f"audio-{STEM}-2000".encode()
        assert output.read_text(encoding="utf-8") == "pending=1\n"

    def test_when_everything_is_approved_there_is_nothing_to_save(self, tmp_path):
        write_episode(tmp_path)
        github = Fake()
        seed(github, tmp_path)
        code, lines, output, _ = self.run_store(tmp_path, github, BATCHES="[]")
        assert code == 0, lines
        assert github.commits == [] and output.read_text(encoding="utf-8") == "pending=0\n"

    def test_a_pending_voice_that_is_not_in_the_cache_is_an_error(self, tmp_path):
        write_episode(tmp_path)
        github = Fake()
        code, lines, *_ = self.run_store(tmp_path, github, BATCHES="[]")
        assert code == 1 and any(STEM in line and line.startswith("::error::") for line in lines)

    def test_a_warning_from_the_tail_check_is_kept_for_the_review_but_never_cuts_the_audio(self, tmp_path):
        import array
        import io
        import zipfile
        write_episode(tmp_path)
        github = Fake()
        self.generated(github)
        output, summary = tmp_path / "output.txt", tmp_path / "summary.md"
        env = {**self.ENV, "GITHUB_OUTPUT": str(output), "GITHUB_STEP_SUMMARY": str(summary)}

        def decoder(path):  # a voice, a pause, then a stray syllable
            return array.array("h", [1000] * 150 + [0] * 42 + [1000] * 34), 100

        code = main(["store"], env, root=tmp_path, github=github, decoder=decoder, out=lambda m: None)
        assert code == 0
        bundle = zipfile.ZipFile(io.BytesIO(github.branches[CACHE_BRANCH]["review/8-conditions.zip"]))
        assert "check the end" in bundle.read("review.html").decode("utf-8")
        assert bundle.read(f"audio/{STEM}.mp3") == f"audio-{STEM}-2000".encode()

    def test_missing_secrets(self, tmp_path):
        write_episode(tmp_path)
        lines = []
        assert main(["store"], {"EPISODE": "8-conditions"}, root=tmp_path, out=lines.append) == 1
        assert any("GH_TOKEN" in line for line in lines) and any("VOICE_CLONER_REPO" in line for line in lines)

    def test_an_unreadable_list_of_batches_is_an_error(self, tmp_path):
        write_episode(tmp_path)
        github = Fake()
        lines = []
        code, lines, *_ = self.run_store(tmp_path, github, BATCHES="{nope")
        assert code == 1 and any("BATCHES" in line for line in lines)


class TestFetchCommand:
    ENV = {"EPISODE": "8-conditions", **SECRETS}

    def test_the_approved_audio_is_written_under_its_file_name(self, tmp_path):
        write_episode(tmp_path)
        github = Fake()
        seed(github, tmp_path)
        out = tmp_path / "out"
        lines = []
        code = main(["fetch"], {**self.ENV, "OUT_DIR": str(out)}, root=tmp_path, github=github, out=lines.append)
        assert code == 0, lines
        assert lines[0] == "::add-mask::owner/private-repo"
        assert (out / "audio" / "step-01-intro-l1s1.mp3").read_bytes() == b"cached"

    def test_a_voice_that_is_not_approved_is_written_too(self, tmp_path):
        write_episode(tmp_path)
        github = Fake()
        seed(github, tmp_path, status="pending")
        out = tmp_path / "out"
        lines = []
        code = main(["fetch"], {**self.ENV, "OUT_DIR": str(out)}, root=tmp_path, github=github, out=lines.append)
        assert code == 0, lines
        assert (out / "audio" / "step-01-intro-l1s1.mp3").read_bytes() == b"cached"

    def test_an_approved_voice_without_its_audio_is_an_error(self, tmp_path):
        write_episode(tmp_path)
        github = Fake()
        key = seed(github, tmp_path)
        del github.branches[CACHE_BRANCH][f"audio/{key}.mp3"]
        lines = []
        code = main(["fetch"], {**self.ENV, "OUT_DIR": str(tmp_path / "out")}, root=tmp_path, github=github,
                    out=lines.append)
        assert code == 1 and any(STEM in line for line in lines)

    def test_missing_secrets(self, tmp_path):
        write_episode(tmp_path)
        lines = []
        assert main(["fetch"], {"EPISODE": "8-conditions"}, root=tmp_path, out=lines.append) == 1
        assert any("GH_TOKEN" in line for line in lines)


def fake_runner_any(argv):
    Path(argv[-1]).write_bytes(b"video")
    return 0


class TestVideoCommand:
    def prepare(self, tmp_path):
        write_episode(tmp_path)
        out = tmp_path / "out"
        (out / "frames").mkdir(parents=True)
        (out / "audio").mkdir(parents=True)
        (out / "frames" / "step-01-intro.png").write_bytes(b"png")
        (out / "audio" / "step-01-intro-l1s1.mp3").write_bytes(b"mp3")
        animation = {"episode": "8-conditions", "steps": [{"id": "intro", "index": 1, "type_line": 1, "pointer": [],
                     "beats": [{"delay": 0.0, "frame": "frames/step-01-intro.png", "sound": None}]}]}
        (out / "animation.json").write_text(json.dumps(animation), encoding="utf-8")
        return out

    def test_video_is_built_and_summarized(self, tmp_path):
        out = self.prepare(tmp_path)
        summary = tmp_path / "summary.md"
        env = {"EPISODE": "8-conditions", "OUT_DIR": str(out), "GITHUB_STEP_SUMMARY": str(summary)}
        lines = []
        code = main(["video"], env, root=tmp_path, runner=fake_runner_any, ffmpeg="ffmpeg", probe=lambda p: 2.0,
                    out=lines.append)
        assert code == 0, lines
        assert (out / "video" / "episode.mp4").is_file()
        assert "8-conditions" in summary.read_text(encoding="utf-8")

    def test_the_audio_is_used_as_it_is(self, tmp_path):
        out = self.prepare(tmp_path)
        commands = []

        def runner(argv):
            commands.append(argv)
            Path(argv[-1]).write_bytes(b"x")
            return 0

        env = {"EPISODE": "8-conditions", "OUT_DIR": str(out)}
        assert main(["video"], env, root=tmp_path, runner=runner, ffmpeg="ffmpeg", probe=lambda p: 2.0,
                    out=lambda m: None) == 0
        clip = next(c for c in commands if str(out / "video" / "clips" / "step-01-intro.mp4") == c[-1])
        assert str(out / "audio" / "step-01-intro-l1s1.mp3") in clip
        assert not (out / "audio_clean").exists()

    def test_the_voices_generated_by_this_run_are_marked_to_be_approved(self, tmp_path):
        out = self.prepare(tmp_path)
        for batches, marked in ((json.dumps([{"name": BATCH, "stems": [STEM]}]), True), ("[]", False)):
            commands = []

            def runner(argv):
                commands.append(argv)
                Path(argv[-1]).write_bytes(b"x")
                return 0

            env = {"EPISODE": "8-conditions", "OUT_DIR": str(out), "BATCHES": batches}
            assert main(["video"], env, root=tmp_path, runner=runner, ffmpeg="ffmpeg", probe=lambda p: 2.0,
                        out=lambda m: None) == 0
            assert any("Audio to be approved" in part for argv in commands for part in argv) is marked

    def test_missing_files_fail_with_error_lines(self, tmp_path):
        write_episode(tmp_path)
        lines = []
        env = {"EPISODE": "8-conditions", "OUT_DIR": str(tmp_path / "out")}
        code = main(["video"], env, root=tmp_path, runner=fake_runner_any, ffmpeg="ffmpeg", probe=lambda p: 2.0,
                    out=lines.append)
        assert code == 1
        assert lines and all(line.startswith("::error::") for line in lines)

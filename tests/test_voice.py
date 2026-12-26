import json

from tuto_renderer.episode import Episode, Step
from tuto_renderer.github import GitHubError
import pytest

from tuto_renderer.voice import batch_from_payload, batch_inputs, batch_payload, item_inputs, plan_batches, plan_jobs

PRIVATE = "owner/private-repo"
I, R, E = "8-01-intro-l1s1", "8-02-run-l1s1", "8-03-end-l1s1"


def episode() -> Episode:
    steps = (
        Step("intro", ["J'ouvre un éditeur de code."], None, None, None),
        Step("run", ["Si j'exécute, on voit le message."], None, None, None),
        Step("end", ["Voilà."], None, None, None),
    )
    return Episode(number=8, slug="conditions", title="t", title_file="t.txt", steps=steps)


class Clock:
    def __init__(self):
        self.now = 0.0
        self.sleeps: list[float] = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


class FakeGitHub:
    def __init__(self, states=None, missing_release=(), missing_asset=(), fail_dispatch=None, fail_delete=False,
                 fail_delete_run=False):
        self.calls: list[tuple] = []
        self.dispatched: dict[int, str] = {}
        self.inputs: dict[str, dict] = {}
        self.states = states or {}
        self.missing_release, self.missing_asset = set(missing_release), set(missing_asset)
        self.fail_dispatch, self.fail_delete, self.fail_delete_run = fail_dispatch, fail_delete, fail_delete_run

    def dispatch(self, repo, workflow, ref, inputs):
        stem = inputs["output_name"]
        self.calls.append(("dispatch", stem, repo, workflow, ref))
        if stem == self.fail_dispatch:
            raise GitHubError("dispatch failed: HTTP 401")
        run_id = 1000 + len(self.dispatched)
        self.dispatched[run_id] = stem
        self.inputs[stem] = inputs
        return run_id

    def run_state(self, repo, run_id):
        self.calls.append(("state", run_id))
        script = self.states.get(self.dispatched[run_id], [("completed", "success")])
        return script.pop(0) if len(script) > 1 else script[0]

    def release_by_tag(self, repo, tag):
        self.calls.append(("release", repo, tag))
        stem = tag.removeprefix("voice-").rsplit("-", 1)[0]
        if stem in self.missing_release:
            return None
        assets = [] if stem in self.missing_asset else [{"id": 50, "name": f"{stem}.mp3"}, {"id": 51, "name": "other.txt"}]
        return {"id": 9, "assets": assets, "stem": stem}

    def download_asset(self, repo, asset_id):
        self.calls.append(("download", repo, asset_id))
        return b"AUDIO"

    def delete_release(self, repo, release_id):
        self.calls.append(("delete_release", repo, release_id))
        if self.fail_delete:
            raise GitHubError("delete failed: HTTP 403")

    def delete_tag(self, repo, tag):
        self.calls.append(("delete_tag", repo, tag))

    def delete_run(self, repo, run_id):
        self.calls.append(("delete_run", repo, run_id))
        if self.fail_delete_run:
            raise GitHubError("delete failed: HTTP 403")

    log_lines = ["Traceback (most recent call last):", "RuntimeError: boom"]

    def failed_job_log(self, repo, run_id, lines=25):
        self.calls.append(("log", run_id))
        return list(self.log_lines)

    def cancel_run(self, repo, run_id):
        self.calls.append(("cancel_run", repo, run_id))


class TestPlan:
    def test_one_job_per_step(self):
        jobs = plan_jobs(episode())
        assert [(j.step_index, j.step_id, j.stem) for j in jobs] == [
            (1, "intro", "8-01-intro-l1s1"), (2, "run", "8-02-run-l1s1"), (3, "end", "8-03-end-l1s1"),
        ]
        assert jobs[0].text == "J'ouvre un éditeur de code."

    def test_a_line_is_cut_into_one_job_per_segment_and_language(self):
        steps = (Step("cond", ["Je mets \"if\" puis \"$age >= 18\"", "Et voilà."], None, None, None),)
        jobs = plan_jobs(Episode(number=8, slug="conditions", title="t", title_file="t.txt", steps=steps))
        assert [(j.line, j.part, j.lang, j.text) for j in jobs] == [
            (1, 1, "fr", "Je mets"), (1, 2, "en", "if"), (1, 3, "fr", "puis dollar age supérieur ou égal 18."),
            (2, 1, "fr", "Et voilà."),
        ]
        assert [j.stem for j in jobs][:2] == ["8-01-cond-l1s1", "8-01-cond-l1s2"]
        assert jobs[1].filename == "step-01-cond-l1s2.mp3"

    def test_an_item_of_the_batch_is_a_text_with_its_language_and_its_file_name(self):
        job = plan_jobs(episode())[0]
        assert item_inputs(job) == {"text": job.text, "language": "fr", "output_name": "8-01-intro-l1s1"}

    def test_english_items_have_no_accent_transfer(self):
        steps = (Step("cond", ["Je mets \"if\" ici"], None, None, None),)
        jobs = plan_jobs(Episode(number=8, slug="conditions", title="t", title_file="t.txt", steps=steps))
        assert item_inputs(jobs[1]) == {"text": "if", "language": "en", "output_name": "8-01-cond-l1s2", "cfg_weight": "0"}
        assert "cfg_weight" not in item_inputs(jobs[0])


class TestBatches:
    def jobs(self):
        return plan_jobs(episode())

    def test_the_jobs_are_cut_in_batches_in_order_named_after_the_run(self):
        batches = plan_batches(self.jobs(), "8-conditions", "77", size=2)
        assert [b.name for b in batches] == ["8-conditions-r77-batch-01", "8-conditions-r77-batch-02"]
        assert [[j.stem for j in b.jobs] for b in batches] == [[I, R], [E]]

    def test_ten_by_default(self):
        steps = tuple(Step(f"s{n}", ["Un."], None, None, None) for n in range(1, 26))
        jobs = plan_jobs(Episode(number=8, slug="conditions", title="t", title_file="t.txt", steps=steps))
        assert [len(b.jobs) for b in plan_batches(jobs, "8-conditions", "1")] == [10, 10, 5]

    def test_nothing_to_generate_is_no_batch(self):
        assert plan_batches([], "8-conditions", "1") == []

    def test_a_batch_travels_as_its_name_and_its_segments(self):
        batch = plan_batches(self.jobs(), "8-conditions", "77", size=2)[0]
        payload = batch_payload(batch)
        assert payload == {"name": "8-conditions-r77-batch-01", "stems": [I, R]}
        assert batch_from_payload(self.jobs(), payload) == batch

    def test_a_payload_with_an_unknown_segment_is_refused(self):
        with pytest.raises(ValueError, match="8-99-nope"):
            batch_from_payload(self.jobs(), {"name": "x", "stems": [I, "8-99-nope-l1s1"]})

    def test_the_inputs_of_the_batch_workflow(self):
        batch = plan_batches(self.jobs(), "8-conditions", "77", size=2)[0]
        inputs = batch_inputs(batch, voice="pierre")
        assert json.loads(inputs.pop("items")) == [item_inputs(j) for j in batch.jobs]
        assert inputs == {"voice": "pierre", "language": "fr", "format": "mp3", "delivery": "private-release",
                          "output_name": "8-conditions-r77-batch-01"}

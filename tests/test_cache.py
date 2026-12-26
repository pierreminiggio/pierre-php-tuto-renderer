"""The persistent voice cache: audio keyed by what is said, on a branch of the private repository."""
import json

import pytest

from tests.test_voice import E, I, R, episode
from tuto_renderer.cache import (
    APPROVED, PENDING, CacheError, VoiceCache, cache_key, jobs_to_generate, merge_generated, parse_stems,
    pending_jobs, unknown_stems,
)
from tuto_renderer.episode import Episode, Step
from tuto_renderer.voice import plan_jobs

JOBS = {job.stem: job for job in plan_jobs(episode())}


class FakeStore:
    """The few calls of GitHub that the cache uses, over a dict of files."""

    def __init__(self, files=None):
        self.files = dict(files or {})
        self.commits = []

    def get_file(self, repo, path, branch):
        return self.files.get(path)

    def commit_files(self, repo, branch, files, message):
        self.commits.append((repo, branch, dict(files), message))
        self.files.update(files)
        return f"commit{len(self.commits)}"


class TestKey:
    def test_the_key_depends_on_what_is_said_and_how(self):
        job = JOBS[I]
        key = cache_key(job, "pierre")
        assert len(key) == 32 and set(key) <= set("0123456789abcdef")
        assert cache_key(job, "pierre") == key
        assert cache_key(job, "paul") != key
        assert cache_key(JOBS[R], "pierre") != key

    def test_the_same_sentence_in_another_episode_has_the_same_key(self):
        steps = (Step("autre", ["J'ouvre un éditeur de code."], None, None, None),)
        other = plan_jobs(Episode(number=9, slug="x", title="t", title_file="t.txt", steps=steps))[0]
        assert other.stem != I and cache_key(other, "pierre") == cache_key(JOBS[I], "pierre")

    def test_the_language_changes_the_key(self):
        steps = (Step("k", ["Je mets \"if\" ici"], None, None, None),)
        jobs = plan_jobs(Episode(number=8, slug="x", title="t", title_file="t.txt", steps=steps))
        keys = {cache_key(job, "pierre") for job in jobs}
        assert len(keys) == 3 and jobs[1].lang == "en"


class TestIndex:
    def test_an_empty_cache_has_no_entries(self):
        assert VoiceCache(FakeStore(), "o/p").load() == {}

    def test_the_index_is_read_from_the_branch(self):
        store = FakeStore({"index.json": json.dumps({"version": 1, "entries": {"k1": {"status": "approved"}}}).encode()})
        assert VoiceCache(store, "o/p").load() == {"k1": {"status": "approved"}}

    def test_a_corrupt_index_is_an_error_never_an_empty_cache(self):
        with pytest.raises(CacheError, match="index"):
            VoiceCache(FakeStore({"index.json": b"{not json"}), "o/p").load()

    def test_the_audio_of_a_key(self):
        cache = VoiceCache(FakeStore({"audio/k1.mp3": b"mp3"}), "o/p")
        assert cache.audio("k1") == b"mp3" and cache.audio("nope") is None

    def test_saving_commits_the_audio_the_index_and_the_extra_files_at_once(self):
        store = FakeStore()
        cache = VoiceCache(store, "o/p")
        cache.save({"k1": {"status": PENDING}}, {"k1": b"mp3"}, {"review/8-conditions.zip": b"zip"}, "Voices")
        assert len(store.commits) == 1
        repo, branch, files, message = store.commits[0]
        assert (repo, branch, message) == ("o/p", "voice-cache", "Voices")
        assert set(files) == {"index.json", "audio/k1.mp3", "review/8-conditions.zip"}
        assert json.loads(files["index.json"]) == {"version": 1, "entries": {"k1": {"status": "pending"}}}
        assert cache.load() == {"k1": {"status": "pending"}}


class TestWhatToGenerate:
    def entries(self, *stems, status=APPROVED):
        return {cache_key(JOBS[s], "pierre"): {"status": status} for s in stems}

    def test_everything_is_missing_from_an_empty_cache(self):
        assert [j.stem for j in jobs_to_generate(list(JOBS.values()), {}, "pierre", set())] == [I, R, E]

    def test_what_is_cached_is_never_generated_again_whatever_its_status(self):
        entries = {**self.entries(I), **self.entries(R, status=PENDING)}
        assert [j.stem for j in jobs_to_generate(list(JOBS.values()), entries, "pierre", set())] == [E]

    def test_a_segment_to_regenerate_is_generated_even_if_cached(self):
        entries = self.entries(I, R, E)
        assert [j.stem for j in jobs_to_generate(list(JOBS.values()), entries, "pierre", {R})] == [R]

    def test_two_segments_with_the_same_key_are_generated_once(self):
        steps = (Step("a", ["Voilà."], None, None, None), Step("b", ["Voilà."], None, None, None))
        jobs = plan_jobs(Episode(number=8, slug="x", title="t", title_file="t.txt", steps=steps))
        assert [j.stem for j in jobs_to_generate(jobs, {}, "pierre", set())] == [jobs[0].stem]
        assert [j.stem for j in jobs_to_generate(jobs, {}, "pierre", {jobs[1].stem})] == [jobs[0].stem]

    def test_stems_are_parsed_from_a_free_list(self):
        assert parse_stems(" 8-01-a-l1s1, 8-02-b-l1s1\n8-03-c-l1s1;;  ") == {"8-01-a-l1s1", "8-02-b-l1s1", "8-03-c-l1s1"}
        assert parse_stems("") == set()

    def test_unknown_stems_are_listed(self):
        assert unknown_stems(list(JOBS.values()), {I, "8-99-nope-l1s1"}) == ["8-99-nope-l1s1"]


class TestMerge:
    def merge(self, entries, generated, regenerate=(), approve=False):
        return merge_generated(list(JOBS.values()), entries, generated, "pierre", set(regenerate), approve)

    def test_generated_audio_enters_the_cache_as_pending(self):
        entries, audio = self.merge({}, {I: b"a", R: b"b", E: b"c"})
        assert {k: v["status"] for k, v in entries.items()} == {cache_key(JOBS[s], "pierre"): PENDING for s in JOBS}
        assert audio[cache_key(JOBS[I], "pierre")] == b"a"
        assert entries[cache_key(JOBS[I], "pierre")] == {"status": PENDING, "text": JOBS[I].text, "language": "fr",
                                                         "voice": "pierre"}

    def test_approve_approves_the_other_pending_voices_of_the_episode_but_not_the_new_ones(self):
        old = {cache_key(JOBS[I], "pierre"): {"status": PENDING}, cache_key(JOBS[R], "pierre"): {"status": PENDING}}
        entries, _ = self.merge(old, {E: b"c"}, approve=True)
        statuses = {s: entries[cache_key(JOBS[s], "pierre")]["status"] for s in JOBS}
        assert statuses == {I: APPROVED, R: APPROVED, E: PENDING}

    def test_a_regenerated_voice_is_pending_again_and_the_rest_is_approved(self):
        old = {cache_key(JOBS[s], "pierre"): {"status": PENDING} for s in (I, R, E)}
        entries, audio = self.merge(old, {R: b"new"}, regenerate=[R], approve=True)
        statuses = {s: entries[cache_key(JOBS[s], "pierre")]["status"] for s in JOBS}
        assert statuses == {I: APPROVED, R: PENDING, E: APPROVED}
        assert list(audio) == [cache_key(JOBS[R], "pierre")]

    def test_without_approve_nothing_is_approved(self):
        old = {cache_key(JOBS[I], "pierre"): {"status": PENDING}}
        entries, _ = self.merge(old, {R: b"b", E: b"c"})
        assert entries[cache_key(JOBS[I], "pierre")]["status"] == PENDING

    def test_voices_of_other_episodes_are_left_alone(self):
        old = {"otherkey": {"status": PENDING}}
        entries, _ = self.merge(old, {I: b"a", R: b"b", E: b"c"}, approve=True)
        assert entries["otherkey"] == {"status": PENDING}

    def test_an_approved_voice_stays_approved(self):
        old = {cache_key(JOBS[I], "pierre"): {"status": APPROVED, "text": "x"}}
        entries, _ = self.merge(old, {R: b"b", E: b"c"})
        assert entries[cache_key(JOBS[I], "pierre")] == {"status": APPROVED, "text": "x"}

    def test_the_input_entries_are_not_modified(self):
        old = {cache_key(JOBS[I], "pierre"): {"status": PENDING}}
        self.merge(old, {R: b"b", E: b"c"}, approve=True)
        assert old[cache_key(JOBS[I], "pierre")]["status"] == PENDING


def test_pending_jobs_are_listed_once_per_key_in_narration_order():
    entries = {cache_key(JOBS[s], "pierre"): {"status": PENDING if s != R else APPROVED} for s in JOBS}
    assert [j.stem for j in pending_jobs(list(JOBS.values()), entries, "pierre")] == [I, E]
    assert [j.stem for j in pending_jobs(list(JOBS.values()), {}, "pierre")] == [I, R, E]  # not cached: not approved

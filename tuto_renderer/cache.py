"""The persistent voice cache, shared by every run and every episode.

Audio files are stored on a branch of the PRIVATE repository, named after what is said (a hash of the voice, the
language, the text and the generation settings): a sentence that was already generated is never generated again, in
any episode. `index.json` says, for every key, whether the voice was listened to and approved ("approved") or not yet
("pending"). The video can be built with pending voices: those of the current run are marked on screen.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Protocol, Sequence

from .voice import VoiceJob

CACHE_BRANCH = "voice-cache"
INDEX_PATH = "index.json"
PENDING, APPROVED = "pending", "approved"
VERSION = 1


class CacheError(Exception):
    pass


class Store(Protocol):
    def get_file(self, repo: str, path: str, branch: str) -> bytes | None: ...

    def commit_files(self, repo: str, branch: str, files: dict[str, bytes], message: str) -> str: ...


def cache_key(job: VoiceJob, voice: str) -> str:
    """What makes two audio files interchangeable: the voice, the language, the text and the settings."""
    settings = {"cfg_weight": "0"} if job.lang != "fr" else {}
    identity = {"version": VERSION, "voice": voice, "language": job.lang, "text": job.text, **settings}
    return hashlib.sha256(json.dumps(identity, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:32]


def audio_path(key: str) -> str:
    return f"audio/{key}.mp3"


class VoiceCache:
    def __init__(self, store: Store, repo: str, branch: str = CACHE_BRANCH):
        self._store, self._repo, self._branch = store, repo, branch

    def load(self) -> dict[str, dict]:
        data = self._store.get_file(self._repo, INDEX_PATH, self._branch)
        if data is None:
            return {}
        try:
            entries = json.loads(data.decode("utf-8"))["entries"]
            if not isinstance(entries, dict):
                raise TypeError
        except (ValueError, KeyError, TypeError):
            raise CacheError("the index of the voice cache is unreadable: fix or delete index.json on the branch "
                             f"'{self._branch}' of the private repository") from None
        return entries

    def audio(self, key: str) -> bytes | None:
        return self._store.get_file(self._repo, audio_path(key), self._branch)

    def save(self, entries: dict[str, dict], audio: dict[str, bytes], extra: dict[str, bytes], message: str) -> None:
        files = {audio_path(key): data for key, data in audio.items()}
        files[INDEX_PATH] = (json.dumps({"version": VERSION, "entries": entries}, indent=1, sort_keys=True,
                                        ensure_ascii=False) + "\n").encode("utf-8")
        files.update(extra)
        self._store.commit_files(self._repo, self._branch, files, message)


def parse_stems(text: str) -> set[str]:
    return {part for part in re.split(r"[\s,;]+", text or "") if part}


def unknown_stems(jobs: Sequence[VoiceJob], stems: set[str]) -> list[str]:
    known = {job.stem for job in jobs}
    return sorted(stem for stem in stems if stem not in known)


def jobs_to_generate(jobs: Sequence[VoiceJob], entries: dict[str, dict], voice: str,
                     regenerate: set[str]) -> list[VoiceJob]:
    """One job per key that is not cached (or that must be regenerated), in narration order."""
    forced = {cache_key(job, voice) for job in jobs if job.stem in regenerate}
    chosen: dict[str, VoiceJob] = {}
    for job in jobs:
        key = cache_key(job, voice)
        if (key not in entries or key in forced) and key not in chosen:
            chosen[key] = job
    return list(chosen.values())


def merge_generated(jobs: Sequence[VoiceJob], entries: dict[str, dict], generated: dict[str, bytes], voice: str,
                    regenerate: set[str], approve: bool) -> tuple[dict[str, dict], dict[str, bytes]]:
    """New index and new audio after a run: generated voices are pending; with `approve`, the other pending voices
    of the episode (those that were not just generated or asked to be regenerated) are approved."""
    merged = {key: dict(entry) for key, entry in entries.items()}
    by_stem = {job.stem: job for job in jobs}
    audio: dict[str, bytes] = {}
    for stem, data in generated.items():
        job = by_stem[stem]
        key = cache_key(job, voice)
        merged[key] = {"status": PENDING, "text": job.text, "language": job.lang, "voice": voice}
        audio[key] = data
    if approve:
        held = set(audio) | {cache_key(by_stem[stem], voice) for stem in regenerate if stem in by_stem}
        for job in jobs:
            key = cache_key(job, voice)
            if key in merged and key not in held and merged[key].get("status") == PENDING:
                merged[key]["status"] = APPROVED
    return merged, audio


def unique_jobs(jobs: Sequence[VoiceJob], voice: str) -> list[VoiceJob]:
    """One job per key, in narration order."""
    chosen: dict[str, VoiceJob] = {}
    for job in jobs:
        chosen.setdefault(cache_key(job, voice), job)
    return list(chosen.values())


def pending_jobs(jobs: Sequence[VoiceJob], entries: dict[str, dict], voice: str) -> list[VoiceJob]:
    """The voices that are not approved yet (not cached counts as not approved), once per key."""
    return [job for job in unique_jobs(jobs, voice) if entries.get(cache_key(job, voice), {}).get("status") != APPROVED]

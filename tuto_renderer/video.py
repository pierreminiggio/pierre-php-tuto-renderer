"""Assembles the episode: every step shows its frame for the length of its audio (plus a short pause)."""
from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .episode import Episode

LEAD_SECONDS = 0.25  # silence before the narration of a step
TAIL_SECONDS = 0.45  # silence after it
FPS = 30
FFMPEG_TIMEOUT_SECONDS = 900

Runner = Callable[[list[str]], int]
Probe = Callable[[Path], float]


class VideoError(Exception):
    def __init__(self, problems: list[str] | str):
        self.problems = [problems] if isinstance(problems, str) else list(problems)
        super().__init__("; ".join(self.problems))


@dataclass(frozen=True)
class Clip:
    index: int
    step_id: str
    frame: Path
    audio: Path
    audio_seconds: float
    duration: float
    start: float

    @property
    def stem(self) -> str:
        return f"step-{self.index:02d}-{self.step_id}"


@dataclass
class VideoResult:
    video: Path
    total_seconds: float
    clips: list[Clip]


def ffprobe_seconds(path: Path, ffprobe: str | None = None) -> float:
    ffprobe = ffprobe or shutil.which("ffprobe")
    if not ffprobe:
        raise VideoError("ffprobe not found: install ffmpeg")
    result = subprocess.run(  # list argv: no shell
        [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1",
         str(path)], capture_output=True, text=True, check=False, timeout=120,
    )
    try:
        return float(result.stdout.strip())
    except ValueError:
        raise VideoError(f"cannot read the duration of {path.name}") from None


def plan_clips(episode: Episode, frames_dir: Path, audio_dir: Path, probe: Probe) -> list[Clip]:
    problems: list[str] = []
    found = []
    for index, step in enumerate(episode.steps, start=1):
        stem = f"step-{index:02d}-{step.id}"
        frame, audio = frames_dir / f"{stem}.png", audio_dir / f"{stem}.mp3"
        for kind, path in (("frame", frame), ("audio", audio)):
            if not path.is_file():
                problems.append(f"step {index} ({step.id}): {kind} file {path.name} not found")
        found.append((index, step.id, frame, audio))
    if problems:
        raise VideoError(problems)

    clips: list[Clip] = []
    start = 0.0
    for index, step_id, frame, audio in found:
        seconds = probe(audio)
        if seconds <= 0:
            raise VideoError(f"step {index} ({step_id}): the audio is empty")
        duration = seconds + LEAD_SECONDS + TAIL_SECONDS
        clips.append(Clip(index, step_id, frame, audio, seconds, duration, start))
        start += duration
    return clips


def clip_argv(ffmpeg: str, clip: Clip, out: Path) -> list[str]:
    return [
        ffmpeg, "-y", "-loglevel", "error",
        "-loop", "1", "-framerate", str(FPS), "-i", str(clip.frame), "-i", str(clip.audio),
        "-af", f"adelay={int(LEAD_SECONDS * 1000)}:all=1,apad",
        "-c:v", "libx264", "-tune", "stillimage", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
        "-r", str(FPS), "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-t", f"{clip.duration:.3f}", str(out),
    ]


def concat_list(paths: list[Path]) -> str:
    return "".join("file '{}'\n".format(str(path).replace("'", "'\\''")) for path in paths)


def _run(argv: list[str]) -> int:
    try:
        return subprocess.run(argv, check=False, capture_output=True, timeout=FFMPEG_TIMEOUT_SECONDS).returncode
    except subprocess.TimeoutExpired:
        return 124


def build_video(episode: Episode, frames_dir: Path, audio_dir: Path, out_dir: Path, runner: Runner | None = None,
                probe: Probe | None = None, ffmpeg: str | None = None) -> VideoResult:
    ffmpeg = ffmpeg or shutil.which("ffmpeg")
    if not ffmpeg:
        raise VideoError("ffmpeg not found: install it (sudo apt-get install ffmpeg)")
    runner = runner or _run
    frames_dir, audio_dir, out_dir = frames_dir.resolve(), audio_dir.resolve(), out_dir.resolve()
    clips = plan_clips(episode, frames_dir, audio_dir, probe or ffprobe_seconds)

    clips_dir = out_dir / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)
    made: list[Path] = []
    for clip in clips:
        target = clips_dir / f"{clip.stem}.mp4"
        target.unlink(missing_ok=True)
        code = runner(clip_argv(ffmpeg, clip, target))
        if code != 0 or not target.is_file():
            raise VideoError(f"step {clip.index} ({clip.step_id}): ffmpeg exited with code {code}")
        made.append(target)

    listing = out_dir / "clips.txt"
    listing.write_text(concat_list(made), encoding="utf-8")
    video = out_dir / "episode.mp4"
    video.unlink(missing_ok=True)
    code = runner([ffmpeg, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
                   "-c", "copy", "-movflags", "+faststart", str(video)])
    if code != 0 or not video.is_file():
        raise VideoError(f"concat: ffmpeg exited with code {code}")

    total = sum(clip.duration for clip in clips)
    timeline = {
        "episode": episode.name, "total_seconds": round(total, 3),
        "steps": [{"id": c.step_id, "start": round(c.start, 3), "duration": round(c.duration, 3),
                   "audio_seconds": round(c.audio_seconds, 3)} for c in clips],
    }
    (out_dir / "timeline.json").write_text(json.dumps(timeline, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return VideoResult(video=video, total_seconds=total, clips=clips)

"""Assembles the episode: narration, typing, keyboard sounds and mouse pointer, step after step.

Each step is one clip: the screens of out/animation.json (typing = several screens, shown at the time
of each key), the voice segments of the step, a typing track and the pointer, drawn over the video by
ffmpeg. The clips are then put end to end.

Each extra language gets an audio track as long as the video (to add to the video on YouTube): a line lasts
as long as its longest language, so every track starts each line at the same time. Every language, French
included, gets its subtitles. Both are written under out/youtube.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Sequence

from .cursor import write_cursor_png
from .episode import Episode
from .languages import BASE_LANGUAGE
from .sounds import write_typing_wav
from .speech import shown
from .subtitles import sbv
from .voice import plan_jobs
from .youtube import write_metadata

LEAD_SECONDS = 0.25  # silence before the narration of a step
TAIL_SECONDS = 0.45  # silence after it
LINE_GAP_SECONDS = 0.15  # between two lines of the narration
COMMA_GAP_SECONDS = 0.3  # between two lines when the first one ends with a comma: the pause of a comma
SETTLE_SECONDS = 0.5  # once everything is typed and shown, before the next line says what happens
PART_GAP_SECONDS = 0.06  # between two segments of a line (French, English...)
AFTER_TYPING_SECONDS = 0.8  # the screen stays a little after the last key
MOVE_SECONDS = 0.6  # a move of the pointer
ANTICIPATION_SECONDS = 0.15  # the pointer arrives as the line starts to be said
START_POSITION = (960, 1130)  # below the screen: the pointer comes in from the bottom
FPS = 30
FFMPEG_TIMEOUT_SECONDS = 1800

Runner = Callable[[list[str]], int]
Probe = Callable[[Path], float]


class VideoError(Exception):
    def __init__(self, problems: list[str] | str):
        self.problems = [problems] if isinstance(problems, str) else list(problems)
        super().__init__("; ".join(self.problems))


@dataclass(frozen=True)
class Segment:
    path: Path
    start: float
    seconds: float


@dataclass(frozen=True)
class Move:
    t0: float
    t1: float
    x: int
    y: int


@dataclass
class Clip:
    index: int
    step_id: str
    start: float
    duration: float
    segments: list[Segment]
    line_starts: list[float]
    frames: list[tuple[float, Path]]
    keys: list[tuple[float, str]]
    origin: tuple[int, int]
    moves: list[Move] = field(default_factory=list)
    tracks: dict[str, list[Segment]] = field(default_factory=dict)  # extra language -> its voice segments
    spoken: dict[str, list[tuple[float, float]]] = field(default_factory=dict)  # language -> (start, end) per line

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


def _load_animation(episode: Episode, out_dir: Path) -> dict:
    path = out_dir / "animation.json"
    if not path.is_file():
        raise VideoError("animation.json not found: run the frames step first")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise VideoError(f"animation.json is not valid JSON: {error}") from error
    if data.get("episode") != episode.name or [s.get("id") for s in data.get("steps", [])] != [s.id for s in episode.steps]:
        raise VideoError("animation.json does not match the episode: run the frames step again")
    return data


def plan_clips(episode: Episode, out_dir: Path, probe: Probe, languages: Sequence[str] = ()) -> list[Clip]:
    animation = _load_animation(episode, out_dir)
    audio_dir = out_dir / "audio"
    jobs = plan_jobs(episode, languages)
    all_tracks = (BASE_LANGUAGE, *languages)

    problems: list[str] = []
    for index, (step, planned) in enumerate(zip(episode.steps, animation["steps"]), start=1):
        for job in (j for j in jobs if j.step_index == index):
            if not (audio_dir / job.filename).is_file():
                problems.append(f"step {index} ({step.id}): audio file {job.filename} not found")
        for beat in planned["beats"]:
            if not (out_dir / beat["frame"]).is_file():
                problems.append(f"step {index} ({step.id}): frame {beat['frame']} not found")
    if problems:
        raise VideoError(problems)

    clips: list[Clip] = []
    start, position = 0.0, START_POSITION
    for index, (step, planned) in enumerate(zip(episode.steps, animation["steps"]), start=1):
        tracks: dict[str, list[Segment]] = {track: [] for track in all_tracks}
        spoken: dict[str, list[tuple[float, float]]] = {track: [] for track in all_tracks}
        line_starts: list[float] = []
        cursor = LEAD_SECONDS
        beats = planned["beats"]
        typing_seconds = sum(beat["delay"] for beat in beats[1:])
        type_line = min(max(int(planned.get("type_line") or len(step.narration)), 1), len(step.narration))
        for line in range(1, len(step.narration) + 1):
            if typing_seconds and line == type_line + 1:  # what happens is said once it is typed and shown
                cursor = max(cursor, line_starts[type_line - 1] + typing_seconds + SETTLE_SECONDS)
            line_starts.append(cursor)
            end = cursor  # the end of the longest language
            for track in all_tracks:
                line_jobs = [j for j in jobs if (j.step_index, j.line, j.track) == (index, line, track)]
                position_in_line = cursor
                for part, job in enumerate(line_jobs):
                    seconds = probe(audio_dir / job.filename)
                    if seconds <= 0:
                        raise VideoError(f"step {index} ({step.id}): the audio {job.filename} is empty")
                    tracks[track].append(Segment(audio_dir / job.filename, position_in_line, seconds))
                    position_in_line += seconds + (PART_GAP_SECONDS if part < len(line_jobs) - 1 else 0.0)
                spoken[track].append((cursor, position_in_line))
                end = max(end, position_in_line)
            cursor = end + (COMMA_GAP_SECONDS if step.narration[line - 1].rstrip().endswith(",") else LINE_GAP_SECONDS)
        narration_end = cursor - (COMMA_GAP_SECONDS if step.narration[-1].rstrip().endswith(",") else LINE_GAP_SECONDS)
        duration = narration_end + TAIL_SECONDS

        frames = [(0.0, out_dir / beats[0]["frame"])]
        keys: list[tuple[float, str]] = []
        if len(beats) > 1:
            time = line_starts[type_line - 1]
            for beat in beats[1:]:
                time += beat["delay"]
                frames.append((time, out_dir / beat["frame"]))
                if beat.get("sound"):
                    keys.append((time, beat["sound"]))
            duration = max(duration, time + AFTER_TYPING_SECONDS)

        moves: list[Move] = []
        origin, ready = position, 0.0
        wanted = []  # (when the move starts, target)
        for target in planned.get("pointer") or []:
            if "beat" in target:  # a click: the pointer is there when the button goes down
                wanted.append((frames[target["beat"]][0] - MOVE_SECONDS, target))
            else:
                line_start = line_starts[min(max(target["at"], 1), len(line_starts)) - 1]
                wanted.append((line_start - ANTICIPATION_SECONDS, target))
        for start_at, target in sorted(wanted, key=lambda item: item[0]):
            t0 = max(ready, start_at)
            moves.append(Move(t0, t0 + MOVE_SECONDS, int(target["x"]), int(target["y"])))
            ready = t0 + MOVE_SECONDS
            position = (int(target["x"]), int(target["y"]))
        clips.append(Clip(index, step.id, start, duration, tracks.pop(BASE_LANGUAGE), line_starts, frames, keys, origin,
                          moves, tracks, spoken))
        start += duration
    return clips


def frames_list(clip: Clip) -> str:
    """The list of screens for ffmpeg's concat demuxer: each one with the time it stays."""
    lines = []
    for number, (time, path) in enumerate(clip.frames):
        end = clip.frames[number + 1][0] if number + 1 < len(clip.frames) else clip.duration
        lines += [_file_line(path), f"duration {max(end - time, 0.001):.3f}"]
    lines.append(_file_line(clip.frames[-1][1]))  # the last duration is ignored unless the file comes again
    return "\n".join(lines) + "\n"


def _file_line(path: Path) -> str:
    return "file '{}'".format(str(path).replace("'", "'\\''"))


def pointer_expression(origin: int, moves: list[Move], axis: str) -> str:
    """ffmpeg expression of the position of the pointer at time t: it waits, glides (eased), waits..."""
    value = origin
    steps: list[tuple[float, float, int, int]] = []
    for move in moves:
        steps.append((move.t0, move.t1, value, move.x if axis == "x" else move.y))
        value = move.x if axis == "x" else move.y
    expression = str(value)
    for t0, t1, source, target in reversed(steps):
        progress = f"((t-{t0:.3f})/{t1 - t0:.3f})"
        glide = f"{source}+({target}-{source})*({progress}*{progress}*(3-2*{progress}))"
        expression = f"if(lt(t,{t1:.3f}),{glide},{expression})"
        expression = f"if(lt(t,{t0:.3f}),{source},{expression})"
    return expression


def clip_argv(ffmpeg: str, clip: Clip, out: Path, cursor: Path, typing: Path | None, frames: Path) -> list[str]:
    argv = [ffmpeg, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(frames),
            "-loop", "1", "-framerate", str(FPS), "-i", str(cursor)]
    for segment in clip.segments:
        argv += ["-i", str(segment.path)]
    if typing is not None:
        argv += ["-i", str(typing)]

    x = pointer_expression(clip.origin[0], clip.moves, "x")
    y = pointer_expression(clip.origin[1], clip.moves, "y")
    graph = [f"[0:v]fps={FPS},format=yuv420p[bg]", "[1:v]format=rgba[cur]",
             f"[bg][cur]overlay=x='{x}':y='{y}':eval=frame:format=auto,format=yuv420p[v]"]
    labels = []
    for number, segment in enumerate(clip.segments):
        graph.append(f"[{number + 2}:a]adelay={int(round(segment.start * 1000))}:all=1[a{number}]")
        labels.append(f"[a{number}]")
    if typing is not None:
        labels.append(f"[{len(clip.segments) + 2}:a]")
    graph.append(f"{''.join(labels)}amix=inputs={len(labels)}:normalize=0:duration=longest,apad[a]")
    argv += ["-filter_complex", ";".join(graph), "-map", "[v]", "-map", "[a]",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(FPS),
             "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
             "-t", f"{clip.duration:.3f}", str(out)]
    return argv


def track_argv(ffmpeg: str, segments: list[Segment], seconds: float, typing: Path | None, out: Path) -> list[str]:
    """The sound of one step in one language, exactly as long as the clip of the video."""
    argv = [ffmpeg, "-y", "-loglevel", "error"]
    for segment in segments:
        argv += ["-i", str(segment.path)]
    if typing is not None:
        argv += ["-i", str(typing)]
    graph, labels = [], []
    for number, segment in enumerate(segments):
        graph.append(f"[{number}:a]adelay={int(round(segment.start * 1000))}:all=1[a{number}]")
        labels.append(f"[a{number}]")
    if typing is not None:
        labels.append(f"[{len(segments)}:a]")
    graph.append(f"{''.join(labels)}amix=inputs={len(labels)}:normalize=0:duration=longest,apad[a]")
    return argv + ["-filter_complex", ";".join(graph), "-map", "[a]", "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2",
                   "-t", f"{seconds:.3f}", str(out)]


def concat_list(paths: list[Path]) -> str:
    return "".join(_file_line(path) + "\n" for path in paths)


def run_ffmpeg(argv: list[str]) -> int:
    try:
        return subprocess.run(argv, check=False, capture_output=True, timeout=FFMPEG_TIMEOUT_SECONDS).returncode
    except subprocess.TimeoutExpired:
        return 124


def build_video(episode: Episode, out_dir: Path, runner: Runner | None = None, probe: Probe | None = None,
                ffmpeg: str | None = None, languages: Sequence[str] = ()) -> VideoResult:
    ffmpeg = ffmpeg or shutil.which("ffmpeg")
    if not ffmpeg:
        raise VideoError("ffmpeg not found: install it (sudo apt-get install ffmpeg)")
    runner = runner or run_ffmpeg
    out_dir = out_dir.resolve()
    probe = probe or ffprobe_seconds
    clips = plan_clips(episode, out_dir, probe, languages)

    video_dir = out_dir / "video"
    clips_dir = video_dir / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)
    cursor = video_dir / "cursor.png"
    write_cursor_png(cursor)

    made: list[Path] = []
    track_parts: dict[str, list[Path]] = {language: [] for language in languages}
    start = 0.0
    for clip in clips:
        target = clips_dir / f"{clip.stem}.mp4"
        target.unlink(missing_ok=True)
        typing = None
        if clip.keys:
            typing = clips_dir / f"{clip.stem}.typing.wav"
            write_typing_wav(typing, clip.keys, clip.duration)
        listing = clips_dir / f"{clip.stem}.frames.txt"
        listing.write_text(frames_list(clip), encoding="utf-8")
        code = runner(clip_argv(ffmpeg, clip, target, cursor, typing, listing))
        if code != 0 or not target.is_file():
            raise VideoError(f"step {clip.index} ({clip.step_id}): ffmpeg exited with code {code}")
        made.append(target)
        # frames and audio packets round the planned duration: what comes after is placed on the real one
        clip.start, clip.duration = start, probe(target)
        start += clip.duration
        for language in languages:
            part = clips_dir / f"{clip.stem}.{language}.wav"
            part.unlink(missing_ok=True)
            code = runner(track_argv(ffmpeg, clip.tracks[language], clip.duration, typing, part))
            if code != 0 or not part.is_file():
                raise VideoError(f"step {clip.index} ({clip.step_id}), {language} track: ffmpeg exited with code {code}")
            track_parts[language].append(part)

    listing = video_dir / "clips.txt"
    listing.write_text(concat_list(made), encoding="utf-8")
    video = video_dir / "episode.mp4"
    video.unlink(missing_ok=True)
    code = runner([ffmpeg, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
                   "-c", "copy", "-movflags", "+faststart", str(video)])
    if code != 0 or not video.is_file():
        raise VideoError(f"concat: ffmpeg exited with code {code}")

    youtube = out_dir / "youtube"
    for language, parts in track_parts.items():
        listing = clips_dir / f"tracks.{language}.txt"
        listing.write_text(concat_list(parts), encoding="utf-8")
        track = youtube / "audio-tracks" / f"{language}.m4a"
        track.parent.mkdir(parents=True, exist_ok=True)
        track.unlink(missing_ok=True)
        code = runner([ffmpeg, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
                       "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-movflags", "+faststart", str(track)])
        if code != 0 or not track.is_file():
            raise VideoError(f"{language} track: ffmpeg exited with code {code}")

    (youtube / "subtitles").mkdir(parents=True, exist_ok=True)
    for language in (BASE_LANGUAGE, *languages):
        lines = [(clip.start + begin, clip.start + end, shown(text))
                 for clip, step in zip(clips, episode.steps)
                 for text, (begin, end) in zip(step.lines(language), clip.spoken[language])]
        (youtube / "subtitles" / f"{language}.sbv").write_text(sbv(lines), encoding="utf-8")

    total = sum(clip.duration for clip in clips)
    if episode.youtube:
        write_metadata(episode, {clip.step_id: clip.start for clip in clips}, total, youtube / "metadata")
    steps = []
    for clip, step in zip(clips, episode.steps):
        ends = clip.line_starts[1:] + [clip.duration - TAIL_SECONDS]
        steps.append({
            "id": clip.step_id, "start": round(clip.start, 3), "duration": round(clip.duration, 3),
            "lines": [{"text": text, "start": round(clip.start + begin, 3), "end": round(clip.start + end, 3)}
                      for text, begin, end in zip(step.narration, clip.line_starts, ends)],
        })
    timeline = {"episode": episode.name, "total_seconds": round(total, 3), "steps": steps}
    (video_dir / "timeline.json").write_text(json.dumps(timeline, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return VideoResult(video=video, total_seconds=total, clips=clips)

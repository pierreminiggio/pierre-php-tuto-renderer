"""HTML -> PNG with headless Chrome (one frame per step)."""
from __future__ import annotations

import copy
import json
import os
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import Callable, Mapping

from .animation import plan_beats
from .episode import load_episode, resolve_steps
from .pointer import parse_geometry, resolve_pointers
from .scenes import HEIGHT, WIDTH, render_scene

CHROME_NAMES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")
CHROME_TIMEOUT_SECONDS = 120

Runner = Callable[[list[str]], int]
Dumper = Callable[[list[str]], str]  # runs Chrome with --dump-dom and returns the DOM


class RenderError(Exception):
    pass


def find_chrome(env: Mapping[str, str] | None = None, which: Callable[[str], str | None] = shutil.which) -> str:
    env = os.environ if env is None else env
    configured = env.get("CHROME_BIN")
    if configured:
        if not Path(configured).is_file():
            raise RenderError(f"CHROME_BIN points to a file that does not exist: {configured}")
        return configured
    for name in CHROME_NAMES:
        found = which(name)
        if found:
            return found
    raise RenderError(f"Chrome not found: install one or set CHROME_BIN (looked for {', '.join(CHROME_NAMES)})")


def _chrome_base(chrome: str, profile: Path | None) -> list[str]:
    argv = [
        chrome, "--headless=new", "--no-sandbox", "--disable-gpu", "--hide-scrollbars",
        "--allow-file-access-from-files", "--force-device-scale-factor=1",
        "--disable-background-networking", "--disable-component-update", "--disable-features=Translate",
        f"--window-size={WIDTH},{HEIGHT}", "--virtual-time-budget=3000",
    ]
    if profile is not None:  # several Chromes at once need one profile each
        argv.append(f"--user-data-dir={profile.resolve()}")
    return argv


def chrome_argv(chrome: str, html_path: Path, png_path: Path, profile: Path | None = None) -> list[str]:
    html_path, png_path = html_path.resolve(), png_path.resolve()  # a file URI needs an absolute path
    return [*_chrome_base(chrome, profile), f"--screenshot={png_path}", html_path.as_uri()]


def dump_argv(chrome: str, html_path: Path, profile: Path | None = None) -> list[str]:
    return [*_chrome_base(chrome, profile), "--dump-dom", html_path.resolve().as_uri()]


def _run(argv: list[str]) -> int:
    try:
        return subprocess.run(  # list argv: no shell
            argv, check=False, capture_output=True, timeout=CHROME_TIMEOUT_SECONDS,
        ).returncode
    except subprocess.TimeoutExpired:
        return 124


def _dump(argv: list[str]) -> str:
    try:
        result = subprocess.run(argv, check=False, capture_output=True, text=True, timeout=CHROME_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        return ""
    return result.stdout


def render_frames(root: Path, episode_name: str, out_dir: Path,
                  runner: Runner | None = None, chrome: str | None = None) -> list[Path]:
    """Write out_dir/html/<frame>.html and out_dir/frames/<frame>.png for every step."""
    root, out_dir = root.resolve(), out_dir.resolve()
    episode = load_episode(root, episode_name)
    steps = resolve_steps(episode)
    runner = runner or _run
    chrome = chrome or find_chrome()
    fonts_url = (root / "assets" / "fonts").as_uri()

    html_dir, frames_dir = out_dir / "html", out_dir / "frames"
    html_dir.mkdir(parents=True, exist_ok=True)
    frames_dir.mkdir(parents=True, exist_ok=True)

    frames: list[Path] = []
    for step in steps:
        stem = f"step-{step.index:02d}-{step.id}"
        html_path, png_path = html_dir / f"{stem}.html", frames_dir / f"{stem}.png"
        html_path.write_text(render_scene(episode, step, fonts_url), encoding="utf-8")
        png_path.unlink(missing_ok=True)
        code = runner(chrome_argv(chrome, html_path, png_path))
        if code != 0:
            raise RenderError(f"step {step.index} ({step.id}): Chrome exited with code {code}")
        if not png_path.is_file():
            raise RenderError(f"step {step.index} ({step.id}): Chrome produced no image")
        frames.append(png_path)
    return frames


def render_animation(root: Path, episode_name: str, out_dir: Path, runner: Runner | None = None,
                     chrome: str | None = None, dumper: Dumper | None = None, workers: int | None = None) -> dict:
    """Render the screens of the typing (out/states) and write out/animation.json.

    Needs the final frames of render_frames. The last beat of a step is its final frame. The result
    lists, for every step, the beats (delay, frame, sound), the line of the narration during which the
    typing happens and the places where the mouse goes (read from the position of the parts of the screen).
    """
    root, out_dir = root.resolve(), out_dir.resolve()
    episode = load_episode(root, episode_name)
    steps = resolve_steps(episode)
    runner, dumper = runner or _run, dumper or _dump
    chrome = chrome or find_chrome()
    fonts_url = (root / "assets" / "fonts").as_uri()
    html_dir, profiles = out_dir / "html", out_dir / "profiles"
    profiles.mkdir(parents=True, exist_ok=True)

    jobs: dict[str, tuple[Path, Path, str, str]] = {}  # html text -> (html, png, step label, relative png)
    plan_steps = []
    last: dict[str, dict] = {}  # last state of each kind of middle band
    for position, step in enumerate(steps):
        stem = f"step-{step.index:02d}-{step.id}"
        beats = plan_beats(last.get(step.middle["type"]) if step.index > 1 else None, step.middle,
                           outgoing=steps[position - 1].middle if position else None)
        if step.index == 1 and not step.middle.get("save_as"):
            beats = beats[-1:]
        last[step.middle["type"]] = step.middle
        shown, clicks = [], []
        for number, beat in enumerate(beats):
            if number == len(beats) - 1:
                frame = f"frames/{stem}.png"
            else:
                frame = f"states/{stem}/{number:03d}.png"
                left = {k: v for k, v in step.left.items() if not (beat.unsaved and k == "open_file")}
                html = render_scene(episode, replace(step, left=left, middle=copy.deepcopy(beat.middle)), fonts_url)
                if html not in jobs:
                    jobs[html] = (html_dir / "states" / stem / f"{number:03d}.html", out_dir / frame,
                                  f"step {step.index} ({step.id})", frame)
                else:
                    frame = jobs[html][3]
                if beat.click:
                    clicks.append((number, beat.click, jobs[html][0]))
            shown.append({"delay": beat.delay, "frame": frame, "sound": beat.sound})
        plan_steps.append((step, stem, shown, clicks))

    def render(job: tuple[Path, Path, str, str]) -> None:
        html_path, png_path, label, _ = job
        html_path.parent.mkdir(parents=True, exist_ok=True)
        png_path.parent.mkdir(parents=True, exist_ok=True)
        html_path.write_text(next(h for h, j in jobs.items() if j is job), encoding="utf-8")
        png_path.unlink(missing_ok=True)
        profile = Path(tempfile.mkdtemp(prefix="chrome-", dir=profiles))
        try:
            code = runner(chrome_argv(chrome, html_path, png_path, profile))
        finally:
            shutil.rmtree(profile, ignore_errors=True)
        if code != 0:
            raise RenderError(f"{label}: Chrome exited with code {code}")
        if not png_path.is_file():
            raise RenderError(f"{label}: Chrome produced no image")

    with ThreadPoolExecutor(max_workers=workers or min(4, os.cpu_count() or 1)) as pool:
        list(pool.map(render, list(jobs.values())))

    def geometry_of(html_path: Path) -> dict:
        profile = Path(tempfile.mkdtemp(prefix="chrome-", dir=profiles))
        try:
            return parse_geometry(dumper(dump_argv(chrome, html_path, profile)))
        finally:
            shutil.rmtree(profile, ignore_errors=True)

    result_steps = []
    for step, stem, shown, clicks in plan_steps:
        label = f"step {step.index} ({step.id})"
        specs = step.pointer or ()
        pointer = resolve_pointers(label, specs, geometry_of(html_dir / f"{stem}.html") if specs else {})
        for number, target, html_path in clicks:
            spot = resolve_pointers(label, [{"target": target}], geometry_of(html_path))[0]
            pointer.append({"beat": number, "x": spot["x"], "y": spot["y"]})
        result_steps.append({
            "id": step.id, "index": step.index, "type_line": step.type_line or len(step.narration),
            "beats": shown, "pointer": pointer,
        })
    shutil.rmtree(profiles, ignore_errors=True)
    plan = {"episode": episode.name, "steps": result_steps}
    (out_dir / "animation.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return plan

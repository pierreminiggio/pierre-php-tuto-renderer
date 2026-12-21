"""HTML -> PNG with headless Chrome (one frame per step)."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Callable, Mapping

from .episode import load_episode, resolve_steps
from .scenes import HEIGHT, WIDTH, render_scene

CHROME_NAMES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")
CHROME_TIMEOUT_SECONDS = 120

Runner = Callable[[list[str]], int]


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


def chrome_argv(chrome: str, html_path: Path, png_path: Path) -> list[str]:
    html_path, png_path = html_path.resolve(), png_path.resolve()  # a file URI needs an absolute path
    return [
        chrome, "--headless=new", "--no-sandbox", "--disable-gpu", "--hide-scrollbars",
        "--allow-file-access-from-files", "--force-device-scale-factor=1",
        "--disable-background-networking", "--disable-component-update", "--disable-features=Translate",
        f"--window-size={WIDTH},{HEIGHT}", "--virtual-time-budget=3000",
        f"--screenshot={png_path}", html_path.as_uri(),
    ]


def _run(argv: list[str]) -> int:
    try:
        return subprocess.run(  # list argv: no shell
            argv, check=False, capture_output=True, timeout=CHROME_TIMEOUT_SECONDS,
        ).returncode
    except subprocess.TimeoutExpired:
        return 124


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

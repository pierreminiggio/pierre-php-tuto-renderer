"""The other videos an episode can show: assets/videos/videos.json, number -> title and thumbnail file."""
from __future__ import annotations

import base64
import json
from pathlib import Path


def load_videos(root: Path) -> dict[int, dict]:
    """Number -> {"title", "thumbnail"}: the picture is inlined, the screens stay self-contained."""
    folder = root / "assets" / "videos"
    index = folder / "videos.json"
    if not index.is_file():
        return {}
    videos = {}
    for number, video in json.loads(index.read_text(encoding="utf-8")).items():
        picture = base64.b64encode((folder / video["thumbnail"]).read_bytes()).decode("ascii")
        videos[int(number)] = {"title": video["title"], "thumbnail": f"data:image/jpeg;base64,{picture}"}
    return videos

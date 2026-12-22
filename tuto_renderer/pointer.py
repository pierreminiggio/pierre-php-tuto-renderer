"""The mouse pointer: where it goes, read from the position of the parts of the screen."""
from __future__ import annotations

import json
import re

_GEOMETRY = re.compile(r'<script[^>]*id="geometry"[^>]*>(.*?)</script>', re.S)


class PointerError(Exception):
    pass


def parse_geometry(dom: str) -> dict[str, tuple[int, int, int, int]]:
    """Targets of a page (x, y, width, height), written in its DOM by the geometry script."""
    match = _GEOMETRY.search(dom or "")
    if not match:
        raise PointerError("geometry not found in the page: did the fonts load?")
    try:
        data = json.loads(match.group(1))
    except json.JSONDecodeError as error:
        raise PointerError(f"geometry of the page is not valid JSON: {error}") from error
    return {name: tuple(int(value) for value in rect) for name, rect in data.items()}


def target_name(spec: dict) -> str:
    return f"code-{spec['line']}" if spec.get("line") else str(spec["target"])


def resolve_pointers(label: str, specs, geometry: dict[str, tuple[int, int, int, int]]) -> list[dict]:
    """[{'at': narration line, 'x': ..., 'y': ...}]: where the pointer goes during the step."""
    resolved = []
    for spec in specs or []:
        name = target_name(spec)
        if name not in geometry:
            raise PointerError(f"{label}: pointer target '{name}' is not on the screen "
                               f"(available: {', '.join(sorted(geometry)) or 'none'})")
        x, y, width, height = geometry[name]
        resolved.append({"at": int(spec.get("at") or 1), "x": x + width // 2, "y": y + height // 2})
    return resolved

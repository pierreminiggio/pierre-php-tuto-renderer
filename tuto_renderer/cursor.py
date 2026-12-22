"""The mouse pointer image: a white arrow with a dark outline, drawn without any image library."""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

SIZE = 48  # pixels; the tip is at the top left corner
SAMPLES = 4  # per pixel and per axis, for smooth edges
OUTLINE = 2.2  # pixels

# the arrow, in a 24 x 24 grid (tip at 1, 1)
ARROW = [(1.0, 1.0), (1.0, 17.0), (5.2, 13.2), (8.0, 19.6), (10.6, 18.4), (7.8, 12.2), (13.5, 12.2)]


def _inside(x: float, y: float) -> bool:
    inside = False
    for index, (x1, y1) in enumerate(ARROW):
        x2, y2 = ARROW[(index + 1) % len(ARROW)]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def _distance_to_edges(x: float, y: float) -> float:
    best = float("inf")
    for index, (x1, y1) in enumerate(ARROW):
        x2, y2 = ARROW[(index + 1) % len(ARROW)]
        dx, dy = x2 - x1, y2 - y1
        t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy)))
        best = min(best, ((x - (x1 + t * dx)) ** 2 + (y - (y1 + t * dy)) ** 2) ** 0.5)
    return best


def _chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def write_cursor_png(path: Path) -> None:
    scale = SIZE / 24 * 0.85
    rows = []
    for py in range(SIZE):
        row = bytearray([0])
        for px in range(SIZE):
            fill = edge = 0
            for sy in range(SAMPLES):
                for sx in range(SAMPLES):
                    x = (px + (sx + 0.5) / SAMPLES) / scale
                    y = (py + (sy + 0.5) / SAMPLES) / scale
                    if _inside(x, y):
                        fill += 1
                    elif _distance_to_edges(x, y) * scale <= OUTLINE:
                        edge += 1
            total = SAMPLES * SAMPLES
            alpha = (fill + edge) / total
            white = fill / (fill + edge) if fill + edge else 0.0
            level = int(round(255 * white + 30 * (1 - white)))
            row += bytes([level, level, level, int(round(alpha * 255))])
        rows.append(bytes(row))
    header = struct.pack(">IIBBBBB", SIZE, SIZE, 8, 6, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", header) + _chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + _chunk(b"IEND", b"")
    path.write_bytes(png)

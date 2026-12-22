import struct
import zlib

from tuto_renderer.cursor import SIZE, write_cursor_png


def decode(path):
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    width, height, depth, color = struct.unpack(">IIBB", data[16:26])
    position, idat = 8, b""
    while position < len(data):
        length, kind = struct.unpack(">I4s", data[position:position + 8])
        if kind == b"IDAT":
            idat += data[position + 8:position + 8 + length]
        position += 12 + length
    raw = zlib.decompress(idat)
    stride = width * 4 + 1
    rows = [raw[i * stride + 1:(i + 1) * stride] for i in range(height)]
    assert all(raw[i * stride] == 0 for i in range(height))
    return width, height, depth, color, [[tuple(row[x * 4:x * 4 + 4]) for x in range(width)] for row in rows]


def test_the_cursor_is_a_transparent_rgba_png(tmp_path):
    path = tmp_path / "cursor.png"
    write_cursor_png(path)
    width, height, depth, color, pixels = decode(path)
    assert (width, height, depth, color) == (SIZE, SIZE, 8, 6)
    assert pixels[-1][-1][3] == 0  # the far corner is transparent
    alphas = [p[3] for row in pixels for p in row]
    assert max(alphas) == 255 and 0.05 < sum(1 for a in alphas if a) / len(alphas) < 0.6


def test_the_tip_is_at_the_top_left_and_the_arrow_is_white_with_a_dark_outline(tmp_path):
    path = tmp_path / "cursor.png"
    write_cursor_png(path)
    pixels = decode(path)[4]
    tip = next(p for row in pixels[:6] for p in row[:6] if p[3] > 0)
    assert tip[3] > 0
    colors = {p[:3] for row in pixels for p in row if p[3] == 255}
    assert (255, 255, 255) in colors and any(max(c) < 60 for c in colors)


def test_the_png_is_deterministic(tmp_path):
    write_cursor_png(tmp_path / "a.png")
    write_cursor_png(tmp_path / "b.png")
    assert (tmp_path / "a.png").read_bytes() == (tmp_path / "b.png").read_bytes()

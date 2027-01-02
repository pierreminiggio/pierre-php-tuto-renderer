"""viewer.html: reads the scripts of the episodes folder in a browser."""
import functools
import http.server
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
VIEWER = ROOT / "viewer.html"
CHROME = next((path for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")
               if (path := shutil.which(name))), None)


def test_the_viewer_is_one_self_contained_file_and_is_documented():
    page = VIEWER.read_text(encoding="utf-8")
    assert "<script src" not in page and "<link " not in page
    assert "innerHTML" not in page  # a script holds HTML samples: they are shown, never run
    assert "viewer.html" in (ROOT / "README.md").read_text(encoding="utf-8")


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def dump(tmp_path: Path, fragment: str) -> str:
    handler = functools.partial(Quiet, directory=str(ROOT))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/viewer.html{fragment}"
        return subprocess.run(
            [CHROME, "--headless", "--no-sandbox", "--disable-gpu", f"--user-data-dir={tmp_path}",
             "--no-proxy-server", "--disable-background-networking", "--virtual-time-budget=5000", "--dump-dom", url],
            capture_output=True, text=True, encoding="utf-8", timeout=60).stdout
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.skipif(CHROME is None, reason="needs Chrome")
def test_served_over_http_it_lists_the_episodes_and_shows_the_picked_one(tmp_path):
    html = dump(tmp_path, "#11-tableaux")
    for folder in (ROOT / "episodes").iterdir():
        assert f'data-episode="{folder.name}"' in html, folder.name
    assert html.index('data-episode="9-') < html.index('data-episode="10-')  # by number, not by name
    assert "Les tableaux en PHP (array)" in html
    assert 'id="step-read-first"' in html

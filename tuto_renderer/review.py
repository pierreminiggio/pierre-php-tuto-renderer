"""The review bundle: a zip with the new voices and a page to listen to them and list the bad ones.

The page works offline (no network, no dependency). It builds its rows with textContent only: what is said comes from
the narration of the episode and is data, never markup.
"""
from __future__ import annotations

import io
import json
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from .audio import Decoder, cut_point, frame_levels
from .episode import Episode
from .languages import BASE_LANGUAGE
from .speech import shown
from .voice import VoiceJob


@dataclass(frozen=True)
class ReviewItem:
    job: VoiceJob
    audio: bytes
    warning: str | None = None


def tail_warning(audio: bytes, job: VoiceJob, decoder: Decoder) -> str | None:
    """A hint for the review: something is heard after the speech (a stray syllable, a noise). Never a cut."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "segment.mp3"
        path.write_bytes(audio)
        samples, rate = decoder(path)
    keyword = job.lang != job.track  # a keyword cut out of a sentence of another language
    cut = cut_point(frame_levels(samples, rate), job.text, job.lang, keyword) if len(samples) else None
    return None if cut is None else f"something is heard after the speech, from about {cut:.1f} s: check the end"


def _script_safe(data: str) -> str:
    return data.replace("<", "\\u003c")  # valid JSON, and nothing in the data can close or open a script


def render_html(episode: Episode, items: Sequence[ReviewItem]) -> str:
    rows = [{
        "stem": item.job.stem, "step": item.job.step_id, "text": item.job.text, "lang": item.job.lang,
        "track": item.job.track,
        "line": shown(episode.steps[item.job.step_index - 1].lines(item.job.track)[item.job.line - 1]),
        "source": (None if item.job.track == BASE_LANGUAGE
                   else episode.steps[item.job.step_index - 1].narration[item.job.line - 1]),
        "audio": f"audio/{item.job.stem}.mp3", "warning": item.warning,
    } for item in items]
    data = _script_safe(json.dumps({"episode": episode.name, "items": rows}, ensure_ascii=False))
    return PAGE.replace("__DATA__", data)


def build_review(episode: Episode, items: Sequence[ReviewItem]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as bundle:  # mp3 is already compressed
        bundle.writestr("review.html", render_html(episode, items))
        for item in items:
            bundle.writestr(f"audio/{item.job.stem}.mp3", item.audio)
    return buffer.getvalue()


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Voice review</title>
<style>
body{font:16px system-ui,sans-serif;max-width:60rem;margin:2rem auto;padding:0 1rem;background:#0f1117;color:#e6e8ee}
h1{font-size:1.3rem} .help{color:#a8afc0;line-height:1.5}
.row{border:1px solid #2a2f3d;border-radius:8px;padding:.8rem 1rem;margin:.7rem 0;background:#161a24}
.row.bad{border-color:#e5484d;background:#2a1517} .row.warn{border-color:#d9a21b}
.meta{font-size:.8rem;color:#8f97aa} .text{font-size:1.1rem;margin:.3rem 0}
.en{background:#5b8def;color:#fff;border-radius:4px;padding:0 .35rem;font-size:.75rem;margin-left:.4rem}
.warning{color:#f5c542;font-size:.9rem} .line{color:#a8afc0;font-size:.9rem}
.controls{display:flex;gap:1rem;align-items:center;margin-top:.4rem} audio{flex:1}
#out{width:100%;height:4rem;margin-top:.5rem;background:#0f1117;color:#e6e8ee;border:1px solid #2a2f3d;border-radius:6px;padding:.5rem;font:inherit}
button{padding:.45rem .9rem;border-radius:6px;border:0;background:#5b8def;color:#fff;font:inherit;cursor:pointer}
.bar{position:sticky;bottom:0;background:#0f1117;padding:.8rem 0;border-top:1px solid #2a2f3d}
</style></head><body>
<h1 id="title">Voice review</h1>
<p class="help">Listen to each voice. Tick <b>Bad</b> on the ones to redo (tails, noise, wrong word). Then run the workflow
again with the list below as <b>regenerate</b>, and tick <b>approve</b> to approve all the other voices of the episode.</p>
<button id="play-all" type="button">Play all</button>
<div id="rows"></div>
<div class="bar"><div id="count"></div>
<textarea id="out" readonly placeholder="regenerate: (no bad voice)"></textarea>
<button id="copy" type="button">Copy the regenerate list</button></div>
<script type="application/json" id="data">__DATA__</script>
<script>
const data = JSON.parse(document.getElementById("data").textContent);
document.getElementById("title").textContent = "Voice review: " + data.episode;
const rows = document.getElementById("rows"), out = document.getElementById("out");
const bad = new Set(), players = [];
let playingAll = null;  // index of the voice "Play all" is on, null when it is off
function setPlayingAll(index) {
  playingAll = index;
  document.getElementById("play-all").textContent = index === null ? "Play all" : "Stop";
}
function playFrom(index) {
  setPlayingAll(index);
  players[index].currentTime = 0;
  players[index].play();
}
function refresh() {
  const list = data.items.map(i => i.stem).filter(s => bad.has(s));
  out.value = list.join(",");
  document.getElementById("count").textContent = list.length + " bad of " + data.items.length;
}
data.items.forEach((item, index) => {
  const row = document.createElement("div");
  row.className = "row" + (item.warning ? " warn" : "");
  const meta = document.createElement("div");
  meta.className = "meta";
  meta.textContent = (index + 1) + "/" + data.items.length + " · " + item.track.toUpperCase() + " track · "
    + item.step + " · " + item.stem;
  const text = document.createElement("div");
  text.className = "text";
  text.textContent = item.text;
  if (item.lang !== item.track) {  // a keyword said by the English voice
    const tag = document.createElement("span");
    tag.className = "en";
    tag.textContent = item.lang.toUpperCase();
    text.appendChild(tag);
  }
  const line = document.createElement("div");
  line.className = "line";
  line.textContent = item.line;
  row.append(meta, text, line);
  if (item.source) {
    const source = document.createElement("div");
    source.className = "line";
    source.textContent = "FR: " + item.source;
    row.appendChild(source);
  }
  if (item.warning) {
    const warning = document.createElement("div");
    warning.className = "warning";
    warning.textContent = "\\u26a0 " + item.warning;
    row.appendChild(warning);
  }
  const controls = document.createElement("div");
  controls.className = "controls";
  const audio = document.createElement("audio");
  audio.controls = true;
  audio.preload = "none";
  audio.src = item.audio;
  players.push(audio);
  audio.addEventListener("play", () => {
    players.forEach(other => { if (other !== audio) other.pause(); });
    if (index !== playingAll) setPlayingAll(null);  // a voice picked by hand ends "Play all"
  });
  audio.addEventListener("ended", () => {
    if (index !== playingAll) return;
    if (index + 1 < players.length) playFrom(index + 1); else setPlayingAll(null);
  });
  const label = document.createElement("label");
  const box = document.createElement("input");
  box.type = "checkbox";
  box.addEventListener("change", () => {
    if (box.checked) bad.add(item.stem); else bad.delete(item.stem);
    row.classList.toggle("bad", box.checked);
    refresh();
  });
  label.append(box, " Bad");
  controls.append(audio, label);
  row.appendChild(controls);
  rows.appendChild(row);
});
document.getElementById("play-all").addEventListener("click", () => {
  if (playingAll === null) { if (players.length) playFrom(0); return; }
  players[playingAll].pause();
  setPlayingAll(null);
});
document.getElementById("copy").addEventListener("click", () => {
  out.select();
  if (navigator.clipboard) navigator.clipboard.writeText(out.value).catch(() => document.execCommand("copy"));
  else document.execCommand("copy");
});
refresh();
</script></body></html>
"""

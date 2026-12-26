"""The review bundle: a local page to listen to the new voices and list the bad ones."""
import array
import io
import json
import re
import zipfile

from tests.test_voice import E, I, R, episode
from tuto_renderer.episode import Episode, Step
from tuto_renderer.review import ReviewItem, build_review, render_html, tail_warning
from tuto_renderer.voice import VoiceJob, plan_jobs

JOBS = {job.stem: job for job in plan_jobs(episode())}


def items(warnings=None):
    warnings = warnings or {}
    return [ReviewItem(JOBS[stem], f"audio-{stem}".encode(), warnings.get(stem)) for stem in (I, R, E)]


def data_of(html):
    return json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', html, re.S).group(1))


class TestBundle:
    def test_the_zip_holds_the_page_and_the_audio_named_after_the_segments(self):
        bundle = zipfile.ZipFile(io.BytesIO(build_review(episode(), items())))
        assert sorted(bundle.namelist()) == sorted(["review.html"] + [f"audio/{s}.mp3" for s in (I, R, E)])
        assert bundle.read(f"audio/{R}.mp3") == f"audio-{R}".encode()

    def test_the_page_lists_the_segments_in_order_with_their_context(self):
        data = data_of(render_html(episode(), items()))
        assert [d["stem"] for d in data["items"]] == [I, R, E]
        assert data["items"][1]["text"] == "Si j'exécute, on voit le message."  # the segment
        assert data["items"][1]["line"] == "Si j'exécute, on voit le message."  # its narration line
        assert data["items"][1]["step"] == "run" and data["items"][1]["audio"] == f"audio/{R}.mp3"
        assert data["episode"] == "8-conditions"

    def test_english_segments_are_marked(self):
        ep = Episode(number=8, slug="x", title="t", title_file="t.txt",
                     steps=(Step("k", ['Je mets "if" ici'], None, None, None),))
        item = ReviewItem(plan_jobs(ep)[1], b"x", None)
        assert data_of(render_html(ep, [item]))["items"][0]["lang"] == "en"

    def test_a_warning_is_given_to_the_page(self):
        data = data_of(render_html(episode(), items({R: "something is heard after 1.6 s"})))
        assert [d["warning"] for d in data["items"]] == [None, "something is heard after 1.6 s", None]

    def test_the_page_says_what_to_do_with_the_list(self):
        html = render_html(episode(), items())
        assert "regenerate" in html and "approve" in html

    def test_text_cannot_break_out_of_the_data_script(self):
        evil = ReviewItem(VoiceJob(1, "intro", 1, 1, "fr", I, "</script><script>alert(1)</script>"), b"x", None)
        html = render_html(episode(), [evil])
        assert html.count("</script>") == 2 and html.count("<script") == 2  # our two scripts, nothing else
        assert "alert(1)</script>" not in html
        assert data_of(html)["items"][0]["text"] == "</script><script>alert(1)</script>"

    def test_the_page_builds_its_rows_with_textContent_never_innerHTML(self):
        html = render_html(episode(), items())
        assert "innerHTML" not in html and "textContent" in html

    def test_the_page_loads_nothing_from_the_internet(self):
        assert not re.search(r"https?://", render_html(episode(), items()))


class TestTailWarning:
    def decoder(self, samples):
        return lambda path: (array.array("h", samples), 100)

    def test_a_clean_segment_has_no_warning(self):
        assert tail_warning(b"mp3", JOBS[I], self.decoder([1000] * 150 + [0] * 30)) is None

    def test_something_heard_after_the_speech_is_a_warning_with_its_position(self):
        warning = tail_warning(b"mp3", JOBS[I], self.decoder([1000] * 150 + [0] * 42 + [1000] * 34))
        assert warning and "1.6 s" in warning

    def test_a_decoder_that_finds_nothing_gives_no_warning(self):
        assert tail_warning(b"mp3", JOBS[I], self.decoder([])) is None

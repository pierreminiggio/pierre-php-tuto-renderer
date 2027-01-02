"""The review bundle: a local page to listen to the new voices and list the bad ones."""
import array
import io
import json
import re
import zipfile

import pytest

from tests.test_voice import E, I, R, episode
from tuto_renderer.episode import Episode, Step
from tuto_renderer.render import RenderError, _dump, dump_argv, find_chrome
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
        assert sorted(bundle.namelist()) == sorted(["review.html", "review.json"] + [f"audio/{s}.mp3" for s in (I, R, E)])
        assert bundle.read(f"audio/{R}.mp3") == f"audio-{R}".encode()

    def test_the_zip_also_holds_the_same_data_for_programs(self):
        # pierre-youtube-content-manager reads it to run the validation in a Telegram chat
        bundle = zipfile.ZipFile(io.BytesIO(build_review(episode(), items({R: "a tail"}))))
        assert json.loads(bundle.read("review.json")) == data_of(bundle.read("review.html").decode("utf-8"))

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


# Replaces the real playback of the page: play() and pause() only change a flag and, like a browser, send their event
# later. finish(i) is the end of voice i. The scenario writes what it saw in <pre id="result">.
PLAYER_STUB = """
<script>
const audios = [...document.querySelectorAll("audio")], log = [];
const later = () => new Promise(done => setTimeout(done, 10));
const emit = (audio, name) => setTimeout(() => audio.dispatchEvent(new Event(name)), 0);
audios.forEach((audio, i) => {
  let paused = true, time = 0;
  Object.defineProperty(audio, "paused", {get: () => paused});
  Object.defineProperty(audio, "currentTime", {get: () => time, set: value => { time = value; }});
  audio.play = () => {
    if (paused) { paused = false; log.push(i); emit(audio, "play"); }
    return Promise.resolve();
  };
  audio.pause = () => { if (!paused) { paused = true; emit(audio, "pause"); } };
});
const playing = () => audios.map((a, i) => a.paused ? null : i).filter(i => i !== null);
const click = async i => { audios[i].play(); await later(); };
const finish = async i => { audios[i].pause(); emit(audios[i], "ended"); await later(); };
const button = () => document.getElementById("play-all");
const press = async () => { button().click(); await later(); };
(async () => {
  const seen = await (async () => { __SCENARIO__ })();
  const result = document.createElement("pre");
  result.id = "result";
  result.textContent = JSON.stringify(seen);
  document.body.appendChild(result);
})();
</script></body>"""


class TestPlayback:
    """The page in a real Chrome (skipped without one), with three voices."""

    def play(self, tmp_path, scenario, shown_items=None):
        try:
            chrome = find_chrome()
        except RenderError:
            pytest.skip("no Chrome installed")
        page = tmp_path / "review.html"
        stub = PLAYER_STUB.replace("__SCENARIO__", scenario)
        page.write_text(render_html(episode(), shown_items or items()).replace("</body>", stub), encoding="utf-8")
        dom = _dump(dump_argv(chrome, page, tmp_path / "profile"))
        found = re.search(r'<pre id="result">(.*?)</pre>', dom, re.S)
        assert found, "the scenario did not finish"
        return json.loads(found.group(1))

    def test_playing_a_voice_plays_only_that_one(self, tmp_path):
        seen = self.play(tmp_path, "await click(0); await finish(0); return {log, playing: playing()};")
        assert seen == {"log": [0], "playing": []}

    def test_starting_a_voice_stops_the_one_being_played(self, tmp_path):
        seen = self.play(tmp_path, "await click(0); await click(2); return playing();")
        assert seen == [2]

    def test_play_all_plays_every_voice_in_order_from_the_top(self, tmp_path):
        seen = self.play(tmp_path, """
            const labels = [button().textContent];
            await press(); labels.push(button().textContent);
            await finish(0); await finish(1); await finish(2);
            labels.push(button().textContent);
            return {log, labels, playing: playing()};""")
        assert seen == {"log": [0, 1, 2], "labels": ["Play all", "Stop", "Play all"], "playing": []}

    def test_stop_ends_play_all(self, tmp_path):
        seen = self.play(tmp_path, """
            await press(); await finish(0); await press();
            return {log, label: button().textContent, playing: playing()};""")
        assert seen == {"log": [0, 1], "label": "Play all", "playing": []}

    def test_playing_another_voice_ends_play_all(self, tmp_path):
        seen = self.play(tmp_path, """
            await press(); await click(2); await finish(2);
            return {log, label: button().textContent, playing: playing()};""")
        assert seen == {"log": [0, 2], "label": "Play all", "playing": []}

    def test_play_all_starts_each_voice_at_its_beginning(self, tmp_path):
        seen = self.play(tmp_path, """
            audios[0].currentTime = 3; audios[1].currentTime = 2;
            await press();
            const first = audios[0].currentTime;
            await finish(0);
            return [first, audios[1].currentTime];""")
        assert seen == [0, 0]


class TestLanguages:
    def test_every_language_is_listed_with_its_french_line_to_check_the_translation(self):
        step = Step("intro", ["Bonjour."], None, None, None, translations={"en": ["Hello."]})
        ep = Episode(number=8, slug="x", title="t", title_file="t.txt", steps=(step,))
        rows = data_of(render_html(ep, [ReviewItem(job, b"x") for job in plan_jobs(ep, ("en",))]))["items"]
        assert [(r["track"], r["line"], r["source"]) for r in rows] == [
            ("fr", "Bonjour.", None), ("en", "Hello.", "Bonjour.")]
        assert rows[1]["audio"] == "audio/8-01-intro-l1s1-en.mp3"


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


def marked_items(new=(R,)):
    return [ReviewItem(JOBS[s], b"x", new=s in new, approved=s not in new) for s in (I, R, E)]


class TestNewAndCached:
    def test_the_page_is_told_what_is_new_and_what_is_approved(self):
        rows = data_of(render_html(episode(), marked_items()))["items"]
        assert [(r["new"], r["approved"]) for r in rows] == [(False, True), (True, False), (False, True)]


class TestFilter:
    """The toggle between the new voices and all of them, in a real Chrome."""

    SEEN = ("const shown = () => [...document.querySelectorAll('.row')].map((r, i) => r.hidden ? null : i)"
            ".filter(i => i !== null); const toggle = () => document.getElementById('filter');")

    play = TestPlayback.play

    def see(self, tmp_path, scenario, items_=None):
        return self.play(tmp_path, self.SEEN + scenario, items_ or marked_items())

    def test_only_the_new_voices_are_shown_first_and_the_button_shows_all(self, tmp_path):
        seen = self.see(tmp_path, """
            const before = [shown(), toggle().textContent];
            toggle().click();
            const all = [shown(), toggle().textContent];
            toggle().click();
            return [before, all, shown()];""")
        assert seen == [[[1], "Show all (3)"], [[0, 1, 2], "Show new only (1)"], [1]]

    def test_without_any_new_voice_everything_is_shown(self, tmp_path):
        seen = self.see(tmp_path, "return [shown(), toggle().disabled];", marked_items(new=()))
        assert seen == [[0, 1, 2], True]

    def test_play_all_goes_from_a_new_voice_to_the_next_one(self, tmp_path):
        seen = self.see(tmp_path, "await press(); await finish(0); await finish(2); return {log, playing: playing()};",
                        marked_items(new=(I, E)))
        assert seen == {"log": [0, 2], "playing": []}

    def test_changing_the_view_stops_play_all(self, tmp_path):
        seen = self.see(tmp_path, """
            await press(); toggle().click(); await later();
            return [button().textContent, playing()];""")
        assert seen == ["Play all", []]


class TestValidateOneByOne:
    """One voice at a time with thumbs up or down, in a real Chrome."""

    SEEN = TestFilter.SEEN + """
        const byId = id => document.getElementById(id);
        const tap = async id => { byId(id).click(); await later(); };
        const list = () => byId('out').value;
        const panel = () => [byId('validate-panel').hidden, byId('validate-progress').textContent];
    """
    play = TestPlayback.play

    def see(self, tmp_path, scenario, shown_items=None):
        return self.play(tmp_path, self.SEEN + scenario, shown_items or items())

    def test_each_voice_plays_by_itself_and_a_choice_moves_to_the_next(self, tmp_path):
        seen = self.see(tmp_path, """
            const first = byId('validate-panel').hidden;
            await tap('validate'); const one = [panel(), playing()];
            await tap('thumb-down'); const two = [panel(), playing(), list()];
            await tap('thumb-up'); return [first, one, two, playing(), list()];""")
        assert seen == [True, [[False, "1 of 3"], [0]], [[False, "2 of 3"], [1], I], [2], I]

    def test_the_end_is_announced_once_every_voice_has_a_choice(self, tmp_path):
        seen = self.see(tmp_path, """
            await tap('validate'); await tap('thumb-down'); await tap('thumb-up'); await tap('thumb-down');
            return [byId('validate-done').textContent, byId('validate-current').hidden, byId('restart').hidden,
                    playing(), list()];""")
        assert seen == ["You checked all 3 recordings: 2 to regenerate.", True, False, [], f"{I},{E}"]

    def test_restart_clears_the_choices_and_starts_again(self, tmp_path):
        seen = self.see(tmp_path, """
            await tap('validate'); await tap('thumb-down'); await tap('thumb-up'); await tap('thumb-up');
            await tap('restart');
            return [panel(), playing(), list(), byId('validate-current').hidden, byId('restart').hidden];""")
        assert seen == [[False, "1 of 3"], [0], "", False, True]

    def test_only_the_displayed_voices_are_cycled_through(self, tmp_path):
        seen = self.see(tmp_path, """
            await tap('validate'); const one = [panel(), playing()];
            await tap('thumb-down');
            return [one, byId('validate-done').textContent, list()];""", marked_items())
        assert seen == [[[False, "1 of 1"], [1]], "You checked all 1 recording: 1 to regenerate.", R]

    def test_changing_the_view_or_play_all_ends_the_validation(self, tmp_path):
        seen = self.see(tmp_path, """
            await tap('validate'); await tap('filter'); const filtered = [byId('validate-panel').hidden, playing()];
            await tap('validate'); await tap('play-all');
            return [filtered, byId('validate-panel').hidden];""", marked_items())
        assert seen == [[True, []], True]

    def test_the_validation_can_be_left_and_keeps_the_choices(self, tmp_path):
        seen = self.see(tmp_path, """
            await tap('validate'); await tap('thumb-down'); await tap('leave');
            return [byId('validate-panel').hidden, playing(), list()];""")
        assert seen == [True, [], I]

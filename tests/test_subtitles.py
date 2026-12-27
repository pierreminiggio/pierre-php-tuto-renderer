"""Subtitle files (.sbv), one per language."""
from tuto_renderer.subtitles import MAX_COLUMNS, sbv, timestamp


def test_a_time():
    assert timestamp(0) == "0:00:00.000"
    assert timestamp(3725.4567) == "1:02:05.457"


def test_the_cues():
    assert sbv([(0.25, 1.5, "Bonjour."), (2.0, 3.0, "Salut.")]) == (
        "0:00:00.250,0:00:01.500\nBonjour.\n\n0:00:02.000,0:00:03.000\nSalut.\n")


def test_a_long_line_is_cut_into_cues_of_two_short_lines():
    text = " ".join(["mot"] * 60)
    cues = [block.split("\n") for block in sbv([(10.0, 22.0, text)]).strip().split("\n\n")]
    assert len(cues) > 1
    assert all(len(cue) <= 3 and all(len(row) <= MAX_COLUMNS for row in cue[1:]) for cue in cues)
    assert " ".join(row for cue in cues for row in cue[1:]) == text
    assert cues[0][0].startswith("0:00:10.000,") and cues[-1][0].endswith(",0:00:22.000")


def test_french_punctuation_never_starts_a_row():
    text = "Et salut à toutes et à tous, c'est Pierre ! Et aujourd'hui : un tutoriel."
    rows = [row for row in sbv([(0.0, 6.0, text)]).split("\n") if row and not row.startswith("0:")]
    assert not any(row[0] in "!?:;»" for row in rows) and " ".join(rows) == text

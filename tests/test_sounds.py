import wave

import pytest

from tuto_renderer.sounds import RATE, click, write_typing_wav


def read(path):
    with wave.open(str(path), "rb") as audio:
        return audio.getnchannels(), audio.getsampwidth(), audio.getframerate(), audio.getnframes(), audio.readframes(audio.getnframes())


def samples(frames):
    return [int.from_bytes(frames[i:i + 2], "little", signed=True) for i in range(0, len(frames), 2)]


def test_a_click_is_short_audible_and_deterministic():
    first = click("key", 0)
    assert first == click("key", 0)
    assert 0.02 * RATE <= len(first) <= 0.15 * RATE
    assert max(abs(v) for v in first) > 0.2 and max(abs(v) for v in first) <= 1.0
    assert abs(first[-1]) < 0.01  # fades out


def test_every_kind_exists_and_the_variants_differ():
    for kind in ("key", "space", "enter", "back"):
        assert click(kind, 0) != click(kind, 1)
    assert len(click("enter", 0)) > len(click("key", 0)) or max(click("enter", 0)) > max(click("key", 0))


def test_an_unknown_kind_is_an_error():
    with pytest.raises(ValueError):
        click("boom", 0)


def test_the_wav_is_mono_16_bit_and_as_long_as_asked(tmp_path):
    path = tmp_path / "typing.wav"
    write_typing_wav(path, [(0.5, "key"), (1.0, "enter")], duration=2.0)
    channels, width, rate, count, frames = read(path)
    assert (channels, width, rate) == (1, 2, RATE) and count == int(2.0 * RATE)
    values = samples(frames)
    assert all(v == 0 for v in values[: int(0.49 * RATE)])
    assert any(v != 0 for v in values[int(0.5 * RATE): int(0.56 * RATE)])
    assert any(v != 0 for v in values[int(1.0 * RATE): int(1.06 * RATE)])
    assert all(v == 0 for v in values[int(1.3 * RATE):])


def test_a_click_that_ends_after_the_duration_is_cut(tmp_path):
    path = tmp_path / "t.wav"
    write_typing_wav(path, [(0.99, "enter")], duration=1.0)
    assert read(path)[3] == RATE


def test_no_events_gives_silence(tmp_path):
    path = tmp_path / "t.wav"
    write_typing_wav(path, [], duration=0.5)
    assert set(samples(read(path)[4])) == {0}


def test_overlapping_clicks_never_clip(tmp_path):
    path = tmp_path / "t.wav"
    write_typing_wav(path, [(0.1, "enter")] * 30, duration=0.5)
    assert max(abs(v) for v in samples(read(path)[4])) <= 32767


def test_the_keys_are_cut_from_the_recording_of_a_real_keyboard():
    from tuto_renderer.sounds import SOUNDS_DIR
    for kind in ("key", "space", "enter", "back"):
        files = sorted(SOUNDS_DIR.glob(f"{kind}-*.wav"))
        assert len(files) >= 2, kind
        channels, width, rate, count, frames = read(files[0])
        assert (channels, width, rate) == (1, 2, RATE)
        assert click(kind, 0) == [v / 32767 for v in samples(frames)]


def test_git_keeps_the_keyboard_takes_although_it_ignores_wav_files():
    from pathlib import Path
    rules = (Path(__file__).resolve().parent.parent / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert rules.index("!assets/sounds/*.wav") > rules.index("*.wav")

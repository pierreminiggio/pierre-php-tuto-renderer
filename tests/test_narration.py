from tuto_renderer.episode import Episode, Step
from tuto_renderer.narration import segment_stem


def test_segment_stem_is_unique_per_segment_and_a_valid_output_name():
    step = Step("intro", ["a"], None, None, None)
    episode = Episode(number=8, slug="conditions", title="t", title_file="t.txt", steps=(step,))
    assert segment_stem(episode, 1, "intro", 1, 1) == "8-01-intro-l1s1"
    assert segment_stem(episode, 12, "else", 2, 3) == "8-12-else-l2s3"

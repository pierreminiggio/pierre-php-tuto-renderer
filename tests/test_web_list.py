"""A list in the web band, and the short echo tag in the code band."""
from tuto_renderer.highlight import highlight_php
from tuto_renderer.scenes import _right_web


def test_the_web_page_shows_a_list_with_one_target_per_item():
    html = _right_web({"items": ["Pain", "<b>Lait</b>"]})
    assert '<ul><li data-target="item-1">Pain</li><li data-target="item-2">&lt;b&gt;Lait' in html


def test_a_page_without_items_has_no_list():
    assert "<ul>" not in _right_web({"heading": "Bonjour"})


def test_the_short_echo_tag_is_one_tag():
    assert ("tag", "<?=") in highlight_php('<h1><?= $nom ?></h1>')

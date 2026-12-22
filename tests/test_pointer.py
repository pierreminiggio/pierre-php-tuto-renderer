import pytest

from tuto_renderer.pointer import PointerError, parse_geometry, resolve_pointers, target_name

DOM = ('<html><head><script type="application/json" id="geometry">'
       '{"code-3":[100,200,300,52],"example":[1400,500,400,200]}</script></head><body></body></html>')


def test_geometry_is_read_from_the_dumped_dom():
    assert parse_geometry(DOM) == {"code-3": (100, 200, 300, 52), "example": (1400, 500, 400, 200)}


def test_a_dom_without_geometry_is_an_error():
    with pytest.raises(PointerError, match="geometry"):
        parse_geometry("<html></html>")


def test_a_line_is_the_target_code_n_and_a_name_is_used_as_it_is():
    assert target_name({"band": "middle", "line": 3}) == "code-3"
    assert target_name({"band": "right", "target": "example"}) == "example"


def test_pointers_are_resolved_to_the_center_of_their_target():
    specs = [{"at": 1, "band": "middle", "line": 3}, {"at": 2, "band": "right", "target": "example"}]
    assert resolve_pointers("step 2 (a)", specs, parse_geometry(DOM)) == [
        {"at": 1, "x": 250, "y": 226}, {"at": 2, "x": 1600, "y": 600},
    ]


def test_the_line_of_narration_defaults_to_the_first():
    assert resolve_pointers("s", [{"band": "right", "target": "example"}], parse_geometry(DOM))[0]["at"] == 1


def test_an_unknown_target_is_reported_with_the_known_ones():
    with pytest.raises(PointerError, match=r"step 2 \(a\).*'nothing'.*example"):
        resolve_pointers("step 2 (a)", [{"band": "right", "target": "nothing"}], parse_geometry(DOM))


def test_no_pointer_gives_an_empty_list():
    assert resolve_pointers("s", None, {}) == []

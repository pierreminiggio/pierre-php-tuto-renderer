import pytest

from tuto_renderer.highlight import highlight_php


def kinds(line: str) -> list[tuple[str, str]]:
    """Tokens without the plain whitespace between them."""
    return [(kind, text) for kind, text in highlight_php(line) if not (kind == "plain" and not text.strip())]


def test_open_tag():
    assert kinds("<?php") == [("tag", "<?php")]


def test_close_tag():
    assert kinds("?>") == [("tag", "?>")]


def test_assignment():
    assert kinds("$age = 20;") == [
        ("variable", "$age"), ("operator", "="), ("number", "20"), ("punct", ";"),
    ]


def test_echo_a_string():
    assert kinds('echo "Tu es majeur";') == [
        ("keyword", "echo"), ("string", '"Tu es majeur"'), ("punct", ";"),
    ]


def test_if_condition():
    assert kinds("if ($age >= 18) {") == [
        ("keyword", "if"), ("punct", "("), ("variable", "$age"), ("operator", ">="),
        ("number", "18"), ("punct", ")"), ("punct", "{"),
    ]


def test_elseif_between_braces():
    assert kinds("} elseif ($age < 0) {") == [
        ("punct", "}"), ("keyword", "elseif"), ("punct", "("), ("variable", "$age"),
        ("operator", "<"), ("number", "0"), ("punct", ")"), ("punct", "{"),
    ]


def test_function_call_is_a_function_not_a_keyword():
    tokens = kinds('var_dump("5" === 5);')
    assert tokens[0] == ("function", "var_dump")
    assert ("operator", "===") in tokens
    assert ("string", '"5"') in tokens


def test_identifier_without_parenthesis_is_plain():
    assert kinds("foo") == [("plain", "foo")]


def test_constants_look_like_keywords():
    assert kinds("true") == [("keyword", "true")]


def test_single_quoted_string_with_escaped_quote():
    assert kinds(r"echo 'l\'age';") == [("keyword", "echo"), ("string", r"'l\'age'"), ("punct", ";")]


def test_accented_string():
    assert ("string", '"Âge invalide"') in kinds('echo "Âge invalide";')


def test_comment_runs_to_the_end_of_the_line():
    assert kinds("$a = 1; // met 1 dans $a") == [
        ("variable", "$a"), ("operator", "="), ("number", "1"), ("punct", ";"),
        ("comment", "// met 1 dans $a"),
    ]


def test_unterminated_string_does_not_crash():
    assert kinds('echo "abc')[-1] == ("string", '"abc')


@pytest.mark.parametrize(
    "line",
    ["<?php", "", "    echo \"Tu es majeur\";", "} else {", "var_dump(18 >= 18);", "$a == $b && $c != 3", "é à ü ✓"],
)
def test_tokens_always_rebuild_the_line(line):
    assert "".join(text for _, text in highlight_php(line)) == line

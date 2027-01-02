"""Tiny PHP syntax highlighter: splits one line of code into (kind, text) tokens.

Kinds: tag, comment, string, variable, number, keyword, function, operator, punct, plain.
Each line is highlighted on its own (no multi-line strings or comments).
"""
from __future__ import annotations

import re

KEYWORDS = frozenset("""
echo print if else elseif endif while for foreach as do switch case default break continue return
function fn class new extends implements interface trait public private protected static final abstract
const use namespace require require_once include include_once try catch finally throw match
and or xor not true false null
""".split())

_TOKEN = re.compile(
    r"""
    (?P<tag><\?php|<\?=|\?>)
  | (?P<comment>//[^\n]*|\#[^\n]*)
  | (?P<string>"(?:[^"\\]|\\.)*"?|'(?:[^'\\]|\\.)*'?)
  | (?P<variable>\$[A-Za-z_]\w*)
  | (?P<number>\d+(?:\.\d+)?)
  | (?P<word>[A-Za-z_]\w*)
  | (?P<operator><=>|===|!==|==|!=|<>|>=|<=|&&|\|\||=>|->|\+\+|--|[-+*/%<>=!.?:&|])
  | (?P<punct>[(){}\[\];,]+)
  | (?P<other>\s+|.)
    """,
    re.VERBOSE | re.DOTALL,
)


def highlight_php(line: str) -> list[tuple[str, str]]:
    tokens: list[tuple[str, str]] = []
    for match in _TOKEN.finditer(line):
        kind = match.lastgroup
        text = match.group()
        if kind == "word":
            if text.lower() in KEYWORDS:
                kind = "keyword"
            elif line[match.end():].lstrip().startswith("("):
                kind = "function"
            else:
                kind = "plain"
        elif kind == "other":
            kind = "plain"
        tokens.append((kind, text))
    return tokens

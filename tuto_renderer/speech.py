"""How a narration line is spoken: file names, symbols and programming keywords.

The voice generator speaks one language per run, so a line is cut into segments: French for the
sentence, English for the keywords (if, else, true...). Pure code.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

ENGLISH_KEYWORDS = ("elseif", "else", "if", "true", "false", "echo", "var_dump", "bool", "return", "function")
SPOKEN_KEYWORD = {"elseif": "else if", "var_dump": "var dump"}

# longest first: "===" before "==" before "="
SYMBOLS = (
    ("!==", "point d'exclamation double égal"), ("===", "triple égal"), ("!=", "point d'exclamation égal"), ("==", "double égal"),
    (">=", "supérieur ou égal"), ("<=", "inférieur ou égal"), ("&&", "et"), ("||", "ou"),
    ("=", "égal"), (">", "supérieur à"), ("<", "inférieur à"), ("$", "dollar "),
)
_SYMBOL = re.compile("|".join(re.escape(symbol) for symbol, _ in SYMBOLS))
_FILE = re.compile(r"\b([A-Za-z0-9_-]+)\.(php|txt|json|html|js|css|md)\b")
_KEYWORD = re.compile(r"(?<![\w$])(" + "|".join(ENGLISH_KEYWORDS) + r")(?![\w])")
_QUOTED = re.compile(r'"([^"]*)"|«([^»]*)»')
_ENDS_A_SENTENCE = re.compile(r"[.!?…][\"»'”’)\]]*$")
_HAS_WORD = re.compile(r"\w")


@dataclass(frozen=True)
class Segment:
    lang: str
    text: str


def _code_span(span: str) -> str:
    return span.replace("(", " ").replace(")", " ")


def _symbols(text: str) -> str:
    spoken = dict(SYMBOLS)
    return _SYMBOL.sub(lambda match: f" {spoken[match.group(0)]} " if match.group(0) != "$" else " dollar ", text)


def speak(line: str) -> list[Segment]:
    text = _FILE.sub(lambda m: f"{m.group(1)} point {m.group(2).upper()}", line.strip())
    text = _QUOTED.sub(lambda m: " " + _code_span(m.group(1) if m.group(1) is not None else m.group(2)) + " ", text)
    text = _symbols(text)
    text = re.sub(r"dollar\s+", "dollar ", text)

    pieces: list[tuple[str, str]] = []
    position = 0
    for match in _KEYWORD.finditer(text):
        pieces.append(("fr", text[position:match.start()]))
        pieces.append(("en", SPOKEN_KEYWORD.get(match.group(1), match.group(1))))
        position = match.end()
    pieces.append(("fr", text[position:]))

    segments: list[list[str]] = []
    for lang, piece in pieces:
        piece = re.sub(r"\s+([.,;])", r"\1", re.sub(r"\s+", " ", piece)).strip(" ,")
        if lang == "fr" and not _HAS_WORD.search(piece):
            continue  # only spaces or punctuation between two keywords
        if segments and segments[-1][0] == lang:
            segments[-1][1] += " " + piece
        else:
            segments.append([lang, piece])
    if not segments:
        return []
    last = segments[-1]
    if not _ENDS_A_SENTENCE.search(last[1]):
        last[1] += "," if line.rstrip().endswith(",") else "."  # a comma: the voice goes on, the pause is ours
    return [Segment(lang, value) for lang, value in segments]

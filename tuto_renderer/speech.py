"""How a narration line is spoken: file names, symbols and programming keywords.

The voice generator speaks one language per run, so a line is cut into segments: the language of the
sentence, and English for the keywords (if, else, true...). An English sentence needs no cut for them. In a
translation, {fr:...} marks a French quote, said by the French voice. Code symbols are
spelled out in French and in English; in the other languages, write them in words. Pure code.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

ENGLISH_KEYWORDS = ("elseif", "else", "if", "true", "false", "echo", "var_dump", "bool", "return", "function",
                    "foreach", "for", "while", "array", "count")
SPOKEN_KEYWORD = {"elseif": "else if", "var_dump": "var dump"}

# longest first: "===" before "==" before "="
SYMBOLS = (
    ("!==", "point d'exclamation double égal"), ("===", "triple égal"), ("!=", "point d'exclamation égal"), ("==", "double égal"),
    (">=", "supérieur ou égal"), ("<=", "inférieur ou égal"), ("&&", "et"), ("||", "ou"),
    ("=", "égal"), (">", "supérieur à"), ("<", "inférieur à"), ("$", "dollar "),
)
ENGLISH_SYMBOLS = {
    "!==": "exclamation mark double equals", "===": "triple equals", "!=": "exclamation mark equals",
    "==": "double equals", ">=": "greater than or equal to", "<=": "less than or equal to", "&&": "and",
    "||": "or", "=": "equals", ">": "greater than", "<": "less than", "$": "dollar ",
}
SPOKEN_SYMBOLS = {"fr": dict(SYMBOLS), "en": ENGLISH_SYMBOLS}
FILE_DOT = {"fr": "point", "en": "dot"}
_SYMBOL = re.compile("|".join(re.escape(symbol) for symbol, _ in SYMBOLS))
_FILE = re.compile(r"\b([A-Za-z0-9_-]+)\.(php|txt|json|html|js|css|md)\b")
_KEYWORD = re.compile(r"(?<![\w$])(" + "|".join(ENGLISH_KEYWORDS) + r")(?![\w])")
_QUOTED = re.compile(r'"([^"]*)"|«([^»]*)»')
_ENDS_A_SENTENCE = re.compile(r"[.!?…][\"»'”’)\]]*$")
_HAS_WORD = re.compile(r"\w")
_FRENCH = re.compile(r"\{fr:([^{}]*)\}")


# what the French voice reads wrongly: "m" alone as "monsieur" (also inside HTML), "15h30" as "15 et 30"
_HOUR = re.compile(r"(?<!\w)(\d{1,2})h(\d{2})?(?!\w)")
_HEADING = re.compile(r"(?<!\w)h([1-6])(?!\w)")  # the HTML titles h1 to h6: "h1" sounded like "a1"
_HEADING_NUMBERS = ("un", "deux", "trois", "quatre", "cinq", "six")
FRENCH_SPELLINGS = (
    (re.compile(r"\bHTML\b"), "ache té emme elle"),
    (re.compile(r"(?<![\w$.-])ul(?![\w])"), "u elle"),  # the HTML list tags
    (re.compile(r"(?<![\w$.-])li(?![\w])"), "elle i"),
    (re.compile(r"(?<![\w$'’.-])m(?![\w'’])"), "emme"),
)


def _for_the_french_voice(text: str) -> str:
    def hour(match: re.Match) -> str:
        unit = "heure" if int(match.group(1)) < 2 else "heures"
        return " ".join(part for part in (match.group(1), unit, match.group(2)) if part)

    text = _HOUR.sub(hour, text)
    text = _HEADING.sub(lambda match: f"hache {_HEADING_NUMBERS[int(match.group(1)) - 1]}", text)
    for pattern, said in FRENCH_SPELLINGS:
        text = pattern.sub(said, text)
    return text


@dataclass(frozen=True)
class Segment:
    lang: str
    text: str


def _code_span(span: str) -> str:
    return span.replace("(", " ").replace(")", " ")


def _symbols(text: str, language: str) -> str:
    spoken = SPOKEN_SYMBOLS.get(language, {"$": "dollar "})

    def say(match: re.Match) -> str:
        symbol = match.group(0)
        if symbol == "$":
            return " dollar "
        return f" {spoken[symbol]} " if symbol in spoken else symbol

    return _SYMBOL.sub(say, text)


def _pieces(text: str, language: str) -> list[tuple[str, str]]:
    text = re.sub(r"dollar\s+", "dollar ", _symbols(text, language))
    if language == "en":  # the keywords are said by the same voice: only their spelling changes
        return [(language, _KEYWORD.sub(lambda m: SPOKEN_KEYWORD.get(m.group(1), m.group(1)), text))]
    pieces = []
    position = 0
    for match in _KEYWORD.finditer(text):
        pieces.append((language, text[position:match.start()]))
        pieces.append(("en", SPOKEN_KEYWORD.get(match.group(1), match.group(1))))
        position = match.end()
    pieces.append((language, text[position:]))
    return pieces


def shown(line: str) -> str:
    """The line as it is written (subtitles, review page): without the voice markers."""
    return _FRENCH.sub(r"\1", line)


def speak(line: str, language: str = "fr") -> list[Segment]:
    text = line.strip()
    if language in FILE_DOT:
        text = _FILE.sub(lambda m: f"{m.group(1)} {FILE_DOT[language]} {m.group(2).upper()}", text)
    text = _QUOTED.sub(lambda m: " " + _code_span(m.group(1) if m.group(1) is not None else m.group(2)) + " ", text)
    pieces: list[tuple[str, str]] = []
    # the split has a capture group: the odd chunks are the French quotes
    for number, chunk in enumerate(_FRENCH.split(text)):
        pieces += [("fr", _symbols(chunk, "fr"))] if number % 2 else _pieces(chunk, language)

    segments: list[list[str]] = []
    for lang, piece in pieces:
        piece = re.sub(r"\s+([.,;])", r"\1", re.sub(r"\s+", " ", piece)).strip(" ,")
        mark = re.match(r"[.!?…]+\s*", piece)
        if mark and segments:  # the end of the sentence before the cut: it stays with it
            segments[-1][1] += mark.group(0).strip()
            piece = piece[mark.end():]
        if not _HAS_WORD.search(piece):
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
    return [Segment(lang, _for_the_french_voice(value) if lang == "fr" else value) for lang, value in segments]

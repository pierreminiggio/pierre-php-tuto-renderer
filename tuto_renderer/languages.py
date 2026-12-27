"""The languages of a video: French, the language of the video, plus the extra audio tracks picked for a run."""
from __future__ import annotations

import re

BASE_LANGUAGE = "fr"
# what the voice model can speak, French apart
EXTRA_LANGUAGES = ("ar", "da", "de", "el", "en", "es", "fi", "he", "hi", "it", "ja", "ko", "ms", "nl", "no", "pl",
                   "pt", "ru", "sv", "sw", "tr", "zh")


def split_languages(text: str) -> tuple[str, ...]:
    """The extra languages picked ("en, de"), in order, without French nor duplicates. Not validated."""
    picked = [code for code in re.split(r"[\s,]+", text.lower()) if code and code != BASE_LANGUAGE]
    return tuple(dict.fromkeys(picked))

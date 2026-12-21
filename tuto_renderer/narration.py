"""What is said in a step, as the text sent to the voice generator."""
from __future__ import annotations

import re

from .episode import Episode

_ENDS_A_SENTENCE = re.compile(r"[.!?…][\"»'”’)\]]*$")


def spoken_text(lines: list[str]) -> str:
    """One text for a step: every line becomes a sentence, so the voice pauses between them."""
    sentences = []
    for line in lines:
        text = line.strip()
        if not _ENDS_A_SENTENCE.search(text):
            text += "."
        sentences.append(text)
    return " ".join(sentences)


def audio_stem(episode: Episode, step_index: int, step_id: str) -> str:
    """Unique output name of the audio of a step (letters, digits and - only)."""
    return f"{episode.number}-{step_index:02d}-{step_id}"

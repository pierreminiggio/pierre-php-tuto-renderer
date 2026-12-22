"""Names of the audio files of an episode: one per segment of a narration line."""
from __future__ import annotations

from .episode import Episode


def segment_stem(episode: Episode, step_index: int, step_id: str, line: int, part: int) -> str:
    """Unique output name of one spoken segment (letters, digits and - only)."""
    return f"{episode.number}-{step_index:02d}-{step_id}-l{line}s{part}"

"""Names of the audio files of an episode: one per segment of a narration line."""
from __future__ import annotations

from .episode import Episode
from .languages import BASE_LANGUAGE


def segment_stem(episode: Episode, step_index: int, step_id: str, line: int, part: int,
                 track: str = BASE_LANGUAGE) -> str:
    """Unique output name of one spoken segment (letters, digits and - only)."""
    suffix = "" if track == BASE_LANGUAGE else f"-{track}"
    return f"{episode.number}-{step_index:02d}-{step_id}-l{line}s{part}{suffix}"

"""What happens on the middle band while a step is typed: a list of beats (a screen and a sound).

The first beat is the screen before the typing, the last one is exactly the state written in the
episode. Delays are deterministic (no randomness at run time), so a render can be repeated.
Pure code: no disk, no browser.
"""
from __future__ import annotations

import copy
import difflib
import zlib
from dataclasses import dataclass

KEY_DELAY = 0.085  # seconds between two keys
BACKSPACE_DELAY = 0.055
ENTER_PAUSE = 0.32  # before the Enter key of a line
OUTPUT_DELAY = 0.45  # between Enter and the output of a command
COMMAND_PAUSE = 0.5  # before the Enter key of a command
THINK_PAUSE = 0.18  # after an opening bracket


@dataclass(frozen=True)
class Beat:
    delay: float  # seconds since the previous beat (0 for the first one)
    middle: dict  # the whole state of the middle band from this beat on
    sound: str | None  # key, space, enter, back or None


def _jitter(seed: str) -> float:
    """Between 0.6 and 1.5, always the same for the same seed."""
    return 0.6 + (zlib.crc32(seed.encode("utf-8")) % 1000) / 1000 * 0.9


def _key_delay(text: str, position: int) -> float:
    delay = KEY_DELAY * _jitter(f"{text}:{position}")
    if position and text[position - 1] in "{(":
        delay += THINK_PAUSE
    return delay


def _key_sound(char: str) -> str:
    return "space" if char == " " else "key"


def plan_beats(previous: dict | None, target: dict) -> list[Beat]:
    """Beats that bring the middle band from the previous state of the same kind to the target."""
    if target.get("typed") is False:  # "typed": false in the episode: this screen simply appears
        return [Beat(0.0, target, None)]
    if target["type"] == "terminal":
        return _terminal_beats(previous, target)
    if previous is None or previous.get("lines") == target.get("lines"):
        return [Beat(0.0, target, None)]
    return _code_beats(previous, target)


def _code_beats(previous: dict, target: dict) -> list[Beat]:
    current = list(previous.get("lines") or [])
    goal = list(target.get("lines") or [])
    first = {**target, "lines": list(current), "active_line": previous.get("active_line"), "highlight": None}
    beats = [Beat(0.0, first, None)]

    def show(line: int | None, delay: float, sound: str | None) -> None:
        state = {**target, "lines": list(current), "active_line": line, "cursor": True, "highlight": None}
        beats.append(Beat(round(delay, 4), state, sound))

    def edit(index: int, new: str) -> None:
        old = current[index]
        prefix = 0
        while prefix < min(len(old), len(new)) and old[prefix] == new[prefix]:
            prefix += 1
        suffix = 0
        while (suffix < min(len(old), len(new)) - prefix and old[len(old) - 1 - suffix] == new[len(new) - 1 - suffix]):
            suffix += 1
        tail = old[len(old) - suffix:] if suffix else ""
        for erased in range(len(old) - suffix - prefix):
            current[index] = old[:len(old) - suffix - erased - 1] + tail
            show(index + 1, BACKSPACE_DELAY, "back")
        middle = new[prefix:len(new) - suffix] if suffix else new[prefix:]
        for position, char in enumerate(middle):
            current[index] = new[:prefix] + middle[:position + 1] + tail
            show(index + 1, _key_delay(new, prefix + position), _key_sound(char))

    def insert(index: int, new: str) -> None:
        indent = new[:len(new) - len(new.lstrip(" "))]
        current.insert(index, indent)
        show(index + 1, ENTER_PAUSE, "enter")
        edit(index, new)

    def delete(index: int) -> None:
        del current[index]
        show(min(index + 1, len(current)) or None, ENTER_PAUSE, "back")

    matcher = difflib.SequenceMatcher(None, previous.get("lines") or [], goal, autojunk=False)
    shift = 0
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        position = i1 + shift
        old_count, new_count = i2 - i1, j2 - j1
        for offset in range(max(old_count, new_count)):
            if offset < old_count and offset < new_count:
                edit(position + offset, goal[j1 + offset])
            elif offset >= old_count:
                insert(position + offset, goal[j1 + offset])
        for _ in range(old_count - new_count if old_count > new_count else 0):
            delete(position + new_count)
        shift += new_count - old_count

    if len(beats) == 1:
        return [Beat(0.0, target, None)]
    beats[-1] = Beat(beats[-1].delay, target, beats[-1].sound)  # the screen of the episode, exactly
    return beats


def _terminal_beats(previous: dict | None, target: dict) -> list[Beat]:
    old = list(previous.get("entries") or []) if previous else []
    new = list(target.get("entries") or [])
    if new[:len(old)] != old:
        old = []  # the console was cleared: everything is typed again
    if len(new) <= len(old):
        return [Beat(0.0, target, None)]

    def state(entries: list, typing: str | None) -> dict:
        shown = {**copy.deepcopy(target), "entries": copy.deepcopy(entries)}
        if typing is not None:
            shown["typing"] = typing
        else:
            shown.pop("typing", None)
        return shown

    beats = [Beat(0.0, state(old, ""), None)]
    entries = list(old)
    for entry in new[len(old):]:
        command = entry.get("command") or ""
        for position, char in enumerate(command):
            beats.append(Beat(round(_key_delay(command, position), 4), state(entries, command[:position + 1]),
                              _key_sound(char)))
        entries = entries + [{**entry, "output": []}]
        beats.append(Beat(COMMAND_PAUSE, state(entries, None), "enter"))
        if entry.get("output"):
            entries = entries[:-1] + [copy.deepcopy(entry)]
            beats.append(Beat(OUTPUT_DELAY, state(entries, None), None))
    beats[-1] = Beat(beats[-1].delay, target, beats[-1].sound)
    return beats

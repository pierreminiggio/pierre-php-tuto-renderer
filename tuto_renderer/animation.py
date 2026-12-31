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
UNTITLED = "untitled file"  # the tab of a file that is not saved yet
DIALOG_DELAY = 0.2  # before the "save as" popup
CLICK_PAUSE = 0.9  # between the last key of the file name and the click: the pointer goes to the button
CLOSE_DELAY = 0.25  # the popup stays pressed
ALT_DELAY = 0.25  # before the Alt key
TAB_DELAY = 0.18  # between Alt and Tab
SWITCH_PAUSE = 0.6  # the popup stays between two keys
LOOK_PAUSE = 0.45  # after the switch, before typing


@dataclass(frozen=True)
class Beat:
    delay: float  # seconds since the previous beat (0 for the first one)
    middle: dict  # the whole state of the middle band from this beat on
    sound: str | None  # key, space, enter, back or None
    unsaved: bool = False  # the file of the editor does not exist yet: the explorer does not show it
    click: str | None = None  # the part of the screen the mouse clicks on at this beat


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


def plan_beats(previous: dict | None, target: dict, outgoing: dict | None = None) -> list[Beat]:
    """Beats that bring the middle band from the previous state of the same kind to the target.

    outgoing is the screen shown just before: if it is another window, Alt+Tab comes first.
    """
    if outgoing and outgoing["type"] != target["type"]:
        return _switch_beats(outgoing, target, plan_beats(previous, target))
    if target.get("typed") is False:  # "typed": false in the episode: this screen simply appears
        return [Beat(0.0, target, None)]
    if target.get("save_as"):
        return _new_file_beats(target)
    if target["type"] == "terminal":
        return _terminal_beats(previous, target)
    if previous is None or previous.get("lines") == target.get("lines"):
        return [Beat(0.0, target, None)]
    return _code_beats(previous, target)


def _switch_beats(outgoing: dict, target: dict, beats: list[Beat]) -> list[Beat]:
    """Alt, Tab (the popup opens on the current window), Tab (the other one), then the keys are released."""
    def popup(kind: str) -> dict:
        return {**outgoing, "switcher": {"selected": kind, "windows": [outgoing["type"], target["type"]]}}

    switch = [Beat(0.0, outgoing, None), Beat(ALT_DELAY, outgoing, "key"),
              Beat(TAB_DELAY, popup(outgoing["type"]), "key"), Beat(SWITCH_PAUSE, popup(target["type"]), "key"),
              Beat(SWITCH_PAUSE, beats[0].middle, "back")]
    typing = beats[1:]
    if typing:
        typing = [Beat(round(typing[0].delay + LOOK_PAUSE, 4), typing[0].middle, typing[0].sound), *typing[1:]]
    return switch + typing


def _new_file_beats(target: dict) -> list[Beat]:
    """An untitled editor, the "save as" popup where the name is typed, the click on Save, then the code is typed."""
    name = target["save_as"]
    empty = {**target, "lines": [""], "active_line": 1, "highlight": None, "cursor": True}
    untitled = {**empty, "tabs": [UNTITLED], "active_tab": UNTITLED}

    def popup(typed: str, pressed: bool = False) -> dict:
        return {**untitled, "cursor": False, "dialog": {"name": typed, "pressed": pressed}}

    beats = [Beat(0.0, untitled, None, unsaved=True), Beat(DIALOG_DELAY, popup(""), None, unsaved=True)]
    for position, char in enumerate(name):
        beats.append(Beat(round(_key_delay(name, position), 4), popup(name[:position + 1]), _key_sound(char),
                          unsaved=True))
    beats.append(Beat(CLICK_PAUSE, popup(name, True), None, unsaved=True, click="save-button"))
    beats.append(Beat(CLOSE_DELAY, empty, None))

    lines: list[str] = []
    for index, line in enumerate(target.get("lines") or []):
        lines.append("")
        state = {**empty, "lines": list(lines), "active_line": index + 1}
        if index:
            beats.append(Beat(ENTER_PAUSE, state, "enter"))
        for position, char in enumerate(line):
            lines[index] = line[:position + 1]
            beats.append(Beat(round(_key_delay(line, position), 4), {**state, "lines": list(lines)}, _key_sound(char)))
    beats[-1] = Beat(beats[-1].delay, target, beats[-1].sound)
    return beats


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


def _only_more_output(old: list, new: list) -> bool:
    """The last command printed more, everything before it is the same."""
    if not old or len(old) != len(new) or old[:-1] != new[:-1] or old[-1].get("command") != new[-1].get("command"):
        return False
    before, after = old[-1].get("output") or [], new[-1].get("output") or []
    return len(after) > len(before) and after[:len(before)] == before


def _terminal_beats(previous: dict | None, target: dict) -> list[Beat]:
    old = list(previous.get("entries") or []) if previous else []
    new = list(target.get("entries") or [])
    if new[:len(old)] != old:
        if _only_more_output(old, new):  # e.g. ^C on a running server: it appears, nothing is typed again
            return [Beat(0.0, previous, None), Beat(COMMAND_PAUSE, target, "key")]
        old = []  # the console was cleared: everything is typed again
    if len(new) <= len(old):
        return [Beat(0.0, target, None)]

    def state(entries: list, typing: str | None) -> dict:
        shown = {**copy.deepcopy(target), "entries": copy.deepcopy(entries)}
        if typing is not None:
            shown["typing"] = typing
            shown.pop("prompt_active", None)  # a command is typed at a prompt, even one that will keep running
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
        running = state(entries, None)
        if entry.get("output"):  # the command is still running: no new prompt before it has printed everything
            running["prompt_active"] = False
        beats.append(Beat(COMMAND_PAUSE, running, "enter"))
        if entry.get("output"):
            entries = entries[:-1] + [copy.deepcopy(entry)]
            beats.append(Beat(OUTPUT_DELAY, state(entries, None), None))
    beats[-1] = Beat(beats[-1].delay, target, beats[-1].sound)
    return beats

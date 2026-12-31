from tuto_renderer.animation import KEY_DELAY, Beat, plan_beats


def code(lines, active=None, **extra):
    return {"type": "code", "tabs": ["index.php"], "active_tab": "index.php", "lines": lines,
            "active_line": active, **extra}


def terminal(entries, **extra):
    return {"type": "terminal", "entries": entries, **extra}


def typed(beats):
    return [b.middle["lines"][b.middle["active_line"] - 1] for b in beats]


class TestCode:
    def test_the_last_beat_is_exactly_the_target_and_the_first_is_the_previous_text(self):
        previous = code(["<?php", ""], 2)
        target = code(["<?php", "", "$age = 20;"], 3, highlight=[3, 3])
        beats = plan_beats(previous, target)
        assert beats[0] == Beat(0.0, {**target, "lines": ["<?php", ""], "active_line": 2, "highlight": None}, None)
        assert beats[-1].middle == target

    def test_a_new_line_is_typed_character_by_character(self):
        beats = plan_beats(code(["<?php", ""], 2), code(["<?php", "", "$a = 1;"], 3))
        texts = [b.middle["lines"][-1] for b in beats[1:]]
        assert texts[0] == "" and texts[1] == "$"  # the Enter, then the first key
        assert texts[-1] == "$a = 1;"
        assert all(texts[i + 1].startswith(texts[i]) for i in range(len(texts) - 1))
        assert [b.sound for b in beats[1:]][0] == "enter"
        assert {b.sound for b in beats[2:]} <= {"key", "space"}

    def test_every_beat_shows_the_caret_on_the_line_being_typed(self):
        for beat in plan_beats(code(["<?php"], 1), code(["<?php", "echo 1;"], 2))[1:-1]:
            assert beat.middle["cursor"] is True and beat.middle["active_line"] == 2

    def test_a_line_that_grows_only_types_the_new_characters(self):
        beats = plan_beats(code(["if ($a)"], 1), code(["if ($a) {"], 1))
        assert typed(beats)[1:] == ["if ($a) ", "if ($a) {"]
        assert [b.sound for b in beats[1:]] == ["space", "key"]

    def test_a_changed_value_is_erased_then_typed(self):
        beats = plan_beats(code(["$age = 20;"], 1), code(["$age = 15;"], 1))
        sounds = [b.sound for b in beats[1:]]
        assert sounds[:2] == ["back", "back"]
        assert typed(beats)[-1] == "$age = 15;"
        assert "$age = ;" in typed(beats)

    def test_a_removed_line_disappears_with_one_beat(self):
        beats = plan_beats(code(["a", "b", "c"], 3), code(["a", "c"], 2))
        assert beats[-1].middle["lines"] == ["a", "c"]
        assert beats[1].sound == "back"

    def test_an_inserted_line_in_the_middle(self):
        beats = plan_beats(code(["{", "}"], 1), code(["{", "x;", "}"], 2))
        assert beats[-1].middle["lines"] == ["{", "x;", "}"]
        assert ["{", "", "}"] in [b.middle["lines"] for b in beats]

    def test_indentation_comes_with_the_enter_key(self):
        beats = plan_beats(code(["{"], 1), code(["{", "    echo 1;"], 2))
        assert beats[1].middle["lines"] == ["{", "    "] and beats[1].sound == "enter"

    def test_nothing_to_type_gives_a_single_beat(self):
        target = code(["a"], 1)
        assert plan_beats(code(["a"], 1), target) == [Beat(0.0, target, None)]

    def test_a_screen_marked_as_not_typed_appears_at_once(self):
        target = code(["x", "y", "z"], 3, typed=False)
        assert plan_beats(code(["a"], 1), target) == [Beat(0.0, target, None)]
        entry = {"command": "ls", "output": []}
        target = terminal([entry], typed=False)
        assert plan_beats(terminal([]), target) == [Beat(0.0, target, None)]

    def test_no_previous_state_gives_a_single_beat(self):
        target = code(["a"], 1)
        assert plan_beats(None, target) == [Beat(0.0, target, None)]

    def test_delays_are_deterministic_positive_and_around_the_key_delay(self):
        first = plan_beats(code(["a"], 1), code(["a", "echo 1;"], 2))
        assert first == plan_beats(code(["a"], 1), code(["a", "echo 1;"], 2))
        keys = [b.delay for b in first if b.sound == "key"]
        assert keys and all(KEY_DELAY * 0.5 <= d <= KEY_DELAY * 1.6 for d in keys)
        assert len({round(d, 4) for d in keys}) > 1


class TestTerminal:
    def entry(self, command="php index.php", output=("Tu es majeur",)):
        return {"command": command, "output": list(output)}

    def test_a_new_command_is_typed_then_entered_then_its_output_appears(self):
        previous = terminal([])
        target = terminal([self.entry()])
        beats = plan_beats(previous, target)
        assert beats[0].middle["entries"] == [] and beats[0].middle["typing"] == ""
        typing = [b.middle.get("typing") for b in beats[1:] if b.sound in ("key", "space")]
        assert typing[0] == "p" and typing[-1] == "php index.php"
        enter = next(i for i, b in enumerate(beats) if b.sound == "enter")
        assert beats[enter].middle["entries"] == [{"command": "php index.php", "output": []}]
        assert beats[enter].delay > KEY_DELAY
        assert beats[enter + 1].middle["entries"] == [self.entry()] and beats[enter + 1].sound is None
        assert beats[-1].middle == target

    def test_only_the_new_commands_are_typed(self):
        previous = terminal([self.entry()])
        target = terminal([self.entry(), self.entry(output=())])
        beats = plan_beats(previous, target)
        assert beats[0].middle["entries"] == [self.entry()]
        assert beats[-1].middle == target
        assert len([b for b in beats if b.sound == "enter"]) == 1

    def test_a_command_without_output_ends_on_the_enter_key(self):
        beats = plan_beats(terminal([]), terminal([self.entry(output=())]))
        assert beats[-1].sound == "enter" and beats[-1].middle["entries"] == [self.entry(output=())]

    def test_a_terminal_that_is_not_an_append_is_cleared_then_typed(self):
        target = terminal([self.entry("ls")])
        beats = plan_beats(terminal([self.entry("php a.php")]), target)
        assert beats[0].middle["entries"] == [] and beats[-1].middle == target

    def test_an_unchanged_terminal_is_one_beat(self):
        target = terminal([self.entry()])
        assert plan_beats(terminal([self.entry()]), target) == [Beat(0.0, target, None)]

    def test_a_terminal_with_no_previous_terminal_starts_empty(self):
        beats = plan_beats(None, terminal([self.entry()]))
        assert beats[0].middle["entries"] == [] and beats[-1].middle["entries"] == [self.entry()]


class TestPromptAfterTheOutput:
    """As in Git Bash: the next prompt comes once the command has printed everything."""

    def test_no_prompt_while_the_command_runs(self):
        entry = {"command": "php a.php", "output": ["one", "two"]}
        beats = plan_beats(terminal([]), terminal([entry, {"command": "ls", "output": ["a.php"]}]))
        running = [b for b in beats if b.sound == "enter"]
        assert [b.middle["prompt_active"] for b in running] == [False, False]
        printed = beats[beats.index(running[0]) + 1]
        assert printed.middle["entries"] == [entry] and printed.middle.get("prompt_active", True)

    def test_a_command_that_prints_nothing_gives_the_prompt_back_at_once(self):
        beats = plan_beats(terminal([]), terminal([{"command": "cd ..", "output": []}]))
        assert beats[-1].sound == "enter" and beats[-1].middle.get("prompt_active", True)


def test_more_output_from_the_last_command_does_not_retype_the_console():
    """A running server that is interrupted prints ^C: nothing is typed again."""
    running = {"type": "terminal", "prompt_active": False,
               "entries": [{"command": "php -S localhost:8083", "output": ["started"]}]}
    stopped = {"type": "terminal", "entries": [{"command": "php -S localhost:8083", "output": ["started", "^C"]}]}
    beats = plan_beats(running, stopped)
    assert [beat.sound for beat in beats] == [None, "key"]
    assert beats[0].middle == running and beats[-1].middle == stopped


def test_a_command_that_keeps_running_is_seen_being_typed():
    """php -S leaves no new prompt: the prompt must still be there while the command is typed."""
    target = {"type": "terminal", "prompt_active": False,
              "entries": [{"command": "php -S localhost:8083", "output": ["started"]}]}
    beats = plan_beats(None, target)
    typing = [beat.middle for beat in beats if beat.middle.get("typing") is not None]
    assert typing[-1]["typing"] == "php -S localhost:8083"
    assert all(state.get("prompt_active") is not False for state in typing)
    assert beats[-1].middle == target

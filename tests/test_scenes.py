import re

from tuto_renderer.episode import Episode, ResolvedStep, Step
from tuto_renderer.scenes import BAND_WIDTHS, GUTTER, VISIBLE_FOLDERS, render_scene

FONTS = "file:///fonts"


def episode(number: int = 8, title_file: str = "Les conditions.txt") -> Episode:
    step = Step("a", ["x"], None, None, None)
    return Episode(number=number, slug="conditions", title="Les conditions", title_file=title_file, steps=(step,))


def scene(left=None, middle=None, right=None, ep: Episode | None = None) -> str:
    step = ResolvedStep(
        index=1, id="a", narration=["x"],
        left=left or {"type": "tutorials"},
        middle=middle or {"type": "code", "tabs": ["index.php"], "active_tab": "index.php", "lines": ["<?php"]},
        right=right or {"type": "doc", "heading": "if"},
    )
    return render_scene(ep or episode(), step, FONTS)


def test_three_bands_in_order_with_their_widths():
    html = scene()
    bands = re.findall(r'data-band="(\w+)"', html)
    assert bands == ["left", "middle", "right"]
    assert BAND_WIDTHS == {"left": 416, "middle": 880, "right": 560}
    assert sum(BAND_WIDTHS.values()) + 4 * GUTTER == 1920


def test_stage_is_full_hd():
    html = scene()
    assert "width:1920px" in html and "height:1080px" in html


def test_there_is_no_camera():
    html = scene().lower()
    assert "webcam" not in html and "<video" not in html and "camera" not in html


def test_fonts_come_from_the_given_url():
    html = scene()
    assert "url(file:///fonts/inter-latin-400-normal.woff2)" in html
    assert "url(file:///fonts/jetbrains-mono-latin-700-normal.woff2)" in html
    assert "fonts.googleapis.com" not in html


class TestTutorialsExplorer:
    def test_one_folder_per_episode_up_to_the_current_one(self):
        html = scene(ep=episode(number=8))
        assert re.findall(r'data-folder="(\d+)"', html) == [str(n) for n in range(1, 9)]

    def test_only_the_current_folder_is_highlighted(self):
        html = scene(ep=episode(number=8))
        assert html.count('data-current="true"') == 1
        assert re.search(r'data-folder="8" data-current="true"', html)

    def test_only_the_last_folders_show_when_there_are_many(self):
        html = scene(ep=episode(number=30))
        folders = re.findall(r'data-folder="(\d+)"', html)
        assert len(folders) == VISIBLE_FOLDERS
        assert folders[-1] == "30"
        assert folders[0] == str(30 - VISIBLE_FOLDERS + 1)

    def test_title_file_and_status(self):
        html = scene(ep=episode(number=8, title_file="Les conditions.txt"))
        assert 'data-title-file="true"' in html and "Les conditions.txt" in html
        assert "9 éléments · 1 sélectionné" in html

    def test_breadcrumb(self):
        assert "dev" in scene() and "php" in scene()
        html = scene(left={"type": "tutorials", "path": ["dev", "cours"]})
        assert "cours" in html


class TestFilesExplorer:
    LEFT = {
        "type": "files",
        "path": ["php", "8"],
        "entries": [
            {"name": "includes", "kind": "folder"},
            {"name": "index.php", "kind": "file"},
            {"name": "strings.php", "kind": "file", "badge": "Nouveau", "selected": True},
        ],
    }

    def test_lists_entries_in_order(self):
        html = scene(left=self.LEFT)
        assert re.findall(r'data-entry="([^"]+)"', html) == ["includes", "index.php", "strings.php"]

    def test_selected_entry_and_badge(self):
        html = scene(left=self.LEFT)
        assert html.count('data-selected="true"') == 1
        assert "Nouveau" in html
        assert "3 éléments · 1 sélectionné" in html

    def test_status_without_selection(self):
        left = {**self.LEFT, "entries": [{"name": "a.php", "kind": "file"}]}
        assert "1 élément" in scene(left=left)
        assert "sélectionné" not in scene(left=left)


class TestCode:
    def test_php_tag_is_escaped(self):
        html = scene()
        assert "&lt;?php" in html
        assert "<?php" not in html

    def test_lines_are_numbered(self):
        html = scene(middle={"type": "code", "tabs": ["index.php"], "active_tab": "index.php",
                             "lines": ["<?php", "", "$age = 20;"]})
        assert re.findall(r'data-line="(\d+)"', html) == ["1", "2", "3"]

    def test_tokens_are_colored(self):
        html = scene(middle={"type": "code", "tabs": ["index.php"], "active_tab": "index.php",
                             "lines": ["$age = 20;"]})
        assert '<span class="tok-variable">$age</span>' in html
        assert '<span class="tok-number">20</span>' in html

    def test_active_line_caret_and_position(self):
        html = scene(middle={"type": "code", "tabs": ["index.php"], "active_tab": "index.php",
                             "lines": ["<?php", "", "$age = 20;"], "active_line": 3})
        assert re.search(r'data-line="3" data-active="true"', html)
        assert html.count('data-active="true"') == 1
        assert 'class="caret"' in html
        assert "Ln 3, Col 11" in html

    def test_no_active_line_no_caret(self):
        html = scene()
        assert 'class="caret"' not in html and 'data-active="true"' not in html

    def test_cursor_can_be_hidden(self):
        html = scene(middle={"type": "code", "tabs": ["index.php"], "active_tab": "index.php",
                             "lines": ["$a = 1;"], "active_line": 1, "cursor": False})
        assert 'class="caret"' not in html

    def test_highlighted_range(self):
        html = scene(middle={"type": "code", "tabs": ["index.php"], "active_tab": "index.php",
                             "lines": ["a", "b", "c", "d"], "highlight": [2, 3]})
        assert re.findall(r'data-line="(\d+)"(?: data-active="true")? data-highlight="true"', html) == ["2", "3"]

    def test_tabs_and_breadcrumb(self):
        html = scene(middle={"type": "code", "tabs": ["index.php", "strings.php"], "active_tab": "strings.php",
                             "lines": ["<?php"]})
        assert re.findall(r'data-tab="([^"]+)"', html) == ["index.php", "strings.php"]
        assert re.search(r'data-tab="strings.php" data-tab-active="true"', html)
        assert "8" in html and "strings.php" in html


class TestTerminal:
    MIDDLE = {
        "type": "terminal",
        "entries": [
            {"command": "php index.php", "output": ["Tu es majeur"]},
            {"command": "php index.php", "output": []},
        ],
    }

    def test_prompt_commands_and_outputs(self):
        html = scene(middle=self.MIDDLE)
        assert html.count("pierre@PC") == 3  # two commands + the active prompt
        assert html.count("php index.php") == 2
        assert "Tu es majeur" in html
        assert "~/dev/php/8" in html

    def test_active_prompt_has_a_caret(self):
        assert 'class="caret block"' in scene(middle=self.MIDDLE)

    def test_prompt_can_be_inactive(self):
        html = scene(middle={**self.MIDDLE, "prompt_active": False})
        assert html.count("pierre@PC") == 2
        assert 'class="caret block"' not in html

    def test_title_and_branch(self):
        html = scene(middle={**self.MIDDLE, "branch": "main"})
        assert "Git Bash" in html and "(main)" in html

    def test_output_is_escaped(self):
        html = scene(middle={"type": "terminal", "entries": [{"command": "echo '<b>'", "output": ["<b>"]}]})
        assert "<b>" not in html and "&lt;b&gt;" in html


class TestRightBand:
    DOC = {
        "type": "doc",
        "url": "php.net/manual/fr/control-structures.if.php",
        "kicker": "Documentation PHP · Structures de contrôle",
        "heading": "if",
        "description": "Exécute un bloc de code si la condition est vraie.",
        "code": "if (condition) {\n    // ...\n}",
        "table": {"label": "Opérateurs", "rows": [["$a >= $b", "plus grand ou égal"], ["$a === $b", "identique"]]},
        "sections": [{"label": "Valeur de retour", "text": "Aucune."}],
        "example": {"label": "Exemple", "code": "18 >= 18", "result": "true"},
    }

    def test_doc_blocks(self):
        html = scene(right=self.DOC)
        for text in ("php.net/manual/fr/control-structures.if.php", "Documentation PHP · Structures de contrôle",
                     "Exécute un bloc de code", "Valeur de retour", "Aucune.", "Exemple", "plus grand ou égal"):
            assert text in html
        assert 'data-heading="if"' in html

    def test_doc_minimum(self):
        html = scene(right={"type": "doc", "heading": "if"})
        assert 'data-heading="if"' in html

    def test_web_page(self):
        html = scene(right={"type": "web", "url": "localhost:8000", "heading": "Bonjour Jean Pierre",
                            "text": "Page générée par index.php.", "field_label": "Prénom",
                            "field_value": "jean pierre", "button": "Envoyer"})
        for text in ("localhost:8000", "Bonjour Jean Pierre", "Page générée par index.php.", "Prénom",
                     "jean pierre", "Envoyer"):
            assert text in html


def test_texts_from_the_data_are_escaped():
    html = scene(right={"type": "doc", "heading": "<script>alert(1)</script>"},
                 left={"type": "tutorials"}, ep=episode(title_file="a<b>.txt"))
    assert "<script>alert" not in html
    assert "&lt;script&gt;" in html
    assert "a<b>.txt" not in html


def test_code_ligatures_are_disabled():
    """>= == != must be drawn as typed, never as the single glyphs of the font."""
    html = scene()
    assert "font-variant-ligatures:none" in html
    assert 'font-feature-settings:"liga" 0,"calt" 0' in html


def test_explorer_names_do_not_use_the_doc_label_style():
    html = scene(ep=episode(number=8))
    assert re.search(r'data-folder="8" data-current="true" data-target="folder-current"><svg.*?</svg><span class="name">8</span>', html)
    assert 'data-title-file="true" data-target="title-file"><svg' in html and '<span class="name">Les conditions.txt</span>' in html


class TestTypingAndTargets:
    def test_a_terminal_shows_the_command_being_typed_after_the_prompt(self):
        html = scene(middle={"type": "terminal", "entries": [], "typing": "php i"})
        assert "php i" in html and html.count('class="caret block"') == 1
        assert html.index("php i") < html.index('class="caret block"')

    def test_no_typing_key_keeps_the_empty_prompt(self):
        html = scene(middle={"type": "terminal", "entries": []})
        assert html.count('class="caret block"') == 1

    def test_typed_text_is_escaped(self):
        html = scene(middle={"type": "terminal", "entries": [], "typing": "<b>"})
        assert "&lt;b&gt;" in html and "<b>" not in html

    def targets(self, html):
        return set(re.findall(r'data-target="([^"]+)"', html))

    def test_code_lines_are_targets(self):
        html = scene(middle={"type": "code", "tabs": ["a.php"], "lines": ["<?php", "", "echo 1;"]})
        assert {"code-1", "code-2", "code-3"} <= self.targets(html)

    def test_terminal_commands_and_outputs_are_targets(self):
        html = scene(middle={"type": "terminal", "entries": [
            {"command": "php a.php", "output": ["x", "y"]}, {"command": "php b.php", "output": []}]})
        assert {"command-1", "output-1", "command-2"} <= self.targets(html)
        assert "output-2" not in self.targets(html)

    def test_doc_parts_are_targets(self):
        html = scene(right={"type": "doc", "kicker": "k", "heading": "if", "description": "d", "code": "c",
                            "table": {"rows": [["a", "b"]]}, "sections": [{"label": "l", "text": "t"}],
                            "example": {"label": "e", "code": "c", "result": "r"}})
        assert {"kicker", "heading", "description", "code", "table", "section-1", "example"} <= self.targets(html)

    def test_web_parts_are_targets(self):
        html = scene(right={"type": "web", "heading": "h", "text": "t", "field_label": "f", "button": "b"})
        assert {"heading", "text", "field", "button"} <= self.targets(html)

    def test_left_band_targets(self):
        html = scene()
        assert {"folder-current", "title-file"} <= self.targets(html)
        files = scene(left={"type": "files", "entries": [{"name": "a", "kind": "folder"}, {"name": "b.txt", "kind": "file"}]})
        assert {"entry-1", "entry-2"} <= self.targets(files)

    def test_the_page_reports_the_geometry_of_its_targets_in_the_dom(self):
        html = scene()
        assert "document.fonts.ready" in html and "tag.id='geometry'" in html and "data-target" in html


def test_each_row_of_a_table_is_a_pointer_target():
    from tuto_renderer.scenes import _right_doc
    html = _right_doc({"heading": "Opérateurs", "table": {"rows": [["$a > $b", "plus grand que"],
                                                             ["$a < $b", "plus petit que"]]}})
    assert '<tr data-target="row-1"><td>' in html and '<tr data-target="row-2"><td>' in html


def test_a_web_page_can_hold_several_paragraphs():
    from tuto_renderer.scenes import _right_web
    html = _right_web({"type": "web", "text": ["Nous sommes <le>", "Il est 15:30"]})
    assert '<p data-target="text">Nous sommes &lt;le&gt;</p><p data-target="text-2">Il est 15:30</p>' in html

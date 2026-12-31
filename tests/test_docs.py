from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GUIDE = ROOT / "docs" / "SCRIPT_STYLE.md"


def test_the_script_style_guide_exists_and_covers_the_whole_script():
    text = GUIDE.read_text(encoding="utf-8")
    for part in ("## Voice and register", "## Structure of an episode", "## Writing for the screen",
                 "## Writing for the voice", "## Standalone and links to other episodes", "## Checklist"):
        assert part in text, part


def test_the_guide_is_linked_from_the_readme_and_from_agents():
    for name in ("README.md", "AGENTS.md"):
        assert "docs/SCRIPT_STYLE.md" in (ROOT / name).read_text(encoding="utf-8"), name


def test_the_guide_keeps_the_lessons_of_episode_9():
    text = GUIDE.read_text(encoding="utf-8")
    assert "8083" in text and "tutoriel" in text


def test_the_audio_reuse_rule_is_written_down():
    guide = GUIDE.read_text(encoding="utf-8")
    assert "## Reusing audio" in guide and "python -m tuto_renderer reuse" in guide
    for name in ("AGENTS.md", "README.md"):
        assert "tuto_renderer reuse" in (ROOT / name).read_text(encoding="utf-8"), name


def test_the_documentation_links_rule_is_written_down():
    for name in (GUIDE, ROOT / "AGENTS.md", ROOT / "README.md"):
        assert "{docs}" in Path(name).read_text(encoding="utf-8"), name

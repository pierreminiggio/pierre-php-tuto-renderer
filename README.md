# pierre-php-tuto-renderer

Renders an episode of the "Apprendre PHP" tutorial series from data: the visuals (PNG frames) today, the cloned voice and the final video in the next increments.

```
episodes/<number>-<slug>/episode.json ──► scenes (HTML + CSS) ──► headless Chrome ──► out/frames/step-XX-<id>.png
```

## Running it

Actions → **Render episode** → Run workflow.

| Input | Meaning |
| --- | --- |
| `episode` | name of the episode, format `[number]-[slug]`, e.g. `8-conditions`. It must match the folder `episodes/<name>/` |

The workflow validates the name and the episode first (every problem is listed at once), renders one frame per step and uploads them as the artifact `frames-<episode>`.

The first episode created in this repository is number **8**: 7 episodes were published before.

## An episode

`episodes/<number>-<slug>/episode.json`:

```json
{
  "number": 8,
  "slug": "conditions",
  "title": "Les conditions en PHP (if, else, elseif)",
  "title_file": "Les conditions.txt",
  "steps": [
    {
      "id": "intro",
      "narration": ["J'ouvre un éditeur de code", "Et je crée un fichier index.php."],
      "left":   { "type": "tutorials" },
      "middle": { "type": "code", "tabs": ["index.php"], "active_tab": "index.php", "lines": ["<?php", ""], "active_line": 2 },
      "right":  { "type": "doc", "heading": "if" }
    }
  ]
}
```

A step is one screen plus what is said while it is shown. The first step defines the three bands; a band left out of a later step keeps its previous state. Step ids are unique (`a-z`, `0-9`, `-`, `_`).

## The screen

1920x1080, three bands, 16 px margin and gutter, **no webcam**.

| Band | Width | Variants |
| --- | --- | --- |
| `left` | 416 px | `tutorials`, `files` |
| `middle` | 880 px | `code`, `terminal` |
| `right` | 560 px | `doc`, `web` |

- `tutorials`: one folder per episode up to the current one (highlighted), then the file holding the title. Only the last 10 folders are shown. Optional: `path`.
- `files`: `path`, and `entries` (`name`, `kind` = `file` | `folder`, optional `badge`, optional `selected`).
- `code`: `tabs`, `active_tab`, `lines`, optional `active_line` (with a caret unless `cursor` is `false`), optional `highlight` (`[first, last]`). Lines of at most 40 characters.
- `terminal`: `entries` (`command`, `output`), optional `user`, `cwd`, `branch`, `title`, `prompt_active`.
- `doc`: `heading`, optional `url`, `kicker`, `description`, `code`, `table` (`label`, `rows`), `sections` (`label`, `text`), `example` (`label`, `code`, `result`).
- `web`: `url`, `heading`, `text`, `field_label`, `field_value`, `button`.

Fonts (Inter and JetBrains Mono, SIL Open Font License) are bundled in `assets/fonts/`.

## Development

```
pip install -r requirements-dev.txt
python -m pytest
EPISODE=8-conditions OUT_DIR=out python -m tuto_renderer frames
```

Frames need Chrome (`CHROME_BIN`, or `google-chrome`, `chromium` in the PATH); the tests that need it are skipped otherwise.

Rules for contributors and agents are in [AGENTS.md](AGENTS.md): TDD, and every increment delivered as a zip plus the list of `rm` commands.

## Next increments

1. Voice: call the `voice-generator` action through the GitHub API (repository secret `VOICE_GENERATOR_TOKEN`) with the narration of the episode.
2. Timing: frame durations from the audio, typing animation of the code.
3. Video assembly.

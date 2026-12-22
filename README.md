# pierre-php-tuto-renderer

Renders an episode of the "Apprendre PHP" tutorial series from data: the visuals (PNG frames) and the cloned voice today, the final video in the next increments.

```
episodes/<number>-<slug>/episode.json ─┬─► scenes (HTML + CSS) ─► headless Chrome ─► out/frames/step-XX-<id>.png
                                       └─► narration ─► voice-generator (1 run per step) ─► out/audio/step-XX-<id>.mp3
```

## Running it

Actions → **Render episode** → Run workflow.

| Input | Meaning |
| --- | --- |
| `episode` | name of the episode, format `[number]-[slug]`, e.g. `8-conditions`. It must match the folder `episodes/<name>/` |
| `voice` | generate the voices (default: yes). Untick it to get the frames only |
| `upload_video` | upload the finished video as the artifact `video-<episode>` (default: yes, only when voices are generated; see below) |
| `upload_audio` | upload the audio as the artifact `audio-<episode>` (default: no, see below) |

The workflow validates the name and the episode first (every problem is listed at once), renders one frame per step and uploads them as the artifact `frames-<episode>`. Then, if `voice` is ticked, it generates the voices.

## Voices

The workflow has three jobs:

1. **Frames and animation**: validates the episode, renders the screens (and the typing) and lists the voice segments.
2. **Voice `<segment>`**: one job per segment of the narration (a matrix, `fail-fast: false`, all started at once). Each job dispatches one run of the `generate.yml` workflow of [`pierreminiggio/voice-generator`](https://github.com/pierreminiggio/voice-generator) through the GitHub API, waits for it (timeout 2 h 30), checks that the audio is in the release of the **private** repository of voice-generator, then **deletes the run**. **If one voice fails, open the workflow run and click "Re-run failed jobs"**: only the failed segments are generated again, then the video job runs.
3. **Episode video**: downloads the frames, downloads the audio from the private releases to `out/audio/step-XX-<id>-l<line>s<part>.mp3` (and `out/audio/manifest.json`), **deletes the releases and their tags**, then assembles the video.

The narration of a step is sent as the inline `text` input, so it is visible in the (public) inputs of the voice-generator run. Every line of the narration becomes a sentence.

**How the text is spoken** (`tuto_renderer/speech.py`): write the narration as it reads, the renderer adapts it for the voice.

- File names: `index.php` is said "index point PHP".
- Symbols (in the text or between quotes): `>=` supérieur ou égal, `<=` inférieur ou égal, `==` double égal, `===` triple égal, `!=` différent de, `!==` strictement différent de, `=` égal, `>` supérieur à, `<` inférieur à, `&&` et, `||` ou, `$age` dollar age. Parentheses are not read.
- Programming keywords (`if`, `else`, `elseif` said "else if", `true`, `false`, `echo`, `var_dump` said "var dump", `bool`, `return`, `function`) are spoken by an **English** voice: the line is cut into segments, one voice-generator run per segment (`language: en`, `cfg_weight: 0` to limit the French accent), and the segments are put back together in the video.

Repository secrets to add here (Settings → Secrets and variables → Actions):

| Secret | Value |
| --- | --- |
| `VOICE_GENERATOR_TOKEN` | fine-grained token with **Actions: read and write** on `voice-generator`, and **Contents: read and write** on the private repository (to download then delete the release) |
| `VOICE_CLONER_REPO` | `owner/name` of the private repository, the same value as the secret of voice-generator |

The name of the private repository is masked in the logs and never printed. The audio is not uploaded by default: the artifacts of a public repository can be downloaded by any signed-in GitHub user, so tick `upload_audio` only if this repository is private.

The first episode created in this repository is number **8**: 7 episodes were published before.

## An episode

`episodes/<number>-<slug>/episode.json`:

```json
{
  "number": 8,
  "slug": "conditions",
  "title": "Les conditions en PHP (if, else, elseif)",
  "title_file": "^ Les conditions.txt",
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

A step is one screen plus what is said while it is shown. Optional keys of a step:

- `pointer`: where the mouse goes, an object or a list of `{ "at": <narration line, from 1>, "band": "left|middle|right", "line": <code line> | "target": "<name>" }`. The pointer glides to the target as the narration line starts, and stays there. Targets: `code-<n>` (or `"line": n`), `command-<n>` and `output-<n>` in a console (n-th command), `kicker`, `heading`, `description`, `code`, `table`, `section-<n>`, `example` in a doc, `heading`, `text`, `field`, `button` in a web page, `folder-current`, `title-file`, `entry-<n>` on the left. An unknown name stops the render and lists the available ones.
- `type_line`: the narration line (from 1) during which the typing happens; by default the last one.
- In a band, `"typed": false` makes the screen appear at once instead of being typed.

**Typing.** What is new in the middle band compared with the last screen of the same kind is typed key by key (with keyboard sounds): new lines (Enter, auto-indent), the characters added to a line, a value that is erased then retyped, deleted lines. In a console, the command is typed, Enter is pressed, then the output appears; a console that does not continue the previous one is cleared and typed again. The first step is never typed. The first step defines the three bands; a band left out of a later step keeps its previous state. Step ids are unique (`a-z`, `0-9`, `-`, `_`).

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
GH_TOKEN=... VOICE_CLONER_REPO=owner/name EPISODE=8-conditions OUT_DIR=out python -m tuto_renderer voice
```

Frames need Chrome (`CHROME_BIN`, or `google-chrome`, `chromium` in the PATH); the tests that need it are skipped otherwise.

Rules for contributors and agents are in [AGENTS.md](AGENTS.md): TDD, and every increment delivered as a zip plus the list of `rm` commands.

## The video

The `frames` step renders the final screen of every step (`out/frames`), the screens of the typing (`out/states`, one image per key, rendered by several Chromes at once) and `out/animation.json` (the screens, their timing, the places where the mouse goes, read from the page itself).

Once the voices are there, each step becomes a clip: the segments of the narration one after the other (0.25 s of silence before, 0.45 s after), the typing starting with its narration line, keyboard sounds synthesized (nothing to download) and the mouse pointer drawn over the video. The clips are concatenated into `out/video/episode.mp4` (1920x1080, H.264 + AAC). `out/video/timeline.json` gives the start and duration of every step and the start and end of every line of narration (useful later for subtitles). The video is uploaded as the artifact `video-<episode>`; as for the audio, artifacts of a public repository can be downloaded by any signed-in GitHub user, so untick `upload_video` if you do not want that.

Every voice-generator run is deleted as soon as it has finished (success or failure), since its inputs contain the narration. This is why the token needs **Actions: read and write** on `voice-generator`. A run that cannot be deleted is reported as an error in the log: delete it by hand.

## Next increments

1. Subtitles (.sbv) from `timeline.json`, title card.
2. Typing in the web band (the field), a click effect on the pointer.

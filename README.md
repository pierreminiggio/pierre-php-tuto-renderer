# pierre-php-tuto-renderer

Renders an episode of the "Apprendre PHP" tutorial series from data: the visuals (PNG frames) and the cloned voice today, the final video in the next increments.

```
episodes/<number>-<slug>/episode.json ─┬─► scenes (HTML + CSS) ─► headless Chrome ─► out/frames/step-XX-<id>.png
                                       └─► narration ─► voice cache (private repo) ─► voice-generator (1 run per 10 new segments) ─► review ─► out/audio/step-XX-<id>.mp3
```

## Running it

Actions → **Render episode** → Run workflow.

| Input | Meaning |
| --- | --- |
| `episode` | name of the episode, format `[number]-[slug]`, e.g. `8-conditions`. It must match the folder `episodes/<name>/` |
| `languages` | extra audio tracks and subtitles besides French, as codes separated by commas, e.g. `en,de` (default: `en`; empty: French only). Keep the same value on every run of an episode, see "Languages" |
| `voice` | generate the voices that are not in the voice cache yet (default: yes). Untick it to only use the cache |
| `regenerate` | voices to generate again even if cached: the segment names copied from the review page (commas, spaces or new lines) |
| `approve` | approve every other pending voice of the episode (default: no, see "Listening to the voices") |
| `upload_video` | upload the finished video as the artifact `video-<episode>` and the extra audio tracks as `audio-tracks-<episode>` (default: yes; see below) |

The workflow validates the name and the episode first (every problem is listed at once), renders one frame per step and uploads them as the artifact `frames-<episode>`. Then it generates the voices that are missing from the cache, asks you to listen to them, and builds the video, even before every voice is approved.

## Posting with pierre-youtube-content-manager

- `"ready": true` in `episode.json` lets the content manager post the episode (episodes are posted in number order, none is skipped).
- Every run uploads the artifact `status-<episode>` (`status.json`: how many voices are still pending), and `review/<episode>.zip` holds `review.json`, the data of the review page. The content manager uses them to run the review in a Telegram chat.
- The `frames-<episode>` artifact only serves to pass the frames to the video job: it is deleted at the end of a successful run.

## Reading a script

`viewer.html` shows the script of an episode in colour: narration, English, and the screen of each step. The list of episodes is built from the `episodes/` folder.

- From the repository root, run `python -m http.server 8000` and open `http://localhost:8000/viewer.html`: the list fills by itself.
- Or double-click `viewer.html`, then pick the `episodes` folder (a page opened as a file cannot list folders by itself). The titles of the other videos are only shown with the first way.

## Creating a file on screen

In a `code` band, `"save_as": "index.php"` (the name of the active tab) shows the creation of the file during the `type_line`: an `untitled file` tab, the "save as" popup where the name is typed, the pointer clicking **Enregistrer**, then the code being typed. In a `tutorials` left band, `"open_file": "index.php"` lists that file, highlighted, under the folder of the episode; it only appears once saved.

The keyboard sounds are takes cut from a recording of a real keyboard (`assets/sounds`).

## Window switch

When the middle band changes between `code` and `terminal`, an Alt+Tab popup is shown with its key sounds, then the step is typed. It happens during the `type_line`: set it to 1.

## YouTube titles and descriptions

The optional `"youtube"` block of an episode holds a `title`, a `description` and chapter names for `fr`, `en`, `es`, `de`, `it`, `zh-Hans` and `zh-Hant`, and the ids of the steps that start a chapter. The video job writes one file per language (title, blank line, description) in `out/youtube/metadata`. `{chapters}` in a description becomes the timed list of chapters, and `{docs}` the links of the php.net pages shown on screen (required when the episode shows one).

A link to another episode is written as the placeholder `lien-episode-[number]` (for example `lien-episode-7`), to be replaced by the real link when publishing.

## Languages

The video is in French. Each language of `languages` adds an audio track and a subtitle file.

- **Translations** are written in `episode.json`, one line per narration line, in each step: `"translations": { "en": ["...", "..."] }`. A picked language that is not translated everywhere stops the run at validation. Episode 8 is translated in `en`.
- **Languages the voice can speak**: `ar`, `da`, `de`, `el`, `en`, `es`, `fi`, `he`, `hi`, `it`, `ja`, `ko`, `ms`, `nl`, `no`, `pl`, `pt`, `ru`, `sv`, `sw`, `tr`, `zh`. Code symbols (`>=`, `==`...) and file names are spelled out in French and English only: in the other languages, write them in words.
- **French quotes**: in a translation, write `{fr:...}` around French text that must be said in French, such as a message shown by the program (`the message \"{fr:Tu es mineur}\"`). The subtitles show the text without the marker.
- **Timing**: a line lasts as long as its longest language, so every track starts each line at the same time. A long language therefore adds pauses to the French video. Pick all the languages before uploading: adding one later changes the timing of the video.
- The new voices of every language go through the same review.

### Files for YouTube

| Artifact | Content |
| --- | --- |
| `video-<episode>` | `episode.mp4`, French audio |
| `audio-tracks-<episode>` | one `<language>.m4a` per extra language (AAC 48 kHz stereo, voice and keyboard sounds, same length as the video) |
| `subtitles-<episode>` | `fr.sbv` and one `<language>.sbv` per extra language |

The YouTube Data API can upload the video and the subtitles (`captions.insert`, the file name gives `snippet.language`), but it has **no endpoint for extra audio tracks**: add them by hand in YouTube Studio (Languages → Add language → Dub). Multi-language audio is only open to channels with access to it.

## Voices

The workflow has four jobs:

1. **Frames and animation**: validates the episode, lists the voice segments that are **not in the cache** (plus those in `regenerate`), renders the screens (and the typing).
2. **Voices `<batch>`**: one job per batch of 10 missing segments (a matrix, `fail-fast: false`, all started at once). Each job dispatches one run of the `generate-batch.yml` workflow of [`pierreminiggio/voice-generator`](https://github.com/pierreminiggio/voice-generator) through the GitHub API, waits for it (timeout 2 h 30), checks the release of the **private** repository of voice-generator and **deletes the run**. The errors of the items that failed are printed in the log (`  <segment>: <error>`). **If a batch fails, open the workflow run and click "Re-run failed jobs"**: only that batch (10 voices at most) is generated again. Nothing is generated when everything is cached.
3. **Voice cache and review**: puts the new voices in the cache as *pending*, builds the review bundle, applies `approve`, then deletes the temporary releases.
4. **Episode video**: fetches the voices from the cache, approved or not, and builds the video. While a voice generated by this run (**NEW** on the review page) is heard, the picture has a transparent red overlay and the text "Audio to be approved" in its bottom right corner. Voices from an earlier run are not marked, even if still pending.

### The voice cache

The cache is the orphan branch `voice-cache` of the **private** repository (`VOICE_CLONER_REPO`): `audio/<key>.mp3`, `index.json` (status of every key: `pending` or `approved`) and `review/<episode>.zip`. The key is a hash of the voice, the language, the text and the generation settings, so **the same sentence is never generated twice, in any episode**. Nothing private is committed to this repository.

### Listening to the voices

The voice model sometimes adds something after what it says (a stray syllable, a noise). Instead of cutting it automatically, every new voice has to be approved. The review page holds every voice of the episode, each marked **NEW** (generated by this run) or **CACHE** (from an earlier run), and approved or to review. It shows the new ones only at first; a button switches between those and all of them:

1. When the run ends with voices pending, the video is built anyway and the summary of the run says what to do. In the private repository, branch `voice-cache`, download `review/<episode>.zip`, unzip it and open `review.html` (nothing is loaded from the internet).
2. Listen to each voice to review (its play button plays that voice only; **Play all** at the top plays the shown ones in order), tick **Bad** for those with a problem. The page warns about the voices where something is heard after the speech (a hint only: the audio is never modified). **Validate one by one** goes through the shown voices in order: each one plays by itself, 👍 keeps it, 👎 adds it to the list to regenerate, and the next one starts. At the end, **Restart from scratch** clears every choice and starts again. Copy the list of bad segments.
3. Run the workflow again with the list in `regenerate` and `approve` ticked: the bad voices are generated again (pending), all the **other** pending voices are approved.
4. Repeat from 1 until nothing is pending: that video is the one to publish. Voices that are already approved are reused by this episode and by any other episode that says the same sentence.

Each review bundle is committed on the `voice-cache` branch, so its git history grows with every review.

The narration is sent as the inline `items` input, so it is visible in the (public) inputs of the voice-generator run. Every line of the narration becomes a sentence.

**How the text is spoken** (`tuto_renderer/speech.py`): write the narration as it reads, the renderer adapts it for the voice.

- File names: `index.php` is said "index point PHP".
- Symbols (in the text or between quotes): `>=` supérieur ou égal, `<=` inférieur ou égal, `==` double égal, `===` triple égal, `!=` point d'exclamation égal, `!==` point d'exclamation double égal, `=` égal, `>` supérieur à, `<` inférieur à, `&&` et, `||` ou, `$age` dollar age. Parentheses are not read. A line ending with a comma keeps it for the voice, and the video leaves the pause of a comma (0.3 s) before the next line: to make a list be said with its pauses on the commas, write one item per line.
- Programming keywords (`if`, `else`, `elseif` said "else if", `true`, `false`, `echo`, `var_dump` said "var dump", `bool`, `return`, `function`, `foreach`, `for`, `while`, `array`, `count`) are spoken by an **English** voice: the line is cut into segments, one item per segment of the batch (`language: en`, `cfg_weight: 0` to limit the French accent), and the segments are put back together in the video.

Repository secrets to add here (Settings → Secrets and variables → Actions):

| Secret | Value |
| --- | --- |
| `VOICE_GENERATOR_TOKEN` | fine-grained token with **Actions: read and write** on `voice-generator`, and **Contents: read and write** on the private repository (to read the cache, commit to the `voice-cache` branch, and delete the temporary releases) |
| `VOICE_CLONER_REPO` | `owner/name` of the private repository, the same value as the secret of voice-generator |

The name of the private repository is masked in the logs and never printed. The separate voice files are never uploaded as artifacts (artifacts of a public repository can be downloaded by any signed-in GitHub user): they only live in the private repository. The finished video and audio tracks are uploaded unless `upload_video` is unticked.

The first episode created in this repository is number **8**: 7 episodes were published before.

## An episode

How the narration is written (voice, structure, what to avoid): [docs/SCRIPT_STYLE.md](docs/SCRIPT_STYLE.md).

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

- `pointer`: where the mouse goes, an object or a list of `{ "at": <narration line, from 1>, "band": "left|middle|right", "line": <code line> | "target": "<name>" }`. The pointer glides to the target as the narration line starts, and stays there. Targets: `code-<n>` (or `"line": n`), `command-<n>` and `output-<n>` in a console (n-th command), `kicker`, `heading`, `description`, `code`, `table`, `row-<n>` (n-th row of the table), `section-<n>`, `example` in a doc, `heading`, `text`, `item-<n>`, `field`, `button` in a web page, `folder-current`, `title-file`, `entry-<n>` on the left. An unknown name stops the render and lists the available ones.
- `type_line`: the narration line (from 1) during which the typing happens; by default the last one. The lines after it are said once everything is typed and shown (plus 0.5 s): `["Si j'exécute,", "on voit bien le message."]` with `type_line: 1` types the command while the first line is said, then says what happens when the result is on screen.
- In a band, `"typed": false` makes the screen appear at once instead of being typed.

**Typing.** What is new in the middle band compared with the last screen of the same kind is typed key by key (with keyboard sounds): new lines (Enter, auto-indent), the characters added to a line, a value that is erased then retyped, deleted lines. In a console, the command is typed, Enter is pressed, then the output appears; output added to the last command (such as `^C`) just appears; a console that does not continue the previous one is cleared and typed again. The first step is never typed. The first step defines the three bands; a band left out of a later step keeps its previous state. Step ids are unique (`a-z`, `0-9`, `-`, `_`).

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
- `video`: `episode`, the number of another video listed in `assets/videos/videos.json`; shows its thumbnail and title (target `video`).
- `web`: `url`, `heading`, `text` (one paragraph, or a list of them: targets `text`, `text-2`...), `items` (a bulleted list: targets `item-1`, `item-2`...), `field_label`, `field_value`, `button`.

Fonts (Inter and JetBrains Mono, SIL Open Font License) are bundled in `assets/fonts/`.

## Development

```
pip install -r requirements-dev.txt
python -m pytest
EPISODE=8-conditions OUT_DIR=out python -m tuto_renderer frames
EPISODE=9-premiere-page-web LANGUAGES=en python -m tuto_renderer reuse   # voices already said by earlier episodes (offline)
GH_TOKEN=... VOICE_CLONER_REPO=owner/name EPISODE=8-conditions OUT_DIR=out python -m tuto_renderer fetch   # the voices, from the cache
```

Frames need Chrome (`CHROME_BIN`, or `google-chrome`, `chromium` in the PATH); the tests that need it are skipped otherwise.

Rules for contributors and agents are in [AGENTS.md](AGENTS.md): TDD, and every increment delivered as a zip plus the list of `rm` commands.

## The video

The `frames` step renders the final screen of every step (`out/frames`), the screens of the typing (`out/states`, one image per key, rendered by several Chromes at once) and `out/animation.json` (the screens, their timing, the places where the mouse goes, read from the page itself).

Once the voices are there, each step becomes a clip: the segments of the narration one after the other (0.25 s of silence before, 0.45 s after), the typing starting with its narration line (the lines after it wait for the end of the typing), keyboard sounds synthesized (nothing to download) and the mouse pointer drawn over the video. The clips are concatenated into `out/video/episode.mp4` (1920x1080, H.264 + AAC). `out/video/timeline.json` gives the start and duration of every step and the start and end of every line of narration (useful later for subtitles). The video is uploaded as the artifact `video-<episode>`; artifacts of a public repository can be downloaded by any signed-in GitHub user, so untick `upload_video` if you do not want that (it also covers the extra audio tracks).

Every voice-generator run is deleted as soon as it has finished (success or failure), since its inputs contain the narration. This is why the token needs **Actions: read and write** on `voice-generator`. A run that cannot be deleted is reported as an error in the log: delete it by hand.

## Next increments

1. Title card.
2. Typing in the web band (the field), a click effect on the pointer.

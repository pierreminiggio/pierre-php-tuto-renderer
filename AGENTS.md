# AGENTS.md

Rules for anyone (human or AI agent) working on this repository. Follow them for every increment.

## Development requirements

Every new feature and every bug fix follows **TDD**:

1. Write a failing test that describes the expected behavior (for a bug: a test that reproduces it).
2. Run it and confirm it fails for the right reason.
3. Write the minimum code that makes it pass.
4. Refactor with the tests green.
5. Run the whole suite before delivering (`python -m pytest`).

Workflow changes are covered too: `tests/test_workflow.py` parses the files of `.github/workflows/` and runs `actionlint` when it is installed. Change the test first, then the workflow.

Tests must not need network access, secrets or any other repository. Tests that need a real Chrome (screenshots) are skipped when none is installed; everything else must be testable without it.

## Delivery requirements

Every increment is delivered as:

1. **A zip file** containing all the created and edited files, each at its correct path relative to the repository root, so the content can be dragged and dropped onto the repository folder as is. The zip has no wrapper folder. Deliver a zip even if only one file changed.
2. **A list of `rm` commands in the chat** for every file that must be deleted to apply the increment (paths relative to the repository root). If nothing needs to be deleted, say so explicitly.

## Writing scripts

- Every narration follows [docs/SCRIPT_STYLE.md](docs/SCRIPT_STYLE.md) (Pierre's voice, structure, standalone episodes). When the owner corrects the style of a script, add the lesson to that file.
- Audio: write the script without looking at earlier audio. Once it is finished, run `python -m tuto_renderer reuse` to see what is reused (only exactly identical text is) and give identical French lines the same translation. See "Reusing audio" in the style guide.
- Documentation pages: only show real php.net addresses, and put `{docs}` near the end of every description so that they are linked.

## Posting

- A new episode starts with `"ready": false`; the owner sets it to `true` when it may be posted.
- `pierre-youtube-content-manager` relies on: `ready`, the artifact names and file names of `render.yml`, `status.json` and `review.json`. Change them there too.

## Links to episodes

- Every mention of another video shows its thumbnail and title on screen (`"type": "video"` in the right band, data in `assets/videos/`). Ask the owner for the ones that are missing.
- In a YouTube description, a link to an episode is written as the placeholder `lien-episode-[number]` (for example `lien-episode-7`). Never invent a URL.
- When the owner asks to link an episode, or mentions a link to an episode that is not part of this repository, and has not given its number: ask which episode number it is before writing the placeholder. Do not guess it.

## Repository facts

- Purpose: render an episode of the "Apprendre PHP" tutorial series from data (visuals as PNG frames, then voice, then video). One GitHub Actions workflow is run per episode, called with the episode name.
- **Episode name format: `[number]-[slug]`**, e.g. `8-conditions` (number without leading zero, slug in lowercase letters, digits and `-`). 7 episodes were already published before this repository existed, so the first episode created here is number **8**.
- An episode lives in `episodes/<number>-<slug>/episode.json`. It is the single source of truth: the title, and an ordered list of steps. Each step has its `narration` (what is said) and the state of the three screen bands: `left`, `middle`, `right`. A band missing from a step keeps the state of the previous step.
- The screen is a 1920x1080 frame split into 3 bands (explorer 416 px, code or terminal 880 px, browser or documentation 560 px, 16 px margin and gutter). **No webcam.** Band variants: left = `tutorials` | `files`, middle = `code` | `terminal`, right = `doc` | `web`. Adding a variant means adding it in `tuto_renderer/scenes.py`, in the README and in the tests at the same time.
- Visuals are HTML + CSS rendered to PNG with headless Chrome (`CHROME_BIN` or the first of `google-chrome`, `google-chrome-stable`, `chromium`, `chromium-browser` found in the PATH). Fonts (Inter, JetBrains Mono, SIL OFL) are bundled in `assets/fonts/`, never loaded from the network, so a render is identical everywhere.
- Python >= 3.11, standard library only at run time, `pathlib`, UTF-8 everywhere. Test dependencies are in `requirements-dev.txt`.
- Languages: French is the video; the `languages` input adds audio tracks (`out/youtube/audio-tracks/<code>.m4a`) and subtitles (`out/youtube/subtitles/<code>.sbv`, French included). Translations live in `episode.json` (`translations` in each step, one line per narration line). A line lasts as long as its longest language. Extra-language segment names end with `-<code>`; the French ones never change (cache and review lists depend on them). This project never calls the YouTube API.
- Voice: one run of the `generate-batch.yml` workflow of `pierreminiggio/voice-generator` per batch of 10 segments (runners are limited: never one run per segment), dispatched through the GitHub API (`tuto_renderer/github.py`, `tuto_renderer/voice.py`), with the segments as the inline `items` input (one `{text, language, output_name}` item each). The audio and a `report.json` come back as ONE release of the PRIVATE repository, tag `voice-<batch>-<run id>`: the voice job prints the errors of the report and deletes its run; the `store` command reads the releases, puts the audio in the cache, then deletes the release and its tag. Tags carry the run id (`voice-<episode>-r<run id>-batch-NN-<run>`). Secrets: `VOICE_GENERATOR_TOKEN` (becomes `GH_TOKEN` in the step) and `VOICE_CLONER_REPO` (owner/name of the private repository). Never write a token in the code, the tests or the logs.
- Never print the name of the private repository, the token or a GitHub URL: the logs can be public. The command prints `::add-mask::` for the repository name before anything else. Error messages of `tuto_renderer/github.py` carry the HTTP status and GitHub's message only.
- The workflow has four jobs: prepare (frames, animation, `plan` = the batches of voices NOT in the cache, as a JSON matrix of `{name, stems}`), voice (one matrix job per batch, so that GitHub's "Re-run failed jobs" can retry one alone), store (`store`: new voices into the cache as `pending`, review bundle, `approve`, delete the releases; output `pending`), video (`fetch` the audio from the cache, approved or not, then `video`). A voice job never reads the audio; only `store` does.
- Every voice-generator run is deleted once finished (success or failure; timed-out runs are cancelled and reported). A run that stays is an error.
- Speech: `tuto_renderer/speech.py` cuts a narration line into French/English segments (file names, symbols, keywords); one batch item per segment. Tails the voice model adds after a segment are NEVER cut automatically: `audio.py` only gives a warning hint to the review page (`review.py`), and a human approves or regenerates each voice. A line after the `type_line` is said once the typing is done. Typing: `animation.py` (beats from state diffs), `sounds.py` (recorded keys, `assets/sounds`), `cursor.py` (pointer image), `pointer.py` (targets read from the DOM geometry written by the scene script). Every Chrome runs with its own `--user-data-dir`.
- Video: `tuto_renderer/video.py` builds one clip per step with ffmpeg (frame + audio, lead/tail padding), concatenates them into `out/video/episode.mp4` and writes `timeline.json`.
- Separate voice files are never uploaded as artifacts (artifacts of a public repository can be downloaded by any signed-in GitHub user). The only audio uploaded is that of the finished episode: the video and the extra audio tracks (`out/youtube/audio-tracks`), both under the `upload_video` input. The voice cache and the review bundle live only on the branch `voice-cache` of the PRIVATE repository (`cache.py`: content-addressed keys, `index.json` with `pending`/`approved`, one git commit per run through the Git Data API). The video is built even with pending voices: while a voice generated by this run is heard (the plan's batches, **NEW** on the review page), it has a red transparent overlay and "Audio to be approved". Inputs `regenerate` (segments to redo even if cached) and `approve` (approve the other pending voices) drive the review loop.
- In workflows, never write `${{ inputs.* }}`, `${{ secrets.* }}` or `${{ github.event.* }}` inside a `run:` script. Pass them through `env:` or `with:`. Python helpers call subprocesses with a list, never through a shell.
- Triggers: `workflow_dispatch` only. The token of the workflow stays `contents: read` unless a step really needs more. Actions are pinned to a major version.
- Any new workflow input goes in three places at once: the workflow file, `tuto_renderer/` validation and the README. The tests fail if they drift.

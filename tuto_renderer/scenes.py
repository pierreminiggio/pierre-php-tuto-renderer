"""Builds the HTML of one screen of an episode: 3 bands in a 1920x1080 frame, no webcam.

Band variants: left = tutorials | files, middle = code | terminal, right = doc | web.
Pure code: returns a string, never touches the disk or a browser. Every text coming from the
episode data goes through html.escape.
"""
from __future__ import annotations

from html import escape

from .episode import Episode, ResolvedStep
from .highlight import highlight_php

WIDTH, HEIGHT = 1920, 1080
GUTTER = 16
BAND_WIDTHS = {"left": 416, "middle": 880, "right": 560}
VISIBLE_FOLDERS = 10  # an explorer scrolls: only the last folders are visible
MAX_CODE_COLUMNS = 40  # characters that fit in the code band at 32 px
MAX_TERMINAL_COLUMNS = 46

FONT_FILES = (
    ("Inter", 400, "inter-latin-400-normal.woff2"), ("Inter", 500, "inter-latin-500-normal.woff2"),
    ("Inter", 600, "inter-latin-600-normal.woff2"), ("Inter", 700, "inter-latin-700-normal.woff2"),
    ("JetBrains Mono", 400, "jetbrains-mono-latin-400-normal.woff2"),
    ("JetBrains Mono", 500, "jetbrains-mono-latin-500-normal.woff2"),
    ("JetBrains Mono", 700, "jetbrains-mono-latin-700-normal.woff2"),
)

FOLDER_ICON = ('<svg width="32" height="32" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 '
               '2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7z" fill="#f2c14e"/></svg>')
FILE_ICON = ('<svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" '
             'stroke-linejoin="round" aria-hidden="true"><path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4"/></svg>')
TITLE_FILE_ICON = ('<svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" '
                   'stroke-linejoin="round" aria-hidden="true"><path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4"/>'
                   '<path d="M9 12h6M9 16h6"/></svg>')
SMALL_FOLDER_ICON = FOLDER_ICON.replace('width="32" height="32"', 'width="22" height="22"')
LOCK_ICON = ('<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#9aa3b2" stroke-width="2" '
             'aria-hidden="true"><rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/></svg>')
TERMINAL_ICON = ('<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#9aa3b2" stroke-width="2" '
                 'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 6l6 6-6 6"/>'
                 '<path d="M13 19h7"/></svg>')

CSS = """
*{box-sizing:border-box;font-variant-ligatures:none;font-feature-settings:"liga" 0,"calt" 0}
html,body{margin:0;background:#0b0e14}
.stage{width:1920px;height:1080px;padding:16px;display:flex;gap:16px;background:#0b0e14;color:#e6e9ef;
font-family:'Inter',system-ui,sans-serif;overflow:hidden}
.band{flex:none;display:flex;flex-direction:column;border:1px solid #2a303c;border-radius:14px;overflow:hidden}
.band[data-band=left]{width:416px;background:#161a22}
.band[data-band=middle]{width:880px;background:#12151c}
.band[data-band=middle].terminal{background:#0c0e13}
.band[data-band=right]{width:560px;background:#f7f7fb}
.band[data-band=right].web{background:#ffffff}
.titlebar{height:48px;flex:none;display:flex;align-items:center;gap:12px;padding:0 20px;background:#1d222c;
border-bottom:1px solid #2a303c;font-size:18px;font-weight:500;color:#9aa3b2;white-space:nowrap}
.pathbar{padding:18px 20px 10px}
.path{display:flex;align-items:center;gap:12px;background:#0f1218;border:1px solid #2a303c;border-radius:10px;
padding:12px 16px;font-size:24px;color:#e6e9ef}
.path .sep{color:#7a8497}
.colhead{padding:10px 34px;font-size:18px;color:#9aa3b2;border-bottom:1px solid #2a303c}
.rows{display:flex;flex-direction:column;gap:6px;padding:14px}
.row{height:64px;display:flex;align-items:center;gap:18px;padding:0 20px;border-radius:10px;font-size:28px;color:#e6e9ef}
.row span.name{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.row.file{color:#cbd2e0;font-size:26px}
.row.file svg{color:#9aa3b2}
.row.current,.row.selected{background:#6a5cf0;color:#ffffff;font-weight:700}
.row.selected svg{color:#ffffff}
.badge{margin-left:auto;font-size:16px;font-weight:600;letter-spacing:.06em;text-transform:uppercase;
background:#ffffff;color:#4b3fc4;border-radius:6px;padding:4px 8px}
.row.open{background:#252b38;font-weight:700}
.row.nested{margin-left:44px}
.band[data-band=middle]{position:relative}
.shade{position:absolute;inset:0;background:rgba(5,7,11,.55);display:flex;align-items:flex-start;justify-content:center;
padding-top:170px}
.dialog{width:660px;background:#1d222c;border:1px solid #454e63;border-radius:14px;padding:30px 34px;
box-shadow:0 24px 70px rgba(0,0,0,.6);display:flex;flex-direction:column;gap:16px}
.dialog .head{font-size:28px;font-weight:700}
.dialog .field-label{font-size:20px;color:#9aa3b2}
.dialog .field{height:64px;display:flex;align-items:center;padding:0 18px;background:#0f1218;border:2px solid #6a5cf0;
border-radius:10px;font-family:'JetBrains Mono',ui-monospace,monospace;font-size:28px}
.dialog .buttons{display:flex;justify-content:flex-end;gap:14px;margin-top:8px}
.dialog .button{padding:14px 30px;border-radius:10px;font-size:22px;font-weight:700;background:#2a303c;color:#cbd2e0}
.dialog .button.primary{background:#6a5cf0;color:#ffffff}
.dialog .button.pressed{background:#4b3fc4;transform:scale(.95)}
.switcher{font-family:'Inter',system-ui,sans-serif;color:#e6e9ef;position:fixed;left:50%;top:50%;transform:translate(-50%,-50%);display:flex;gap:28px;padding:34px;
background:rgba(32,38,50,.97);border:1px solid #454e63;border-radius:18px;box-shadow:0 30px 90px rgba(0,0,0,.7)}
.win{width:380px;display:flex;flex-direction:column;gap:14px;padding:16px;border:4px solid transparent;border-radius:12px}
.win.selected{border-color:#a99cff;background:#2c3446}
.win .name{font-size:22px;font-weight:600;white-space:nowrap;overflow:hidden}
.win .thumb{height:210px;border:1px solid #2a303c;border-radius:8px;padding:22px;display:flex;flex-direction:column;gap:16px}
.win .thumb i{display:block;height:10px;border-radius:5px;background:#3a4356}
.status{margin-top:auto;padding:14px 24px;border-top:1px solid #2a303c;font-size:18px;color:#9aa3b2}
.tabs{height:48px;flex:none;display:flex;align-items:stretch;background:#1d222c;border-bottom:1px solid #2a303c;font-size:20px}
.tab{display:flex;align-items:center;padding:0 26px;color:#9aa3b2;border-top:3px solid transparent}
.tab.active{background:#12151c;color:#e6e9ef;border-top-color:#a99cff}
.crumb{height:46px;flex:none;display:flex;align-items:center;gap:10px;padding:0 28px;font-size:18px;color:#9aa3b2}
.codearea{flex:1;padding:10px 0;font-family:'JetBrains Mono',ui-monospace,monospace;font-size:32px;overflow:hidden}
.line{display:flex;align-items:center;height:52px}
.line.hl{background:#171c28}
.line.active{background:#1c2230}
.gutter{width:92px;flex:none;text-align:right;padding-right:30px;font-size:24px;color:#7a8497}
.line.active .gutter{color:#cbd2e0}
.code{white-space:pre;overflow:hidden;color:#e6e9ef}
.caret{display:inline-block;width:3px;height:38px;margin-left:2px;background:#a99cff;vertical-align:middle}
.caret.block{width:16px;height:34px;margin-left:0}
.tok-tag,.tok-keyword{color:#c792ea}.tok-variable{color:#82aaff}.tok-string{color:#c3e88d}
.tok-number{color:#f78c6c}.tok-function{color:#ffcb6b}.tok-operator{color:#89ddff}.tok-punct{color:#89ddff}
.tok-comment{color:#7a8497;font-style:italic}
.editorstatus{height:40px;flex:none;display:flex;align-items:center;gap:28px;padding:0 28px;background:#1d222c;
border-top:1px solid #2a303c;font-size:16px;color:#9aa3b2}
.editorstatus .pos{margin-left:auto}
.termbody{flex:1;padding:36px;font-family:'JetBrains Mono',ui-monospace,monospace;font-size:28px;line-height:1.5;
color:#e6e9ef;overflow:hidden}
.termbody div{white-space:pre}
.termbody .blank{height:1.5em}
.u{color:#7ee787}.h{color:#d2a8ff}.w{color:#e3b341}.b{color:#79c0ff}.d{color:#8b94a7}
.urlbar{flex:1;display:flex;align-items:center;gap:10px;background:#0f1218;border-radius:8px;padding:7px 14px;
font-size:18px;color:#9aa3b2;overflow:hidden;white-space:nowrap}
.urltitle{padding:0 14px}
.page{flex:1;display:flex;flex-direction:column;gap:26px;padding:44px 40px;color:#1c2030;overflow:hidden}
.kicker{font-size:18px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:#4b3fc4}
.page h1{margin:0;font-family:'JetBrains Mono',ui-monospace,monospace;font-size:64px;font-weight:700;line-height:1.05}
.page h1.long{font-size:44px;line-height:1.15}
.page p{margin:0;font-size:26px;line-height:1.45;color:#3a4054}
pre.sig{margin:0;padding:24px;border-radius:12px;background:#1c2030;color:#e6e9ef;
font-family:'JetBrains Mono',ui-monospace,monospace;font-size:22px;line-height:1.5;overflow:hidden}
.label{font-size:18px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:#4b4f63}
.section{display:flex;flex-direction:column;gap:8px}
.section p{font-size:24px;line-height:1.4}
table.ops{width:100%;border-collapse:collapse;font-size:22px}
table.ops td{padding:10px 0;border-bottom:1px solid #d3d6e6;vertical-align:top}
table.ops td:first-child{font-family:'JetBrains Mono',ui-monospace,monospace;color:#1c2030;padding-right:16px;white-space:nowrap}
table.ops td:last-child{color:#3a4054}
.example{border:1px solid #d3d6e6;border-radius:12px;padding:20px 24px;display:flex;flex-direction:column;gap:10px;background:#ffffff}
.example .cap{font-size:18px;color:#4b4f63}
.example .src{font-family:'JetBrains Mono',ui-monospace,monospace;font-size:24px;color:#1c2030}
.example .res{font-family:'JetBrains Mono',ui-monospace,monospace;font-size:28px;font-weight:700;color:#4b3fc4}
.page.video{padding:44px 24px}
.card{display:flex;flex-direction:column;gap:18px}
.card img{display:block;width:100%;aspect-ratio:16/9;object-fit:cover;border-radius:14px;box-shadow:0 12px 30px rgba(28,32,48,.25)}
.card .name{font-size:30px;font-weight:700;line-height:1.3;color:#1c2030}
.web h1{font-family:'Inter',system-ui,sans-serif;font-size:56px;letter-spacing:-.01em;line-height:1.1}
.web ul{margin:0;padding-left:34px;font-size:30px;line-height:1.7;color:#1c2030}
.web form{margin:0;display:flex;flex-direction:column;gap:12px}
.web label{font-size:20px;font-weight:600;color:#3a4054}
.web input{height:60px;padding:0 18px;border:2px solid #b8bdd3;border-radius:10px;font-family:'Inter',system-ui,sans-serif;
font-size:26px;color:#1c2030;background:#ffffff}
.web button{height:60px;border:0;border-radius:10px;background:#6a5cf0;color:#ffffff;font-family:'Inter',system-ui,sans-serif;
font-size:24px;font-weight:700}
"""


# Once the fonts are loaded, the position of every target is written in the DOM (read with --dump-dom).
GEOMETRY_SCRIPT = (
    "<script>document.fonts.ready.then(function(){var out={};"
    "document.querySelectorAll('[data-target]').forEach(function(el){var r=el.getBoundingClientRect();"
    "out[el.getAttribute('data-target')]=[Math.round(r.left),Math.round(r.top),Math.round(r.width),Math.round(r.height)];});"
    "var tag=document.createElement('script');tag.type='application/json';tag.id='geometry';"
    "tag.textContent=JSON.stringify(out);document.head.appendChild(tag);});</script>"
)


def _fonts_css(fonts_url: str) -> str:
    base = fonts_url.rstrip("/")
    return "".join(
        f"@font-face{{font-family:'{family}';font-weight:{weight};font-style:normal;"
        f"src:url({base}/{file}) format('woff2')}}\n"
        for family, weight, file in FONT_FILES
    )


def _e(value) -> str:
    return escape("" if value is None else str(value))


def _plural(count: int) -> str:
    return f"{count} élément" if count < 2 else f"{count} éléments"


def _status(count: int, selected: int) -> str:
    return f"{_plural(count)} · {selected} sélectionné" if selected else _plural(count)


def _path_bar(parts: list[str]) -> str:
    inner = '<span class="sep">›</span>'.join(f"<span>{_e(part)}</span>" for part in parts)
    return f'<div class="pathbar"><div class="path">{inner}</div></div>'


def _explorer(path: list[str], rows: str, count: int, selected: int) -> str:
    return (
        f'<div class="titlebar">{SMALL_FOLDER_ICON}<span>Explorateur de fichiers</span></div>'
        f'{_path_bar(path)}<div class="colhead">Nom</div><div class="rows">{rows}</div>'
        f'<div class="status">{_e(_status(count, selected))}</div>'
    )


def _left_tutorials(episode: Episode, state: dict) -> str:
    path = state.get("path") or ["dev", "php"]
    first = max(1, episode.number - VISIBLE_FOLDERS + 1)
    rows = []
    for number in range(first, episode.number + 1):
        current = number == episode.number
        attrs = f'data-folder="{number}"' + (' data-current="true" data-target="folder-current"' if current else "")
        open_file = state.get("open_file") if current else None
        marked = (" open" if open_file else " current") if current else ""
        rows.append(f'<div class="row{marked}" {attrs}>{FOLDER_ICON}<span class="name">{number}</span></div>')
        if open_file:  # the file of the editor, inside the folder of the episode
            rows.append(f'<div class="row file nested selected" data-open-file="{_e(open_file)}" data-target="open-file">'
                        f'{FILE_ICON}<span class="name">{_e(open_file)}</span></div>')
    rows.append(f'<div class="row file" data-title-file="true" data-target="title-file">{TITLE_FILE_ICON}'
                f'<span class="name">{_e(episode.title_file)}</span></div>')
    return _explorer(path, "".join(rows), episode.number + 1, 1)


def _left_files(state: dict) -> str:
    entries = state.get("entries") or []
    rows = []
    for number, entry in enumerate(entries, start=1):
        folder = entry.get("kind") == "folder"
        selected = bool(entry.get("selected"))
        classes = "row" + ("" if folder else " file") + (" selected" if selected else "")
        attrs = (f'data-entry="{_e(entry.get("name"))}" data-target="entry-{number}"'
                 + (' data-selected="true"' if selected else ""))
        badge = f'<span class="badge">{_e(entry["badge"])}</span>' if entry.get("badge") else ""
        icon = FOLDER_ICON if folder else FILE_ICON
        rows.append(f'<div class="{classes}" {attrs}>{icon}<span class="name">{_e(entry.get("name"))}</span>{badge}</div>')
    selected_count = sum(1 for entry in entries if entry.get("selected"))
    return _explorer(state.get("path") or ["dev", "php"], "".join(rows), len(entries), selected_count)


def _code_tokens(line: str) -> str:
    parts = []
    for kind, text in highlight_php(line):
        parts.append(_e(text) if kind == "plain" else f'<span class="tok-{kind}">{_e(text)}</span>')
    return "".join(parts)


def _save_dialog(state: dict) -> str:
    pressed = " pressed" if state.get("pressed") else ""
    return (
        '<div class="shade"><div class="dialog"><div class="head">Enregistrer sous</div>'
        '<div class="field-label">Nom du fichier</div>'
        f'<div class="field">{_e(state.get("name"))}<span class="caret"></span></div>'
        '<div class="buttons"><div class="button">Annuler</div>'
        f'<div class="button primary{pressed}" data-target="save-button">Enregistrer</div></div></div></div>'
    )


def _middle_code(episode: Episode, state: dict) -> str:
    tabs = state.get("tabs") or []
    active_tab = state.get("active_tab") or (tabs[0] if tabs else "")
    lines = state.get("lines") or []
    active_line = state.get("active_line")
    highlight = state.get("highlight") or []
    show_caret = state.get("cursor", True)

    tab_html = "".join(
        f'<div class="tab{" active" if tab == active_tab else ""}" data-tab="{_e(tab)}"'
        f'{" data-tab-active=" + chr(34) + "true" + chr(34) if tab == active_tab else ""}>{_e(tab)}</div>'
        for tab in tabs
    )
    line_html = []
    for number, text in enumerate(lines, start=1):
        attrs = f'data-line="{number}"'
        classes = ["line"]
        if number == active_line:
            attrs += ' data-active="true"'
            classes.append("active")
        if len(highlight) == 2 and highlight[0] <= number <= highlight[1]:
            attrs += ' data-highlight="true"'
            classes.append("hl")
        caret = '<span class="caret"></span>' if number == active_line and show_caret else ""
        line_html.append(f'<div class="{" ".join(classes)}" {attrs}><div class="gutter">{number}</div>'
                         f'<div class="code" data-target="code-{number}">{_code_tokens(text)}{caret}</div></div>')
    if active_line and 1 <= active_line <= len(lines):
        position = f"Ln {active_line}, Col {len(lines[active_line - 1]) + 1}"
    else:
        position = ""
    return (
        f'<div class="tabs">{tab_html}</div>'
        f'<div class="crumb"><span>{episode.number}</span><span>›</span><span>{_e(active_tab)}</span></div>'
        f'<div class="codearea">{"".join(line_html)}</div>'
        f'<div class="editorstatus"><span>PHP</span><span>UTF-8</span><span>LF</span>'
        f'<span class="pos">{_e(position)}</span></div>'
        f'{_save_dialog(state["dialog"]) if state.get("dialog") else ""}'
    )


def _prompt(user: str, cwd: str, branch: str | None) -> str:
    branch_html = f' <span class="b">({_e(branch)})</span>' if branch else ""
    return f'<span class="u">{_e(user)}</span> <span class="h">MINGW64</span> <span class="w">{_e(cwd)}</span>{branch_html}'


def _middle_terminal(episode: Episode, state: dict) -> str:
    user = state.get("user") or "pierre@PC"
    cwd = state.get("cwd") or f"~/dev/php/{episode.number}"
    branch = state.get("branch")
    title = state.get("title") or f"Git Bash · MINGW64:/c/dev/php/{episode.number}"
    parts = []
    for number, entry in enumerate(state.get("entries") or [], start=1):
        parts.append(f"<div>{_prompt(user, cwd, branch)}</div>")
        parts.append(f'<div><span class="d">$</span> <span data-target="command-{number}">{_e(entry.get("command"))}</span></div>')
        for position, output in enumerate(entry.get("output") or []):
            target = f' data-target="output-{number}"' if position == 0 else ""
            parts.append(f"<div><span{target}>{_e(output)}</span></div>")
        parts.append('<div class="blank"></div>')
    if state.get("prompt_active", True):
        parts.append(f"<div>{_prompt(user, cwd, branch)}</div>")
        typing = _e(state.get("typing") or "")
        parts.append(f'<div><span class="d">$</span> {typing}<span class="caret block"></span></div>')
    return f'<div class="titlebar">{TERMINAL_ICON}<span>{_e(title)}</span></div><div class="termbody">{"".join(parts)}</div>'


def _url_bar(url: str) -> str:
    return f'<div class="titlebar urltitle"><div class="urlbar">{LOCK_ICON}<span>{_e(url)}</span></div></div>'


def _right_doc(state: dict) -> str:
    heading = str(state.get("heading") or "")
    blocks = []
    if state.get("kicker"):
        blocks.append(f'<div class="kicker" data-target="kicker">{_e(state["kicker"])}</div>')
    blocks.append(f'<h1 class="{"long" if len(heading) > 14 else ""}" data-heading="{_e(heading)}" data-target="heading">{_e(heading)}</h1>')
    if state.get("description"):
        blocks.append(f'<p data-target="description">{_e(state["description"])}</p>')
    if state.get("code"):
        blocks.append(f'<pre class="sig" data-target="code">{_e(state["code"])}</pre>')
    table = state.get("table")
    if table:
        label = f'<div class="label">{_e(table.get("label"))}</div>' if table.get("label") else ""
        rows = "".join(f'<tr data-target="row-{number}"><td>{_e(left)}</td><td>{_e(right)}</td></tr>'
                       for number, (left, right) in enumerate(table.get("rows") or [], 1))
        blocks.append(f'<div class="section">{label}<table class="ops" data-target="table">{rows}</table></div>')
    for number, section in enumerate(state.get("sections") or [], start=1):
        blocks.append(f'<div class="section" data-target="section-{number}"><div class="label">{_e(section.get("label"))}</div>'
                      f'<p>{_e(section.get("text"))}</p></div>')
    example = state.get("example")
    if example:
        blocks.append(f'<div class="example" data-target="example"><div class="cap">{_e(example.get("label"))}</div>'
                      f'<div class="src">{_e(example.get("code"))}</div>'
                      f'<div class="res">{_e(example.get("result"))}</div></div>')
    url = state.get("url") or "php.net/manual/fr/"
    return f'{_url_bar(url)}<div class="page">{"".join(blocks)}</div>'


def _right_web(state: dict) -> str:
    blocks = []
    if state.get("heading"):
        blocks.append(f'<h1 data-target="heading">{_e(state["heading"])}</h1>')
    text = state.get("text")
    if text:  # one paragraph, or a list of them: targets "text", "text-2"...
        for number, paragraph in enumerate(text if isinstance(text, list) else [text], start=1):
            target = "text" if number == 1 else f"text-{number}"
            blocks.append(f'<p data-target="{target}">{_e(paragraph)}</p>')
    if state.get("items"):  # a bulleted list: targets "item-1", "item-2"...
        items = "".join(f'<li data-target="item-{number}">{_e(item)}</li>'
                        for number, item in enumerate(state["items"], start=1))
        blocks.append(f"<ul>{items}</ul>")
    if state.get("field_label") or state.get("button"):
        field = ""
        if state.get("field_label"):
            field = (f'<label for="field">{_e(state["field_label"])}</label>'
                     f'<input id="field" type="text" data-target="field" value="{_e(state.get("field_value"))}">')
        button = f'<button type="button" data-target="button">{_e(state["button"])}</button>' if state.get("button") else ""
        blocks.append(f"<form>{field}{button}</form>")
    return f'{_url_bar(state.get("url") or "localhost:8000")}<div class="page">{"".join(blocks)}</div>'


def _right_video(episode: Episode, state: dict) -> str:
    video = episode.videos[state["episode"]]
    return (f'{_url_bar("youtube.com")}<div class="page video"><div class="kicker">Lien dans la description</div>'
            f'<div class="card" data-target="video"><img src="{_e(video["thumbnail"])}" alt="">'
            f'<div class="name">{_e(video["title"])}</div></div></div>')


def _band(name: str, inner: str, extra_class: str = "") -> str:
    classes = f"band {extra_class}".strip()
    return f'<section class="{classes}" data-band="{name}">{inner}</section>'


def _switcher(episode: Episode, state: dict) -> str:
    """The Alt+Tab popup: one miniature per window."""
    titles = {"code": "index.php - Visual Studio Code", "terminal": f"Git Bash · /c/dev/php/{episode.number}"}
    windows = []
    for kind in state["windows"]:
        marked = " selected" if kind == state["selected"] else ""
        widths = (35, 70, 55, 80, 30) if kind == "code" else (60, 25, 45)
        bars = "".join(f'<i style="width:{width}%"></i>' for width in widths)
        background = "#12151c" if kind == "code" else "#000000"
        windows.append(f'<div class="win{marked}" data-window="{kind}"><div class="name">{_e(titles[kind])}</div>'
                       f'<div class="thumb" style="background:{background}">{bars}</div></div>')
    return f'<div class="switcher">{"".join(windows)}</div>'


def render_scene(episode: Episode, step: ResolvedStep, fonts_url: str) -> str:
    left = _left_tutorials(episode, step.left) if step.left["type"] == "tutorials" else _left_files(step.left)
    if step.middle["type"] == "code":
        middle = _band("middle", _middle_code(episode, step.middle))
    else:
        middle = _band("middle", _middle_terminal(episode, step.middle), "terminal")
    if step.right["type"] == "doc":
        right = _band("right", _right_doc(step.right))
    elif step.right["type"] == "video":
        right = _band("right", _right_video(episode, step.right))
    else:
        right = _band("right", _right_web(step.right), "web")
    return (
        '<!doctype html>\n<html lang="fr"><head><meta charset="utf-8">'
        f"<title>{_e(episode.title)}</title><style>\n{_fonts_css(fonts_url)}{CSS}</style></head>"
        f'<body><div class="stage">{_band("left", left)}{middle}{right}</div>'
        f'{_switcher(episode, step.middle["switcher"]) if step.middle.get("switcher") else ""}{GEOMETRY_SCRIPT}</body></html>\n'
    )

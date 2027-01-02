# Script style of the "Apprendre PHP" tutorials

How Pierre writes the narration of a tutorial. It was learned from the finished episode 8 (`episodes/8-conditions`) and from the remarks made while building it. Anyone (or any agent) writing a new script should follow it, so that all episodes sound like the same person. When Pierre corrects a script, add the lesson here.

## Voice and register

- **Language**: French, spoken, friendly and simple. The word is "tuto", not "didacticiel". The narrator is Pierre, who talks to "vous" in the greeting ("à toutes et à tous", "je vous dis à la prochaine") and otherwise mostly says "on" and "je".
- **First person, present tense, while doing it**: the narration says what Pierre does as it appears on screen. "J'ouvre un éditeur de code", "je crée un fichier index.php", "je change l'âge pour 15", "j'ajoute un else". Never "il faut", never a lecture detached from the screen.
- **"Moi ce que je veux faire"**: each new piece of code starts from a goal that Pierre wants to reach, then the code is the answer. "Ce que je veux, c'est afficher un message différent si la personne est majeure ou non."
- **Light connectors** that give the spoken rhythm: "Moi ce que je veux faire c'est…", "Pour l'exemple…", "Ensuite…", "Maintenant…", "Du coup…", "Et en fait…", "Par exemple…", "Ce qui fait que…", "C'est pour ça que…", "On peut aussi…", "Attention :".
- **Short sentences**, one idea each. Two clauses at most, joined by a comma or "et". No long subordinate chains, no written-style words ("néanmoins", "ainsi", "afin de").
- **No jokes, no hype, no filler**. Calm, clear, a little informal. No "super", "incroyable", no questions to the audience.
- **Keywords are explained once, in French**, when they first appear: `un "else", qui veut dire "sinon"`. The keyword itself stays in English, in quotes.

## Structure of an episode

Episode 8 (20 steps) shows the pattern. Keep the same order.

1. **Greeting** (always the same): "Et salut à toutes et à tous, c'est Pierre ! Et aujourd'hui on se retrouve pour un tutoriel sur <le sujet>." Then straight to the code: open the editor, create `index.php`.
2. **A tiny, concrete example with a goal**: one variable, one value (`$age = 20`). The motivation comes before the syntax.
3. **The simplest form of the concept**, built live: the keyword, then what goes in the parentheses, then the braces and what runs inside.
4. **Run it**: a separate step with the console. "Si j'exécute, on voit bien le message."
5. **Change the input and run again**, including the case where nothing happens: "Et si j'exécute, il ne se passe rien." Showing the "nothing" case is deliberate: it creates the need for the next feature.
6. **Add the next piece** because of what was just seen ("Du coup j'ajoute un else…"), then run again ("Si j'exécute à nouveau, on voit bien le message…").
7. **Chain / extend** (`elseif`), with one concrete example, then **how it works inside**: "PHP teste les conditions dans l'ordre, et il s'arrête à la première qui est vraie."
8. **Reference part**: the operators, listed one per line, each with its symbol described in words (see below).
9. **Pitfalls**, introduced with "Attention :" (a single `=` assigns, it does not compare), each followed by a short example that shows the difference.
10. **Recommendation** in one sentence: "C'est pour ça qu'on recommande d'utiliser "===" le plus souvent possible."
11. **A deeper insight** that ties things together ("une comparaison, c'est juste une valeur qui est soit true, soit false"), proved on screen with a `var_dump`.
12. **Outro** (always the same shape): a remark on what the example simplified, an optional pointer to another tutorial, then "C'était Pierre, merci d'avoir regardé ce tuto, et je vous dis à la prochaine !"

Rules of the progression:

- One idea per step. A step is one screen and one or two narration lines.
- Code is built from nothing, never shown finished. Each step adds one small thing.
- Every piece of code is run before moving on. The result of a run is its own step.
- Always show the failing or empty case next to the working one.
- Concepts come after the code that needs them, never before.

## Writing for the screen

- **Narration and screen go together.** A line says what is being typed or shown at that moment. Use `type_line` when a command is typed during the first line and its result is described by the following ones (`["Si j'exécute,", "on voit bien le message."]`, `type_line: 1`).
- **Describe the result, don't read the output.** "on voit bien le message", "il ne se passe rien", `on voit bien "bool(true)".`
- **Code and values said aloud are in double quotes** in the script: `je crée une variable "$age" et je lui mets 20`, `la condition : "$age >= 18"`. The renderer turns them into speech (see below).
- **Say the code the way you would say it to a friend**, not character by character. The braces are "des accolades", the parentheses "entre parenthèses". Do not dictate every line.
- **Messages printed by the program** are quoted too, and are the same in the code and in the narration (`"Tu es mineur"`).
- **The mouse** follows what is said: set a `pointer` on the line where the narration speaks about an element (the table of operators, the heading `===`).
- **In a list shown in a table, the mouse follows item by item.** One narration line per row, and a `pointer` on `row-<n>` for each line, so the mouse goes down as the next item starts.
- **A screen that is said before it changes**: keep the editor on screen while the code is being said, move to the console on the line that talks about the result ("on voit bien…").

## Writing for the voice

The voice is a cloned voice; the text is what it reads, so write it to be spoken.

- **Symbols are spoken in words, so describe them.** `>`, `<`, `>=`, `<=` are never read as symbols in the explanation: "plus grand que, via le chevron fermant", "plus petit ou égal, via le chevron ouvrant suivi d'un égal". Each operator gets its meaning **and** the way to write it. `==` and `!=` may be written in quotes in the narration (they are read "double égal" and "point d'exclamation égal").
- **Pause between a name and how it is written.** Put a comma after each operator's name, before its description: "plus grand que, via le chevron fermant,", never "plus grand que via le chevron fermant,".
- **One item per line in a list.** A line that ends with a comma gives a pause of 0.3 s in the video, so the list is spoken with its pauses on the commas: put each operator on its own line.
- **Do not end a line on a lone English keyword.** After a single keyword (`if`, `true`) the voice model tends to add babble or a stray syllable. Put the keyword inside a sentence, followed by words.
- **No article before a line that starts with code** ("la condition est vraie : echo", not "…vraie : un echo").
- **English keywords** (`if`, `else`, `elseif`, `true`, `false`, `echo`, `var_dump`, `bool`, `return`, `function`, `foreach`, `for`, `while`, `array`, `count`) are read by an English voice, at the right place in the sentence. Say `var_dump` as "var dump".
- **File names** are spoken as they are written (`index.php`), so write them once, plainly.
- **Numbers and punctuation**: write what is said ("18", "15"); keep the commas where Pierre would breathe, and the colon before a code sample.
- **Translations** (`en` and others) follow the same lines one for one; code symbols are written in words in the languages the renderer does not spell out.

## Another video is mentioned

- **Every time another video is mentioned, its thumbnail and title are on screen** while the sentence is said: give that sentence its own step, with `"right": {"type": "video", "episode": 4}`. A description that links a video never shown is refused.
- Titles and thumbnails are in `assets/videos/` (`videos.json` and one 16:9 JPEG per video). Copy the title exactly. For a video that is not there, ask the owner for its title and thumbnail: never invent them.

## Documentation pages

- **Every php.net page shown on screen is linked towards the end of each description**: put `{docs}` in the seven descriptions, before the hashtags. It is replaced by the links of the episode, each once, in order. An episode that shows a page without it is refused.
- **Show only pages that exist**, with their real address: the address on screen becomes a public link. Check a new one before using it.

## What the voice reads wrongly

Write normally (`h1`, `HTML`, `15h30`, `petit m`): the screen and the subtitles keep it, and `tuto_renderer/speech.py` spells it out for the French voice ("hache un", "ache té emme elle", "15 heures 30", "petit emme"). When a voice mispronounces something else, add its spelling there, with a test, rather than twisting the script.

## Reusing audio

Every new voice must be generated, listened to and approved, so an earlier one is reused whenever possible. The order matters:

1. **Write the script first, for itself.** Never change a sentence of a new episode so that it matches audio of an earlier one.
2. **Once the script is finished, look at what can be reused**: `EPISODE=<name> LANGUAGES=en python -m tuto_renderer reuse`.
3. **When the text happens to be exactly the same, it is reused**: the voice cache does it by itself (same voice, language and spoken text, punctuation included). A sentence that is only close is a new voice, and stays as written.
4. **A French line identical to an earlier one takes the same translation**, word for word, so that the other tracks are reused too. The command reports the ones that differ.

## Standalone and links to other episodes

- **Each tutorial on a basic building block of the language is standalone.** It must be fully understandable without watching any other episode, and it does not rely on "as we saw in the previous episode".
- **Another episode is mentioned only sometimes**, when it is relevant and adds value, to push the viewer to watch it later: typically in the outro, as an extension of the example ("on peut aussi le demander à l'utilisateur dans la console. J'ai posté un tutoriel à ce sujet, le lien est disponible dans la description.").
- The link itself lives in the YouTube description as the placeholder `lien-episode-[number]`; never invent a URL. If the number of the episode to link is not known, ask for it.
- Never put a link or a spoken reference in the first steps: the viewer comes for the topic.

## Lessons from episode 9

- **The port is always 8083**, in every tutorial (`php -S localhost:8083`). It is explained like a TV channel one tunes in to, and the viewer is advised to use the same one to begin with.
- **Say in full what a technical name is**: "une balise h1, qui est une balise HTML représentant le titre principal d'une page web", not "qui veut dire un gros titre".
- **PHP runs code, not a file name**: "PHP a exécuté le code contenu dans le fichier index.php".
- **The word is "tutoriel"** (or "tuto"), never "tutorial".
- **A concept used but not explained** (string interpolation) can point to its tutorial right after it is used: "j'ai déjà posté un tutoriel à ce sujet, le lien est dans la description.". An episode can then have two links: this one and the outro's.

## Titles

- Title: the subject, in plain words, followed by the keywords in parentheses: "Les conditions en PHP (if, else, elseif)".
- The file name on screen (`title_file`) is short and starts with "^ " (for example `^ Les conditions.txt`).

## Checklist before delivering a script

- [ ] Greeting and outro are the standard ones, with the right topic.
- [ ] Starts from a goal, with the smallest possible example.
- [ ] Every step is one idea and one or two short lines; narration says what appears on screen.
- [ ] Every code step is followed by its run step, and the "nothing / wrong" case is shown when it teaches something.
- [ ] Each keyword is explained in French once; each symbol is described in words.
- [ ] Lists are one item per line, with the commas at the end of the lines.
- [ ] No line ends on a lone English keyword.
- [ ] Pitfalls start with "Attention :" and come with an example; one clear recommendation follows.
- [ ] The episode is understandable alone; any link to another episode is optional, late, and uses the `lien-episode-[number]` placeholder.
- [ ] The script is finished, then `python -m tuto_renderer reuse` was run: no translation is reported as different, and no sentence was rewritten to match old audio.
- [ ] Every mention of another video has its card on screen.
- [ ] Every documentation address is a real page, and each description has `{docs}`.
- [ ] `python -m tuto_renderer validate` passes, and the pointer targets exist.

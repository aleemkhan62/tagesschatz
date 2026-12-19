# Deine Zeitung — personal German news in your own Anki vocabulary

## What this is
A daily "morning paper": 2–3 short German articles about **today's real news**, written so
that ~95–98% of the words are ones the learner already knows (from their Anki deck), with
today's **due Anki words** deliberately woven in. Purpose: give Anki words real context so
they stick, and eventually run an n=1 experiment on whether contextual exposure improves
Anki retention.

The learner: AI PhD student, German ~A2/early B1, reading > speaking, ~5k-word Anki deck.

## Decisions
- Python 3.11+, managed entirely with **uv** (see "Environment").
- Package/CLI name: use the repo's name; `zeitung` below is a placeholder.
- German first, but **built so other target languages (e.g. Spanish) can be added later** —
  see "Language support". Don't build a second language yet.
- Anki: read a **copy** of `collection.anki2` (no AnkiConnect for now).
- LLM: **no API key.** The learner uses Claude Code with their subscription, so the
  pipeline calls the local `claude` CLI in non-interactive mode (see "LLM backend" below).
  Default model `opus`; model name lives in config, not code.
- Output: a static HTML page per day (`out/YYYY-MM-DD.html`), opened after generation.
- Topics: German domestic news, world news, culture / sport / lighter stories.
  (Not tech — the learner gets enough of that at work.) Configurable.

## LLM backend: `claude -p`
`src/zeitung/llm.py` wraps one function, `complete(prompt, schema=None) -> dict | str`,
that shells out to the Claude Code CLI:

```
claude -p --model opus --output-format json [--json-schema '<schema>']   # prompt on stdin
```

- Parse stdout as JSON; the text is in `result`, schema output in `structured_output`
  (check it exists — it's absent if the run failed). Non-zero exit = failure; retry once.
- **Do not use `--bare`**: bare mode ignores the subscription login and requires an API key.
- Without `--bare`, `claude -p` loads `CLAUDE.md` from its working directory. Run the
  subprocess with `cwd` set to an empty temp dir so this dev file doesn't leak into the
  article-writing context.
- Generation needs no tools: put everything (facts, word lists, instructions) in the prompt
  via stdin, and don't grant any tool permissions.
- Use `--json-schema` for articles: `{title, body, questions[], glosses{lemma: english}}`.
- Every call counts against the subscription's usage limits; the verify loop is capped at
  3 rounds per article, and the CLI flag for model choice makes it easy to drop to
  `sonnet` if limits bite.
- Keep a `FakeLLM` backend (canned responses) for tests, and the interface small enough that
  an API backend can be added later without touching the pipeline.
- Check `claude --help` / the docs (code.claude.com/docs/en/headless) for flag changes
  before relying on them.

The pipeline (Anki reading, lemmatizing, news fetching, coverage, rendering) stays plain
Python; only steps 4–5 call the LLM. That keeps the verify loop deterministic and lets the
whole thing run unattended from cron/launchd. Optional later: a `/zeitung` Claude Code
slash command that just runs `zeitung today` for interactive use.

## Environment (uv)
- Use `uv` for everything: `uv init --package`, `uv add <dep>`, `uv add --dev pytest ruff`,
  `uv run <cmd>`, `uv sync`. No `pip install`, no `requirements.txt`, no manual venvs.
- Commit `pyproject.toml`, `uv.lock` and `.python-version`; gitignore `.venv/`.
- Expose the CLI as a `[project.scripts]` entry so it runs as `uv run zeitung today`.
- spaCy language models: `python -m spacy download` calls pip, which isn't in a uv venv.
  Add the model wheel as a direct URL dependency instead (the matching release on
  github.com/explosion/spacy-models, version aligned with the installed spaCy), so it's
  pinned in `uv.lock` and installed by `uv sync`.
- Tests: `uv run pytest`. Lint/format: `uv run ruff check` / `uv run ruff format`.

## Language support
Goal: adding Spanish later should mean **one new file plus config**, not edits across the
pipeline. Goal is *not* a plugin framework — keep it to one dataclass and plain functions.

`src/zeitung/languages/` holds:
- `base.py` — a `Language` dataclass with the few things that differ per language, and
  default no-op implementations:
  - `code`, `name` (e.g. `"de"`, `"German"`)
  - `spacy_model` (e.g. `"de_core_news_md"`)
  - `normalize_card_entry(text) -> str` — turn an Anki field into a lemma
    (German: strip der/die/das, plural notes like ", -e"; Spanish later: el/la/los/las)
  - `lemma_keys(lemma) -> set[str]` — forms of a deck lemma to match in text (German:
    spaCy lemmatizes adjectives to an -er form, "viele" → *vieler*, while the deck says *viel*)
  - `hyphen_part_forms(part) -> set[str]` — forms of one part of a hyphenated word
    (German: easy-language news writes "Regierungs-Chef"; strip the linking -s)
  - `merge_tokens(doc)` — language-specific token fixes before lemma lookup
    (German: rejoin separable verbs via the `svp` dependency; default: no-op)
  - `function_words: set[str]` — always counted as known
  - `feeds: dict[topic, list[url]]` — default news sources per topic
  - `level_notes: dict[cefr_level, str]` — grammar to use/avoid at each level, inserted
    into the prompt (German B1: Perfekt over Präteritum except sein/haben/modals, avoid
    Konjunktiv I and heavy Passiv)
  - `ui: dict[str, str]`, `long_date(date)` — reader-page labels and masthead date
- `de.py` — the only German implementation.
- `__init__.py` — a plain dict registry `{"de": GERMAN}`; config chooses with
  `language = "de"`.

Rules:
- **No German-specific strings or logic outside `languages/de.py`** (and test fixtures).
  Prompts are templates filled with `{language_name}`, `{level_notes}` etc.
- Everything else — Anki reading, coverage math, the generate/verify loop, rendering,
  exposure logging — is language-agnostic and shouldn't import from `de.py`.
- Don't write `es.py` or any abstraction for a hypothetical language. When Spanish actually
  comes, add it then; if it needs a new hook, add the hook then.

## Pipeline
1. **Learner state** (`anki.py`) — read a *copy* of the Anki collection, never the live file.
   Bucket each word: `known` (review card, ivl ≥ 21), `young` (review, ivl < 21, or
   learning), `due` (due today/tomorrow), `new` (not yet introduced — treat as unknown).
2. **Lemmatize** (`lemma.py`, language-agnostic, uses the `Language` hooks) — spaCy model
   from the language profile (German: `de_core_news_md`; try `_lg` if accuracy is poor).
   Anki entries go through `normalize_card_entry` ("der Hund" → Hund); generated text goes
   through `merge_tokens` (German: "ruft … an" → anrufen).
3. **News** (`news.py`) — fetch the language profile's RSS feeds (German: e.g. Tagesschau,
   DW, Deutschlandfunk Nachrichtenleicht — verify current feed URLs), filter by topic,
   pick 2–3.
4. **Generate** (`generate.py`) — one article per 8 due words (3–6 articles a day,
   configurable); prompt Claude with: the story facts, 8 target words
   from `anki.pick_targets` (overdue reviews first, most overdue first; then today's new
   cards; then reviews due today; ties by frequency rank), the full known-lemma list as allowed vocabulary, level guidance (B1: present,
   Perfekt, simple Nebensätze; avoid Konjunktiv I, Passiv-heavy news style), 150–250 words.
5. **Verify & rewrite** (`coverage.py`) — lemmatize the output; coverage =
   known tokens / content tokens (exclude punctuation, numbers, proper nouns; count a
   whitelist of function words as known). If coverage < 0.95 or targets are missing, send a
   targeted revision request listing the offending lemmas and missing targets. Max 3 rounds.
   Remaining unknowns get glossed.
6. **Render** (`render.py`, Jinja2) — target words highlighted with the Anki back as
   tooltip, unknowns glossed, 2–3 comprehension questions per article, link to the source,
   per-article coverage stat in a footer.
7. **Log exposures** (`log.py`) — append JSONL: date, lemma, Anki card id, article id,
   experiment arm. This is the data for the later experiment.

## Anki details (gotchas)
- Collection path: macOS `~/Library/Application Support/Anki2/<Profile>/collection.anki2`;
  Linux `~/.local/share/Anki2/<Profile>/`; Windows `%APPDATA%\Anki2\<Profile>\`.
- Copy safely with the sqlite backup API from a read-only connection
  (`sqlite3.connect("file:...?mode=ro", uri=True).backup(dst)`), so WAL contents are included.
- Anki uses a custom `unicase` collation; register one
  (`conn.create_collation("unicase", lambda a, b: (a.lower() > b.lower()) - (a.lower() < b.lower()))`)
  or queries touching deck/notetype names fail.
- `notes.flds` holds fields joined by `\x1f`; field names come from the `fields` table
  (per notetype). Fields may contain HTML and audio tags (`[sound:...]`) — strip them.
  Which field is the German word must be configurable — **inspect the user's notetype first**.
- `cards.type`: 0 new, 1 learning, 2 review, 3 relearning. `cards.queue` < 0 means
  suspended/buried. `cards.ivl` = interval in days. Review `due` = days since `col.crt`.
  With FSRS enabled, `cards.data` is JSON with memory state (`s` stability, `d` difficulty).
- `revlog` has every review (useful later for the experiment and the "why do I forget
  allerdings" analysis).

## Milestones
- **v0** — Anki reader + lemmatizer + coverage scorer. CLI:
  `zeitung coverage <url-or-textfile>` → "You know 91.3% of this text; unknown: …".
  Acceptance: sensible bucket counts for the real deck; coverage of a Nachrichtenleicht
  article noticeably higher than a regular Tagesschau article.
- **v1** — news → generate → verify loop, markdown output. `zeitung today`.
- **v2** — HTML reader with highlights, glosses, questions. Static, self-contained pages
  (`out/YYYY-MM-DD.html` + `index.html`), re-renderable from `out/YYYY-MM-DD.json`; meant
  to be hostable on GitHub Pages later.
- **v3** — TTS audio, randomized treatment/control split of the deck (fixed seed, stored),
  daily schedule (launchd/cron). *Done early:* `tagesschatz schedule install` (launchd,
  `today --if-changed`: only when the deck has new reviews since the last paper).

## Layout
```
pyproject.toml  uv.lock  .python-version
config.example.toml        # language, level, anki profile/deck/field names, topics, model, thresholds
src/zeitung/{anki,lemma,news,llm,generate,coverage,render,log,cli}.py
src/zeitung/languages/{__init__,base,de}.py
src/zeitung/prompts/       # plain-text prompt templates, language-neutral
src/zeitung/templates/   # Jinja2: day.html.j2, index.html.j2, _style.css.j2
tests/
data/  out/                # gitignored
```

## Rules
- Never write to the live Anki collection. (Tagging notes later goes through AnkiConnect.)
- uv only — if a doc or tutorial says `pip install`, translate it to `uv add`.
- German specifics live in `languages/de.py`; don't over-engineer for languages that don't
  exist yet.
- No API keys anywhere in the repo; the LLM goes through the local `claude` CLI.
- `data/`, `out/`, `.env`, and any collection copy are gitignored — the deck and review
  history are personal data.
- Keep prompts in `src/zeitung/prompts/` as plain text files so they're easy to iterate on.
- Unit-test the lemma normalization and coverage math with small fixtures; they're the
  parts most likely to be subtly wrong.

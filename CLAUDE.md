# Tagesschatz

A daily newspaper generated from today's news, constrained to the learner's own Anki
vocabulary and weaving in recently missed / due target words. Ships with German (`de`) and
Spanish (`es`), and is structured so additional target languages can be added in a single
module.

## Environment (uv)
- Python 3.12+, managed exclusively with **uv** (`uv sync`, `uv add`, `uv run`).
- Commit `pyproject.toml`, `uv.lock`, and `.python-version`; gitignore `.venv/`.
- spaCy models are pinned as direct wheel URLs under `[tool.uv.sources]` so `uv sync`
  installs them without `pip`.
- Verify changes with:
  ```sh
  uv run pytest
  uv run ruff check
  uv run ruff format --check
  ```

## Architecture

```
src/tagesschatz/
  anki.py        # read-only SQLite backup of collection.anki2, card bucketing, lapse-aware target selection
  lemma.py       # spaCy wrapper delegating token merging to the active Language
  coverage.py    # lexical coverage scorer (content tokens, function words, hyphen parts)
  news.py        # RSS fetching, live-ticker filtering, Trafilatura full-text fallback
  llm.py         # LLM Protocol + GeminiAPI (default) + ClaudeCLI (`claude -p`) + FakeLLM
  generate.py    # generate -> lemmatize/verify -> targeted revise loop (up to max_rounds)
  render.py      # Jinja2 static HTML + JSON archival + re-rendering
  log.py         # JSONL target-word exposure logging
  sync.py        # optional macOS Anki sync (AnkiConnect or background open/close)
  schedule.py    # optional macOS launchd daily job
  publish.py     # optional push of out/*.html to a static-hosting git repo
  state.py       # last-review watermark for `today --if-changed`
  config.py      # config.toml loader and bounds validation
  cli.py         # CLI entry point (`tagesschatz`)
  languages/     # Language dataclass (`base.py`), profiles (`de.py`, `es.py`), registry (`__init__.py`)
  prompts/       # language-neutral plain-text prompt templates (`article.txt`, `revise.txt`)
  templates/     # zero-JS Jinja2 HTML/CSS templates
```

## Design invariants
- **Never write to the live Anki collection.** Always open read-only and copy via SQLite's
  backup API (`anki.copy_collection`), registering Anki's `unicase` collation on the copy.
- **Keep language specifics inside `languages/<code>.py`.** Core modules (`anki`, `lemma`,
  `coverage`, `generate`, `render`, `prompts/`) stay language-agnostic and operate through
  the `Language` dataclass. Don't add hooks for hypothetical languages before implementing
  them.
- **Deterministic verification.** Only article drafting and revision call the LLM; Anki
  parsing, lemmatization, coverage scoring, and rendering stay plain Python.
- **LLM backends (`llm.py`).** `GeminiAPI` (default, `gemini-4-hydrogen`, `thinking_level = "low"`) calls the Gemini
  Developer REST API over stdlib `urllib` with `responseJsonSchema`, reading
  `GEMINI_API_KEY` or `~/.config/tagesschatz/gemini-key`. `ClaudeCLI` (`claude -p`) runs
  without `--bare` (to use subscription auth), with `--tools ""`,
  `--no-session-persistence`, and an empty temp `cwd` so this file never leaks into
  article generation prompts. Keep the `LLM` Protocol minimal so other backends can be
  plugged in without touching the pipeline.
- **Personal data stays out of git.** `data/`, `out/`, `config.toml`, `.env`, and
  `*.anki2` are gitignored.
- **Unit-test Anki bucketing, lemma normalization, coverage math, and generation loops**
  using synthetic SQLite fixtures and `FakeLLM` without touching the user's home directory
  or network.

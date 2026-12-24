# Tagesschatz

A daily personal newspaper written in **your own Anki vocabulary**.

Tagesschatz reads your Anki deck, pulls today's news, and rewrites 3–6 short articles so that **~95%+ of the words are ones you already know** — while weaving in the cards you recently missed or have due soon, so you encounter them in real context before your next review.

It ships with **German (`de`)** and **Spanish (`es`)** out of the box (the name blends *Tagesschau* and *Wortschatz*), and the pipeline is language-agnostic so you can adapt it to any language with an Anki deck by adding a single [language profile](src/tagesschatz/languages/base.py).

<p align="center">
  <img src="docs/screenshot.png" alt="Example Tagesschatz article showing highlighted Anki target words, tooltip definition, glossary, and coverage stat" width="540">
</p>

## Why & how it works

Graded readers are usually fixed to generic CEFR word lists, while real news jumps straight into unfamiliar vocabulary. At the same time, asking an LLM once to "only use these 3,000 words and include these 8 targets" rarely holds up on the first draft.

Tagesschatz checks every draft against your Anki vocabulary and iterates until it hits your word-coverage target:

```mermaid
flowchart LR
    A[Anki collection.anki2<br/>read-only backup] --> B[Target selection<br/>recent lapses & due cards]
    C[RSS feeds +<br/>Trafilatura full text] --> D[LLM draft<br/>JSON schema]
    B --> D
    D --> E[spaCy lemmatizer &<br/>coverage verifier]
    E -- "< 95% known or<br/>missing targets" --> D
    E -- "verified (≤ 3 rounds)" --> F[Zero-JS static HTML<br/>+ JSON + exposures.jsonl]
```

- **Read-only Anki state & lapse-aware targeting:** Opens `collection.anki2` read-only via SQLite's backup API (including WAL contents) and never writes to your live collection. Reads `revlog` to prioritize cards you recently hit *Again* on that are due within the next couple of days, then falls back to overdue reviews, reviews due today, and finally today's new cards.
- **Check-and-revise loop:** Every draft is lemmatized with spaCy (handling language-specific quirks such as German separable verbs like *rufe … an → anrufen* and hyphenated compounds), scored for the share of words you already know (ignoring proper nouns, numbers, punctuation, and function words), and checked to make sure every target word appears. If coverage is below threshold or any target is missing, the model gets the exact unknown words and missing targets and revises the draft (up to `max_rounds`, keeping the best version).
- **Zero-JS static reader:** Generates self-contained HTML/CSS pages (`out/YYYY-MM-DD.html` + `out/index.html`) with light/dark mode, yellow highlights for today's Anki words, dotted underlines for glossed words, hover/tap tooltips, and collapsible comprehension questions. Saves raw JSON alongside each page so template tweaks can be re-rendered without new LLM calls.
- **Exposure logging:** Appends each verified target-word appearance (`date`, `lemma`, `card_id`, `article_id`) to `data/exposures.jsonl` so you can analyze retention against Anki's `revlog` later.

## Quickstart

### Requirements
- [uv](https://docs.astral.sh/uv/) (installs Python 3.12+, dependencies, and the spaCy model automatically)
- [Anki](https://apps.ankiweb.net/) (2.1.28+ / v3 schema) with a vocabulary deck
- A **Gemini API key** from [Google AI Studio](https://aistudio.google.com/) — the default model (`gemini-4-hydrogen`) as well as Flash and Gemma models include free-tier usage (no credit card required, subject to daily rate limits) — *or* the [Claude Code](https://claude.com/claude-code) CLI (`provider = "claude-cli"`)

### Setup

```sh
uv sync                              # installs Python, dependencies, and the spaCy models (de, es)
cp config.example.toml config.toml   # edit: language, Anki profile, deck, field names, model, topics
```

Provide your Gemini API key using **either** method (Tagesschatz checks both, preferring the environment variable):

```sh
# Option 1: environment variable
export GEMINI_API_KEY="your-key-here"

# Option 2: key file outside the repo (recommended for scheduled launchd runs)
mkdir -p ~/.config/tagesschatz
printf '%s\n' "your-key-here" > ~/.config/tagesschatz/gemini-key
chmod 600 ~/.config/tagesschatz/gemini-key
```

You can pick any Gemini model available on your key under `[llm]` in `config.toml` (defaults to `gemini-4-hydrogen` with `thinking_level = "low"`), or set `provider = "claude-cli"` to use the local `claude` CLI instead.

### Usage

**Inspect your deck and today's target words**

```sh
uv run tagesschatz deck
```

```text
English-Deutsch (Sorted by Frequency): 5009 cards

  studied       2886   (2266 with interval ≥ 21 days)
  missed soon     18   (11 review lapses from yesterday/today, due ≤ +2d)
  due today       42   (reviews and learning steps)
  new today       20
  not started   2103

Today's target words (24, 3 articles):
  vermeintlich         supposed                           missed yesterday, due today
  Voraussetzung        condition, requirement             missed yesterday, due tomorrow
  hinausgehen          to go out, exceed                  missed 2d ago, due today
  ...
```

**Generate today's newspaper**

```sh
uv run tagesschatz today --open                                    # writes out/YYYY-MM-DD.html and opens it
uv run tagesschatz today --articles 2 --model gemini-3.8-flash     # override article count or Gemini model
uv run tagesschatz today --provider claude-cli --model sonnet      # switch provider on the fly
```

**Re-render pages after editing templates (no LLM calls)**

```sh
uv run tagesschatz render --open
```

**Score how much of any article you already know**

```sh
uv run tagesschatz coverage https://www.nachrichtenleicht.de/...   # URL
uv run tagesschatz coverage article.txt                            # local file
pbpaste | uv run tagesschatz coverage -                            # stdin
```

```text
You know 90.6% of this text (308/340 words, ignoring names and numbers).

In your deck, not studied yet: vorgänger, israelisch, demonstrieren, ...
Not in your deck: Palästinenser ×4, palästinensisch ×2, hungern ×2, ...
Today's Anki words in this text (60): abhängig, anderer, angreifen, ...
```

## Adapting to another language or LLM

### Adding a target language

Everything in the core pipeline (`anki`, `lemma`, `coverage`, `generate`, `render`, `prompts/`) is language-agnostic. All language-specific rules live in a single `Language` dataclass ([`languages/base.py`](src/tagesschatz/languages/base.py)), with German ([`languages/de.py`](src/tagesschatz/languages/de.py)) and Spanish ([`languages/es.py`](src/tagesschatz/languages/es.py)) built in.

To add another language (e.g., French, Italian, Portuguese):
1. Add the matching spaCy model wheel to `pyproject.toml` under `[tool.uv.sources]`.
2. Create `src/tagesschatz/languages/<code>.py` defining a `Language` instance:
   - `normalize_card_entry` — strip articles/notes from your deck's card format (e.g. `"el perro, -s" → "perro"`)
   - `lemma_keys` / `hyphen_part_forms` / `merge_tokens` — optional morphology hooks
   - `function_words` — closed-class words always counted as known
   - `feeds` — default RSS feeds per topic (you can also configure feeds in any language under `[feeds]` in `config.toml`; stories are rewritten into your target language)
   - `level_notes` — CEFR grammar guidance injected into prompts
   - `ui` / `long_date` — reader page labels and masthead date format
3. Register it in [`languages/__init__.py`](src/tagesschatz/languages/__init__.py) and set `language = "<code>"` in `config.toml`.

### Using a different LLM backend

The generator only depends on a one-method `LLM` protocol in [`src/tagesschatz/llm.py`](src/tagesschatz/llm.py):

```python
class LLM(Protocol):
    def complete(self, prompt: str, schema: dict | None = None) -> dict | str: ...
```

Two backends are built in and selectable via `[llm].provider` in `config.toml` (or `--provider` on the CLI):
- **`gemini` (default):** calls the Gemini Developer REST API with stdlib `urllib` (zero extra dependencies) and native JSON-schema structured output (`responseJsonSchema`). Reads `GEMINI_API_KEY` or `~/.config/tagesschatz/gemini-key`.
- **`claude-cli`:** shells out to `claude -p` with `--tools ""`, `--json-schema`, and an empty temp `cwd` so repository files never leak into article prompts (uses your Claude Code subscription, no API key needed).

Adding another API client or local model only requires implementing `complete()` and registering it in `make_llm()`.

## Daily automation & reading on your phone

### Scheduled daily generation (macOS)

```sh
uv run tagesschatz schedule install            # daily at 00:00; --at 06:30 for another time
uv run tagesschatz schedule status             # check launchd status and recent log lines
uv run tagesschatz schedule uninstall
```

The launchd agent runs `tagesschatz today --sync --if-changed` under `caffeinate`:
- `--sync` triggers AnkiWeb sync first (via AnkiConnect if Anki is open, or by briefly opening/closing Anki in the background if "Automatically sync on profile open/close" is enabled), so mobile reviews count.
- `--if-changed` skips generation when no new reviews have happened since the last paper (`data/state.json`).
- At midnight, it already uses the Anki day starting that morning (rollover-aware). If your Mac is asleep at the scheduled time, `launchd` runs the job on wake. Logs go to `data/daily.log`.
- Because `launchd` does not inherit shell environment variables, store credentials outside the repo for unattended runs: `~/.config/tagesschatz/gemini-key` (`chmod 600`) for Gemini, or `~/.config/tagesschatz/claude-token` (`chmod 600`, from `claude setup-token`) for `claude-cli`.

### Private mobile reader (GitHub + Cloudflare Pages & Access)

Because every page is plain static HTML, you can push `out/*.html` automatically to a private repo deployed by Cloudflare Pages, gated to your own email via Cloudflare Access (free, no custom domain needed):

<details>
<summary>Setup instructions</summary>

1. Create a private GitHub repo (e.g., `tagesschatz-papers`) and set `repo = "git@github.com:<you>/tagesschatz-papers.git"` under `[publish]` in `config.toml`.
2. Create a repo-scoped deploy key so pushes work unattended under `launchd`:
   ```sh
   ssh-keygen -t ed25519 -N "" -f ~/.config/tagesschatz/deploy_key
   ```
   Add `~/.config/tagesschatz/deploy_key.pub` under the private repo's **Settings → Deploy keys** with write access, then run `uv run tagesschatz publish` once. Subsequent `today` runs push automatically.
3. In Cloudflare: **Workers & Pages → Create → Pages → Import an existing Git repository**, select the private repo, framework *None*, no build command, output directory `/`.
4. In Cloudflare **Zero Trust → Access → Applications → Self-hosted**, protect both `<project>.pages.dev` and `*.<project>.pages.dev` with an *Allow* policy for your email (one-time PIN, long session). Add the URL to your phone's home screen.

</details>

## How coverage & target selection work

**Coverage score:** `known content tokens ÷ total content tokens`. Punctuation, numbers, symbols, and proper nouns (`PROPN`) are excluded. A token counts as known if its lemma or surface form matches a studied/due/new-today card or a function word. Matching is whole-word (e.g., *Bundesregierung* does not automatically match *Bund* + *Regierung*), except hyphenated words (*Welt-Krieg*, *Regierungs-Chef*) which count as known when every part is known.

**Target priority order:**
1. Review/relearn lapses from yesterday or today, due within `due_window_days` (default `2`)
2. Initial-learning misses from yesterday or today, due within `due_window_days`
3. Older recent lapses within `lapse_lookback_days` (default `7`)
4. Overdue reviews (most overdue first)
5. Reviews due today
6. Today's new cards (last-resort fallback)

Ties break by sooner due date, more recent misses, and optional frequency rank (`anki.rank_field`).

## Configuration

Copy [`config.example.toml`](config.example.toml) to `config.toml` (gitignored). Key settings:

| Setting | Description |
|---|---|
| `language` / `level` | Language profile code (`"de"` or `"es"`) and CEFR level (`"A2"`, `"B1"`, `"B2"`) |
| `anki.deck` | Deck name to read (subdecks are included automatically) |
| `anki.word_field` / `back_field` | Note fields for the target-language word and its meaning |
| `anki.rank_field` | Optional frequency-rank field used to break ties between targets |
| `anki.new_per_day` | Your deck's "New cards/day" setting |
| `articles.words_per_article` | Target Anki words woven into each article (default `8`) |
| `articles.min_count` / `max_count` | Articles per day, scaled by `count_basis` (default `3`–`6`) |
| `articles.count_basis` | `"lapses"` (scale with recent misses due soon, default) or `"due"` (all due words) |
| `articles.due_window_days` | Include missed cards due within this many days (default `2`) |
| `articles.lapse_lookback_days` | Days to look back in `revlog` for `"Again"` presses (default `7`) |
| `articles.topics` | News sections in order (`domestic`, `world`, `culture`, or custom `[feeds]`) |
| `[feeds]` | Custom RSS feeds per topic, in any language |
| `coverage.threshold` | Minimum share of known words before revising (default `0.95`) |
| `publish.repo` | Optional git repo to push `out/*.html` to after each run |
| `llm.provider` | `"gemini"` (default) or `"claude-cli"` |
| `llm.model` | Model ID for the chosen provider (defaults to `"gemini-4-hydrogen"` for Gemini, `"opus"` for `claude-cli`) |
| `llm.thinking_level` | Gemini reasoning budget: `"minimal"`, `"low"` (default), `"medium"`, or `"high"` |

## Development

```sh
uv run pytest              # run unit tests (uses synthetic SQLite fixtures + FakeLLM)
uv run ruff check          # lint
uv run ruff format --check # formatting check
```

Your Anki collection, review logs, generated pages, and config are personal data: `data/`, `out/`, `config.toml`, `.env`, and `*.anki2` are gitignored.

## License

[MIT](LICENSE)

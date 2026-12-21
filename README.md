# Tagesschatz

A daily German newspaper written in **your own Anki vocabulary**.

Each morning: 2–3 short articles about today's real news, written so that ~95% of the
words are ones you already know, with today's due Anki words worked in. Reading them in
context should help them stick.

> **Status: v2.** Writes the day's paper as a web page. Audio and the retention experiment
> come in v3 (see [`CLAUDE.md`](CLAUDE.md) for the plan).

## Setup

You need [uv](https://docs.astral.sh/uv/), Anki, and [Claude Code](https://claude.com/claude-code)
signed in with your subscription. Articles are written by the local `claude` CLI, so no API key
is needed (each article uses a few requests from your plan's usage).

```sh
uv sync                              # installs Python, dependencies and the German spaCy model
cp config.example.toml config.toml   # then edit: Anki profile, deck, field names
```

## Use

**Today's paper**

```sh
uv run tagesschatz today --open   # writes out/YYYY-MM-DD.html and opens it
```

The page is plain static HTML (no JavaScript, no external files), so it works offline, on a
phone, and later on GitHub Pages. `out/index.html` lists every day. Target words have a yellow
marker, and words outside your deck are dotted; hover or tap either for the meaning.

Changed the template? `uv run tagesschatz render --open` rebuilds all pages from the saved
`out/YYYY-MM-DD.json` files, without calling Claude.

It picks one fresh story each from domestic news, world news and culture/sport, then has
Claude retell each one in your words, working in today's target words. Each draft is
checked; if under 95% of its words are known, or a target word is missing, Claude gets
the list of problem words and revises it (up to 3 drafts). Target words are **bold**.

**Every night, automatically (macOS)**

```sh
uv run tagesschatz schedule install            # daily at 00:00; --at 06:30 for another time
uv run tagesschatz schedule status             # is it loaded? last log lines
uv run tagesschatz schedule uninstall
```

The job runs `tagesschatz today --sync --if-changed`. `--sync` first has the Anki app sync
with AnkiWeb, so reviews from your phone count: turn on Anki's "Automatically sync on
profile open/close", and the job opens and closes Anki if it isn't running. (If Anki is
open, it's left alone unless the AnkiConnect add-on is installed.) Then it only makes a
paper if you've reviewed the deck since the last one: no studying, no paper, no Claude
usage. It's a launchd agent, so
if the Mac is asleep at midnight it runs when it wakes up. At midnight it already uses the
words for the Anki day that starts that morning (Anki's day starts at 4 AM). Output goes to
`data/daily.log`.

Your normal Claude sign-in can expire, so for unattended runs make a long-lived token once:
run `claude setup-token`, then save just the token to `~/.config/tagesschatz/claude-token`
(`chmod 600`). It stays outside the repo.

**Reading on your phone (private site)**

The pages can be pushed to a private GitHub repo that Cloudflare Pages serves, with
Cloudflare Access letting in only your email address (free, no domain needed):

1. Create a private GitHub repo, e.g. `tagesschatz-papers`, and set
   `repo = "git@github.com:<you>/tagesschatz-papers.git"` under `[publish]`. Make a
   deploy key (`ssh-keygen -t ed25519 -N "" -f ~/.config/tagesschatz/deploy_key`) and
   add the `.pub` under the repo's **Settings → Deploy keys**, with write access.
   Run `uv run tagesschatz publish` once; after that every new paper is pushed.
2. Cloudflare: **Workers & Pages → Create → Pages → Import an existing Git repository**,
   pick only that repo, framework *None*, no build command, output directory `/`.
3. **Zero Trust → Access → Applications → Self-hosted**, covering both
   `<project>.pages.dev` and `*.<project>.pages.dev` (each deploy also gets a preview
   URL). Policy: *Allow*, *Emails* = yours; login by one-time PIN; long session.

Check it in a private window, then add it to your phone's home screen.

**What's in my deck today?**

```sh
uv run tagesschatz deck
```

```
English-Deutsch (Sorted by Frequency): 5009 cards

  studied       2886   (2266 with interval ≥ 21 days)
  due today     2308   (reviews and learning steps)
  new today       20
  not started   2103

  2292 reviews are overdue: they come first, before new words.

Today's target words (24):
  vielleicht           perhaps, maybe                     83 days overdue
  solch                such                               83 days overdue
  ...
```

Target words are picked in this order: review/relearn lapses from yesterday (or today)
due within `due_window_days` (default: today, tomorrow, or the day after), then
initial-learning misses from yesterday, then older recent lapses (within
`lapse_lookback_days`, default 7 days), then overdue reviews, then reviews due today,
and finally today's new cards as a last-resort fallback. Ties go to cards due sooner,
missed more times, and more frequent words.

**How much of this article would I understand?**

```sh
uv run tagesschatz coverage https://www.nachrichtenleicht.de/...   # a URL
uv run tagesschatz coverage article.txt                            # a file
pbpaste | uv run tagesschatz coverage -                            # stdin
```

```
You know 90.6% of this text (308/340 words, ignoring names and numbers).

In your deck, not studied yet: vorgänger, israelisch, demonstrieren, ...
Not in your deck: Palästinenser ×4, palästinensisch ×2, hungern ×2, ...
Today's Anki words in this text (60): abhängig, anderer, angreifen, ...
```

## How coverage works

1. **Copy your collection.** Anki's `collection.anki2` is opened read-only and copied to
   `data/`. Nothing is ever written to your real collection.
2. **Sort your words.** Each card in the chosen deck is *studied*, *due today*, *new today*
   (the next `new_per_day` unseen cards) or *not started*.
3. **Lemmatize the text** with spaCy, so "rufe … an" becomes *anrufen* and "Hunde" becomes
   *Hund*.
4. **Score it.** Coverage = known words ÷ all words, not counting names, numbers and
   punctuation. A word is known if you've studied it, it's due or new today, or it's a basic
   function word (*der, und, ich, …*). Matching is whole-word: *Bundesregierung*
   counts as unknown even if you know *Bund* and *Regierung*. The one exception is
   hyphenated words like *Welt-Krieg*, which count as known if every part is.

## Config

All settings are in `config.toml`. The main ones:

| Setting | What it is |
|---|---|
| `anki.deck` | Deck to read (subdecks included) |
| `anki.word_field` | Field that holds the German word, e.g. `Word` |
| `anki.back_field` | Field that holds the meaning |
| `anki.rank_field` | Optional frequency-rank field, used to break ties between target words |
| `anki.new_per_day` | Your deck's "New cards/day", to work out which new words are today's |
| `articles.words_per_article` | Anki words worked into each article (default 8) |
| `articles.min_count` / `max_count` | Articles per day: scaled by `count_basis`, between these (default 3–6) |
| `articles.count_basis` | `"lapses"` (scale with recently missed words due soon, default) or `"due"` (all due words) |
| `articles.due_window_days` | Include missed words due within this many days (default 2: today, tomorrow, day after) |
| `articles.lapse_lookback_days` | How many days back to look for missed ("Again") cards (default 7) |
| `articles.topics` | News sections, in order: `domestic`, `world`, `culture`, or your own |
| `[feeds]` | Your own topics' RSS feeds, in any language (e.g. US news, written up in German) |
| `publish.repo` | Optional git repo the pages are pushed to after each paper |
| `llm.model` | `opus` by default; `sonnet` uses less of your plan |

## Development

```sh
uv run pytest          # tests
uv run ruff check      # lint
uv run ruff format     # format
```

Your deck and review history are personal: `data/`, `out/` and `config.toml` are
gitignored.

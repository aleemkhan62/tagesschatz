# Tagesschatz

A daily German newspaper written in **your own Anki vocabulary**.

Each morning: 2–3 short articles about today's real news, written so that ~95% of the
words are ones you already know, with today's due Anki words worked in. Reading them in
context should help them stick.

> **Status: v0.** It reads your Anki deck and tells you how much of any German text you
> already know. Article generation comes in v1 (see [`CLAUDE.md`](CLAUDE.md) for the plan).

## Setup

You need [uv](https://docs.astral.sh/uv/) and Anki.

```sh
uv sync                              # installs Python, dependencies and the German spaCy model
cp config.example.toml config.toml   # then edit: Anki profile, deck, field names
```

## Use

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

Target words are picked in this order: overdue reviews (most overdue first), then
today's new cards, then reviews due today. Ties go to the more frequent word.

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

## How it works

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
| `articles.targets_per_day` | How many Anki words to work into the day's articles |

## Development

```sh
uv run pytest          # tests
uv run ruff check      # lint
uv run ruff format     # format
```

Your deck and review history are personal: `data/`, `out/` and `config.toml` are
gitignored.

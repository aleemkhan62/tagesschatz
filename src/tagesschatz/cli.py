"""Command line: `uv run tagesschatz --help`."""

from __future__ import annotations

import argparse
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path

from tagesschatz import anki, config
from tagesschatz.coverage import score
from tagesschatz.languages import get_language
from tagesschatz.lemma import Lemmatizer


def open_collection(cfg: config.Config):
    """Copy the live collection (read-only) and open the copy."""
    a = cfg.anki
    src = a.collection or anki.default_collection_path(a.profile)
    return anki.connect(anki.copy_collection(src, cfg.data_dir / "collection.anki2"))


def load_cards(
    cfg: config.Config, conn=None, now: float | None = None
) -> list[anki.Card]:
    a = cfg.anki
    own = conn is None
    conn = conn or open_collection(cfg)
    try:
        return anki.load_cards(
            conn,
            get_language(cfg.language),
            deck=a.deck,
            word_field=a.word_field,
            back_field=a.back_field,
            rank_field=a.rank_field,
            known_interval=a.known_interval,
            new_per_day=a.new_per_day,
            now=now,
            lapse_lookback_days=cfg.lapse_lookback_days,
        )
    finally:
        if own:
            conn.close()


def article_count(due: int, per_article: int, lo: int, hi: int) -> int:
    """Enough articles to fit today's due words, between lo and hi."""
    return max(lo, min(hi, -(-due // per_article)))


def day_plan(cfg: config.Config, cards, articles: int | None = None):
    """(number of articles, target cards) for today."""
    per = cfg.words_per_article
    due_window = cfg.due_window_days
    limit = cfg.max_articles if articles is None else max(0, articles)
    pool = anki.pick_targets(cards, per * limit, due_window=due_window)
    if articles is not None:
        n = articles
    elif cfg.count_basis == "lapses":
        basis = sum(1 for c in pool if anki.is_upcoming_lapse(c, due_window))
        n = article_count(basis, per, cfg.min_articles, cfg.max_articles)
    else:
        n = article_count(len(pool), per, cfg.min_articles, cfg.max_articles)
    return n, pool[: n * per]


def read_text(source: str) -> str:
    if source == "-":
        return sys.stdin.read()
    if source.startswith(("http://", "https://")):
        import trafilatura

        html = trafilatura.fetch_url(source)
        text = trafilatura.extract(html) if html else None
        if not text:
            raise SystemExit(f"Could not extract article text from {source}")
        return text
    path = Path(source)
    if not path.exists():
        raise SystemExit(f"No such file: {source}")
    return path.read_text()


def _target_reason(card: anki.Card, due_window: int) -> str:
    if anki.is_upcoming_lapse(card, due_window):
        assert card.lapsed_days_ago is not None and card.due_in is not None
        kind = "missed" if card.lapsed_review else "new miss"
        if card.lapsed_days_ago == 0:
            when = "today"
        elif card.lapsed_days_ago == 1:
            when = "yesterday"
        else:
            when = f"{card.lapsed_days_ago}d ago"
        if card.due_in < 0:
            due = f"{-card.due_in}d overdue"
        elif card.due_in == 0:
            due = "due today"
        elif card.due_in == 1:
            due = "due tomorrow"
        else:
            due = f"due in {card.due_in}d"
        return f"{kind} {when}, {due}"
    if card.overdue:
        return f"{card.overdue} days overdue"
    if card.bucket == anki.NEW_TODAY:
        return "new"
    return "due today"


def cmd_deck(cfg: config.Config, args: argparse.Namespace) -> None:
    cards = load_cards(cfg)
    counts = anki.bucket_counts(cards)
    studied = [c for c in cards if c.bucket != anki.NEW and c.bucket != anki.NEW_TODAY]
    mature = sum(c.interval >= cfg.anki.known_interval for c in studied)
    lapsed = [c for c in cards if anki.is_upcoming_lapse(c, cfg.due_window_days)]
    lapsed_recent = sum(
        1 for c in lapsed if c.lapsed_review and (c.lapsed_days_ago or 0) <= 1
    )
    print(f"{cfg.anki.deck}: {len(cards)} cards\n")
    print(
        f"  studied      {len(studied):>5}   ({mature} with interval ≥ "
        f"{cfg.anki.known_interval} days)"
    )
    print(
        f"  missed soon  {len(lapsed):>5}   ({lapsed_recent} review lapses from "
        f"yesterday/today, due ≤ +{cfg.due_window_days}d)"
    )
    print(f"  due today    {counts[anki.DUE]:>5}   (reviews and learning steps)")
    print(f"  new today    {counts[anki.NEW_TODAY]:>5}")
    print(f"  not started  {counts[anki.NEW]:>5}")

    n, targets = day_plan(cfg, cards)
    if targets:
        print(f"\nToday's target words ({len(targets)}, {n} articles):")
        for c in targets:
            why = _target_reason(c, cfg.due_window_days)
            print(f"  {c.lemma:<20} {c.back[:32]:<34} {why}")


def _top(counter, n: int) -> str:
    return ", ".join(f"{w} ×{k}" if k > 1 else w for w, k in counter.most_common(n))


def cmd_coverage(cfg: config.Config, args: argparse.Namespace) -> None:
    language = get_language(cfg.language)
    text = read_text(args.source)
    cards = load_cards(cfg)
    tokens = Lemmatizer(language).tokens(text)
    report = score(
        tokens,
        known=anki.studied_lemmas(cards, language),
        function_words=language.function_words,
        deck=anki.deck_lemmas(cards, language),
        part_forms=language.hyphen_part_forms,
    )
    print(
        f"You know {report.coverage:.1%} of this text "
        f"({report.known_tokens}/{report.content_tokens} words, "
        f"ignoring names and numbers)."
    )
    n = args.limit
    if report.in_deck_unstudied:
        print(f"\nIn your deck, not studied yet: {_top(report.in_deck_unstudied, n)}")
    if report.not_in_deck:
        print(f"\nNot in your deck: {_top(report.not_in_deck, n)}")
    today = [
        c
        for c in cards
        if anki.is_upcoming_lapse(c, cfg.due_window_days)
        or c.bucket in (anki.DUE, anki.NEW_TODAY)
    ]
    today_keys = {k for c in today for k in language.lemma_keys(c.lemma)}
    hits = sorted(w for w in report.seen if w in today_keys)
    if hits:
        shown = ", ".join(hits[:n]) + (
            f" … and {len(hits) - n} more" if len(hits) > n else ""
        )
        print(f"\nToday's Anki words in this text ({len(hits)}): {shown}")


def resolve_llm(
    cfg: config.Config, provider: str | None = None, model: str | None = None
) -> tuple[str, str]:
    """Resolve (provider, model) from CLI flags and config."""
    from tagesschatz.llm import DEFAULT_MODELS

    chosen_provider = provider or cfg.provider
    if model:
        chosen_model = model
    elif chosen_provider != cfg.provider:
        chosen_model = DEFAULT_MODELS[chosen_provider]
    else:
        chosen_model = cfg.model
    return chosen_provider, chosen_model


def cmd_today(cfg: config.Config, args: argparse.Namespace) -> None:
    from tagesschatz import news, render, state
    from tagesschatz.generate import Writer
    from tagesschatz.llm import make_llm
    from tagesschatz.log import log_exposures

    language = get_language(cfg.language)
    today = date.today()
    if args.sync:
        from tagesschatz.sync import sync

        print(f"{datetime.now():%Y-%m-%d %H:%M} {sync()}", flush=True)
    conn = open_collection(cfg)
    try:
        last_review = anki.last_review_ms(conn, cfg.anki.deck)
        if args.if_changed and not state.has_new_reviews(cfg.data_dir, last_review):
            print(
                f"{datetime.now():%Y-%m-%d %H:%M} No reviews in the deck since the "
                "last paper: skipping."
            )
            return
        # Before Anki's rollover (e.g. at midnight), use the Anki day starting today
        now = max(time.time(), anki.day_start(conn, today) + 60)
        cards = load_cards(cfg, conn, now=now)
    finally:
        conn.close()
    provider, model = resolve_llm(cfg, args.provider, args.model)
    llm = make_llm(provider, model, thinking_level=cfg.thinking_level)
    count, targets = day_plan(cfg, cards, args.articles)

    print(f"Fetching news for {count} articles …", file=sys.stderr)
    feeds = language.feeds | cfg.feeds
    unknown = [t for t in cfg.topics if t not in feeds]
    if unknown:
        raise SystemExit(
            f"Unknown topic(s) {unknown}: add feeds for them under [feeds] in the "
            f"config, or use one of {sorted(feeds)}"
        )
    picked = news.pick(news.fetch_stories(feeds, cfg.topics), cfg.topics, count)
    stories = [news.with_full_text(s) for s in picked]
    if not stories:
        raise SystemExit("No fresh stories found in the feeds.")
    # Deal the target words out round-robin, so each article gets a fair share;
    # if the feeds had fewer stories, the least urgent words wait for tomorrow
    targets = targets[: len(stories) * cfg.words_per_article]
    per_article = [targets[i :: len(stories)] for i in range(len(stories))]

    studied = [c for c in cards if c.bucket in anki.STUDIED]
    writer = Writer(
        llm,
        language,
        Lemmatizer(language),
        level=cfg.level,
        known_words=sorted({c.lemma for c in studied}, key=str.lower),
        known_keys=anki.studied_lemmas(cards, language),
        deck_keys=anki.deck_lemmas(cards, language),
        threshold=cfg.coverage_threshold,
        max_rounds=cfg.max_rounds,
    )
    for s in stories:
        print(f"Writing: {s.title}", file=sys.stderr)
    with ThreadPoolExecutor(max_workers=3) as pool:
        articles = list(pool.map(writer.write, stories, per_article))

    out = render.write_day(
        cfg.out_dir, render.page_data(today, articles, language), language
    )
    n = log_exposures(cfg.data_dir / "exposures.jsonl", today, articles)
    state.save(cfg.data_dir, last_review, today)

    for a in articles:
        miss = f", missing {len(a.missing)}" if a.missing else ""
        print(f"  {a.report.coverage:.1%} known, {a.rounds} draft(s){miss}: {a.title}")
    print(f"\nWrote {out} ({n} target-word exposures logged)")
    if cfg.publish_repo:
        print(publish_pages(cfg))
    if args.open:
        open_in_browser(out)


def open_in_browser(path: Path) -> None:
    import webbrowser

    webbrowser.open(path.resolve().as_uri())


def publish_pages(cfg: config.Config) -> str:
    from tagesschatz.publish import publish

    return publish(cfg.out_dir, cfg.publish_repo, cfg.data_dir / "publish")


def cmd_publish(cfg: config.Config, args: argparse.Namespace) -> None:
    if not cfg.publish_repo:
        raise SystemExit("Set repo under [publish] in the config first.")
    print(publish_pages(cfg))


def cmd_render(cfg: config.Config, args: argparse.Namespace) -> None:
    from tagesschatz import render

    pages = render.rerender_all(cfg.out_dir, get_language(cfg.language))
    if not pages:
        raise SystemExit(f"Nothing to render: no saved days in {cfg.out_dir}/")
    print(f"Rendered {len(pages)} day(s) and {cfg.out_dir}/index.html")
    if args.open:
        open_in_browser(max(pages))


def cmd_schedule(cfg: config.Config, args: argparse.Namespace) -> None:
    from tagesschatz import schedule

    log = (cfg.data_dir / "daily.log").resolve()
    if args.action == "install":
        schedule.install(
            Path.cwd(), args.config.resolve(), log, args.at, provider=cfg.provider
        )
    elif args.action == "uninstall":
        schedule.uninstall()
    else:
        schedule.status(log)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="tagesschatz",
        description="A daily newspaper written in your own Anki vocabulary.",
    )
    parser.add_argument(
        "--config", type=Path, default=Path("config.toml"), help="default: config.toml"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("deck", help="show how many words you know, and today's words")
    p.set_defaults(func=cmd_deck)

    p = sub.add_parser("coverage", help="how much of a text you already know")
    p.add_argument("source", help="a URL, a text file, or - for stdin")
    p.add_argument("--limit", type=int, default=40, help="unknown words to list")
    p.set_defaults(func=cmd_coverage)

    p = sub.add_parser("today", help="write today's newspaper")
    p.add_argument(
        "--articles",
        type=int,
        help="how many articles (default: enough for today's words)",
    )
    p.add_argument(
        "--provider",
        choices=["gemini", "claude-cli"],
        help="LLM provider (default: config)",
    )
    p.add_argument("--model", help="LLM model (default: config)")
    p.add_argument("--open", action="store_true", help="open the result when done")
    p.add_argument(
        "--sync",
        action="store_true",
        help="have the Anki app sync with AnkiWeb first (macOS)",
    )
    p.add_argument(
        "--if-changed",
        action="store_true",
        help="skip unless you've reviewed the deck since the last paper",
    )
    p.set_defaults(func=cmd_today)

    p = sub.add_parser("render", help="rebuild the HTML pages from saved days (no LLM)")
    p.add_argument("--open", action="store_true", help="open the newest page")
    p.set_defaults(func=cmd_render)

    p = sub.add_parser("publish", help="push the pages to the [publish] repo")
    p.set_defaults(func=cmd_publish)

    p = sub.add_parser(
        "schedule", help="make the paper automatically every day (macOS)"
    )
    p.add_argument("action", choices=["install", "uninstall", "status"])
    p.add_argument("--at", default="00:00", help="time of day, HH:MM (default 00:00)")
    p.set_defaults(func=cmd_schedule)

    args = parser.parse_args(argv)
    args.func(config.load(args.config), args)


if __name__ == "__main__":
    main()

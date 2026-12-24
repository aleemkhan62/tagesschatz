from tagesschatz.languages.base import Language, Tok
from tagesschatz.languages.de import GERMAN
from tagesschatz.languages.es import SPANISH

LANGUAGES: dict[str, Language] = {"de": GERMAN, "es": SPANISH}


def get_language(code: str) -> Language:
    try:
        return LANGUAGES[code]
    except KeyError:
        raise SystemExit(
            f"Unknown language {code!r}. Available: {', '.join(LANGUAGES)}"
        ) from None


__all__ = ["LANGUAGES", "Language", "Tok", "get_language"]

import re
from collections.abc import Iterable


def clean(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def sentences(value: str) -> list[str]:
    return [
        part.strip()
        for part in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", clean(value))
        if part.strip()
    ]


def dedupe(values: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(text for value in values if (text := clean(value))))


def trim_sections(sections: Iterable[str], tokens: int) -> str:
    return "\n".join(dedupe(sections))[: tokens * 4]


def fit_seo_text(value: str, limit: int, *, sentence: bool = False) -> str:
    """Fit existing prose at word boundaries without introducing factual content."""
    value = clean(value)
    if len(value) <= limit:
        return value
    if sentence:
        endings = list(re.finditer(r"[.!?](?:\s|$)", value[:limit]))
        if endings and endings[-1].end() >= 40:
            return value[: endings[-1].start() + 1]
    room = limit - (1 if sentence else 0)
    prefix = value[:room]
    if len(value) > room and not value[room].isspace() and " " in prefix:
        prefix = prefix.rsplit(" ", 1)[0]
    words = prefix.rstrip(" ,;:|–—-").split()
    while len(words) > 1 and words[-1].lower() in {
        "and",
        "or",
        "for",
        "with",
        "the",
        "of",
        "to",
        "a",
        "an",
        "&",
        "|",
    }:
        words.pop()
    result = " ".join(words).rstrip(" ,;:|–—-") or value[:room]
    return result + ("." if sentence and result[-1] not in ".!?" else "")

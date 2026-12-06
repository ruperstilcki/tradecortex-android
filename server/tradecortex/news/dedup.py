"""Duplicate detection for news titles (SPEC §9)."""

from __future__ import annotations

import hashlib
import re
import unicodedata

SIMILARITY = 0.6
_STOP = {
    "a", "an", "the", "to", "of", "in", "on", "for", "and", "or", "is", "are", "as", "at", "by",
    "with", "from", "its", "it", "be", "this", "that", "after", "over", "new", "says", "will",
}  # fmt: skip


def normalize(title: str) -> str:
    text = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()
    text = re.sub(r"[^a-z0-9$%. ]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def title_hash(title: str) -> str:
    return hashlib.sha256(normalize(title).encode()).hexdigest()[:32]


def tokens(title: str) -> set[str]:
    return {w.strip(".") for w in normalize(title).split() if w.strip(".") and w not in _STOP}


def similarity(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def find_duplicate(title: str, recent: list[tuple[int, str]]) -> int | None:
    """Id of the most similar recent title (Jaccard ≥ SIMILARITY), else None."""
    mine = tokens(title)
    best_id, best = None, SIMILARITY
    for news_id, other in recent:
        s = similarity(mine, tokens(other))
        if s >= best:
            best_id, best = news_id, s
    return best_id

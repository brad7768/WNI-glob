"""
Country co-occurrence: detect when two countries are mentioned in the same headline/article.

Used to build conflict arcs on the globe (e.g. Israel–Iran, Ukraine–Russia) from real news topics.
"""

from __future__ import annotations

import re
from collections import defaultdict
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .collector import Article

from .countries import COUNTRY_REGION


# Cached (code, name) sorted by name length descending so longer names match first
_name_patterns_cache: list[tuple[str, str]] = []


def _get_name_patterns() -> list[tuple[str, str]]:
    global _name_patterns_cache
    if not _name_patterns_cache:
        out = [(code, name) for code, (name, _) in COUNTRY_REGION.items() if name]
        out.sort(key=lambda x: -len(x[1]))
        _name_patterns_cache[:] = out
    return _name_patterns_cache


def get_mentioned_countries(text: str) -> set[str]:
    """
    Return set of country codes (ISO2) whose official name appears in text (whole-word match).
    """
    if not text or not text.strip():
        return set()
    text_lower = " " + text.lower().strip() + " "
    found: set[str] = set()
    for code, name in _get_name_patterns():
        if not name or code in found:
            continue
        # Whole-word phrase match (escape for regex)
        pattern = r"\b" + re.escape(name.lower()) + r"\b"
        if re.search(pattern, text_lower):
            found.add(code)
    # Also match ISO2 codes when they appear as words (e.g. "US", "UK") for common pairs
    for code, (name, _) in COUNTRY_REGION.items():
        if code in found or len(code) != 2:
            continue
        pattern = r"\b" + re.escape(code) + r"\b"
        if re.search(pattern, text_lower, re.IGNORECASE):
            found.add(code)
    return found


def compute_cooccurrence_arcs(articles: list["Article"], max_arcs: int = 25) -> list[tuple[str, str]]:
    """
    For each article, find all country codes mentioned in title+content.
    Emit pairs (code1, code2) with code1 < code2 for each pair in the same article.
    Return list of (from_code, to_code) sorted by frequency, then limited to max_arcs.
    """
    pair_counts: dict[tuple[str, str], int] = defaultdict(int)
    for a in articles:
        text = (a.title or "") + " " + (a.content or "")
        codes = get_mentioned_countries(text)
        codes = {c for c in codes if c and len(c) == 2}
        for c1 in codes:
            for c2 in codes:
                if c1 >= c2:
                    continue
                pair_counts[(c1, c2)] += 1
    # Sort by count descending, return top pairs
    sorted_pairs = sorted(pair_counts.items(), key=lambda x: -x[1])
    return [pair for pair, _ in sorted_pairs[:max_arcs]]

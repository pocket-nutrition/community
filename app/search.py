"""Accent-insensitive, ranked ingredient search.

Covers the id and, in every language, the names, plurals and aliases. Diacritics are folded,
every word of the query must match, and results are ranked by relevance.
"""
from __future__ import annotations

import unicodedata
from typing import Any

_RANK_EXACT = 0
_RANK_PREFIX = 1
_RANK_SUBSTRING = 2
_RANK_ALIAS = 3


def normalize(s: str) -> str:
    """Lowercase and strip diacritics so that 'epinard' matches 'épinard'."""
    decomposed = unicodedata.normalize("NFD", s.lower())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def _rank(data: dict[str, Any], tokens: list[str], query: str) -> int | None:
    """Return the relevance rank of an ingredient for a query, or None if no match."""
    entries = data["names"].values()
    names = [normalize(data["id"]), *(normalize(entry["name"]) for entry in entries)]
    aliases = [
        normalize(label)
        for entry in entries
        for label in (entry.get("plural"), *(entry.get("aliases") or []))
        if label
    ]
    haystack = names + aliases
    if not all(any(token in field for field in haystack) for token in tokens):
        return None
    if any(name == query for name in names):
        return _RANK_EXACT
    if any(name.startswith(query) for name in names):
        return _RANK_PREFIX
    if all(any(token in name for name in names) for token in tokens):
        return _RANK_SUBSTRING
    return _RANK_ALIAS


def search_ingredients(ingredients: list[dict[str, Any]], q: str) -> list[dict[str, Any]]:
    """Filter and rank ingredient dicts against a free-text query.

    Every query token must match (AND) in the id, names or aliases.
    Results are ordered: exact name/id match, then name/id prefix, then
    name/id substring, then alias-only matches — alphabetical within a rank.
    """
    tokens = normalize(q).split()
    if not tokens:
        return ingredients
    query = " ".join(tokens)
    ranked = [
        (rank, normalize(data["names"]["en"]["name"]), data)
        for data in ingredients
        if (rank := _rank(data, tokens, query)) is not None
    ]
    ranked.sort(key=lambda item: (item[0], item[1]))
    return [data for _, _, data in ranked]

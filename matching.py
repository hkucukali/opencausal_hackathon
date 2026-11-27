"""Replace this stub with the ontology similarity search."""

from __future__ import annotations


def find_matches(query: str, k: int = 20) -> list[dict[str, str]]:
    """Return up to k matches, each with at least a 'code' and 'name'."""
    raise NotImplementedError("Implement find_matches(query, k) in matching.py")

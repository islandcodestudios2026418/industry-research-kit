"""Look for additional, independent sources (ddgs metasearch)."""
from __future__ import annotations

from ddgs import DDGS


def search(query: str, max_results: int = 8) -> list[dict]:
    try:
        with DDGS() as d:
            return list(d.text(query, max_results=max_results))
    except Exception:
        return []

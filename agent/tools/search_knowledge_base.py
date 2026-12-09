"""Knowledge-base search: articles whose keyword appears in the query.

A keyword matches as a whole word or a whole-word inflection (plural, ``-ed``,
``-ing``), so the keyword ``down`` does not match the word ``download``. The
six articles and their keywords are the mock data and live in this file
(deterministic; reads no network and no environment).
"""
from __future__ import annotations

import re

from pydantic import BaseModel, ConfigDict

_ARTICLES: list[dict] = [
    {"id": "kb-01", "title": "Dashboard fails to load",
     "keywords": ("dashboard", "widget", "chart", "graph", "blank")},
    {"id": "kb-02", "title": "Exporting your data",
     "keywords": ("export", "download", "csv")},
    {"id": "kb-03", "title": "Pricing and upgrades",
     "keywords": ("pricing", "price", "upgrade", "charge")},
    {"id": "kb-04", "title": "Feature requests and ideas",
     "keywords": ("feature", "request", "wish", "idea", "suggestion")},
    {"id": "kb-05", "title": "Password resets and locked accounts",
     "keywords": ("password", "reset", "lock", "login", "credentials")},
    {"id": "kb-06", "title": "Service outage and status",
     "keywords": ("outage", "down", "unavailable", "downtime", "incident")},
]

_INFLECTION = r"(?:s|es|ed|d|ing)?"


def _keyword_in(query: str, keyword: str) -> bool:
    """Whole-word or whole-word inflection match, case-insensitive."""
    pattern = rf"\b{re.escape(keyword)}{_INFLECTION}\b"
    return re.search(pattern, query, re.IGNORECASE) is not None


class SearchKnowledgeBase(BaseModel):
    """The tool's input: the free-text query to search for."""

    model_config = ConfigDict(strict=True, extra="forbid")

    query: str


# loader contract: the file pairs `schema` with `run`
schema = SearchKnowledgeBase


def run(args: SearchKnowledgeBase) -> list[dict]:
    """Return the id and title of every article whose keyword hits the query."""
    return [
        {"id": article["id"], "title": article["title"]}
        for article in _ARTICLES
        if any(_keyword_in(args.query, keyword) for keyword in article["keywords"])
    ]

"""Understand short follow-ups from what was just shown. Pure functions, easy to test."""

from __future__ import annotations

import re

_LEAD = r"^\W*(?:(?:and|ok|okay|so|now|then|igrus)[, ]+)*"
_TOPICS = [("artificial intelligence", r"(ai|a\.i\.|artificial intelligence)"), ("technology", r"(tech|technology)"),
           ("business", r"(business|markets?|economy)"), ("science", r"(science|space|climate)"),
           ("india", r"(india|indian news)"), ("world", r"(the world|world|global)")]


def news_topic(text: str) -> str | None:
    """'What about AI?' after headlines -> that news category."""
    match = re.match(_LEAD + r"(?:what|how) about (?:the )?(.+?)(?: news| then)?[ .?!]*$", text, re.I)
    if not match:
        return None
    asked = match.group(1).lower()
    return next((name for name, pattern in _TOPICS if re.fullmatch(pattern, asked)), None)


def wants_top_story(text: str) -> bool:
    return bool(re.search(
        r"\b(most (interesting|important)|biggest|top)\b(?: (one|story|article|headline|news))", text, re.I))


def stock_period(text: str) -> str | None:
    """'How did it do over the last month?' -> a key of the stock statistics."""
    if not re.search(r"\b(it|that|the (stock|share|price)|this)\b|^\W*(and|what about|how about)\b", text, re.I):
        return None
    match = re.search(r"\b(?:(?:last|past|this)\s+(week|month|six months|6 months|year))\b", text, re.I)
    if not match:
        return None
    return {"week": "week", "month": "month", "six months": "half_year", "6 months": "half_year",
            "year": "year"}[match.group(1).lower()]


def compare_with(text: str) -> str | None:
    match = re.search(r"\bcompare\s+(?:it|that|this)?\s*(?:with|to|against|and)\s+(.+?)[ .?!]*$", text, re.I)
    if not match:
        return None
    name = re.sub(r"\b(stock|share|shares|price|please)\b", "", match.group(1), flags=re.I).strip()
    return name.lower() or None

"""Let the local model read a natural sentence and choose which tool should answer.

The model only chooses. IGRUS checks the choice, fetches the data itself and never runs
anything the model writes. If this fails, the caller falls back to keyword rules.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from ..online import news
from ..redact import redact

TOOLS = ("chat", "weather", "stock", "news", "search")

SCHEMA = {
    "type": "object",
    "properties": {
        "tool": {"type": "string", "enum": list(TOOLS)},
        "city": {"type": "string"},
        "company": {"type": "string"},
        "topic": {"type": "string", "enum": ["", *news.FEEDS]},
        "query": {"type": "string"},
    },
    "required": ["tool", "city", "company", "topic", "query"],
}

PROMPT = """You route one spoken request to a tool. The words may ramble, repeat or contain speech \
recognition mistakes. Reply with JSON only.

Tools:
- weather: weather, rain, temperature or humidity, now or today or tomorrow. Set city if one is said.
- stock: wants the price or chart of a company share, market index or cryptocurrency. Set company to its name.
- news: wants the general headlines. Set topic.
- search: needs facts that change over time or are recent: sports results, who holds an office now, \
product releases, a specific event or person in the news, or asks to look something up. Also whenever \
they ask to see videos, articles, pictures, links or pop-ups about something. Set query to short search \
words naming the subject (use their correction if they correct themselves).
- chat: everything else: explanations, study help, maths, coding, jokes, greetings, opinions, advice, \
feelings, questions about this conversation, the user or you. Also complaints and statements that ask \
for no information. When unsure, choose chat.

Leave unused fields as empty strings.

Examples:
"umm so should I carry a raincoat if I go out in Chennai" -> {"tool":"weather","city":"Chennai","company":"","topic":"","query":""}
"I was wondering how Wipro is trading, can you pull it up" -> {"tool":"stock","city":"","company":"Wipro","topic":"","query":""}
"catch me up on what happened in tech" -> {"tool":"news","city":"","company":"","topic":"technology","query":""}
"did Chennai Super Kings win their match" -> {"tool":"search","city":"","company":"","topic":"","query":"Chennai Super Kings match result"}
"today I felt really tired, can we just talk" -> {"tool":"chat","city":"","company":"","topic":"","query":""}
"tell me about the iPhone fold and show me some videos and articles" -> {"tool":"search","city":"","company":"","topic":"","query":"iPhone fold"}
"how does a stock market actually work" -> {"tool":"chat","city":"","company":"","topic":"","query":""}"""


@dataclass(frozen=True)
class Plan:
    tool: str = "chat"
    city: str = ""
    company: str = ""
    categories: list[str] = field(default_factory=list)
    query: str = ""
    videos: bool = False
    article: int = 0  # number of a listed story whose full text should be read


_MEDIA = r"\b(videos?|articles?|pop[ -]?ups?|pop-?\b|links?|pictures?|photos?|images?)"
_ASKING = r"\b(show|see|give|find|get|want|open|display|bring|pull|watch)\b"
_FILLER = set(
    "a an the and or of on in it its is are was be to me my i you can could would should will like want "
    "show see give find get open display bring pull watch say said tell everything about also with that this "
    "these those some any all so yeah ok okay please one which new not videos video articles article popups "
    "popup pop ups up links link pictures picture photos photo images image thing things".split()
)


def wants_media(text: str) -> bool:
    """Asks to be shown videos, articles or similar. Decided by rule, not by the model."""
    lowered = text.lower()
    return bool(re.search(_ASKING, lowered) and re.search(_MEDIA, lowered))


def refers_to_listed_story(text: str) -> bool:
    """'The second article' or 'the original article': one already on screen, not a new topic."""
    lowered = text.lower()
    return bool(
        news.story_number(lowered)
        or re.search(r"\b(original|that|this|the) (article|story|source|link)\b(?! (about|on|of)\b)", lowered)
    )


def with_media(plan: "Plan", text: str) -> "Plan":
    """A request to see media always ends in a search with something to show."""
    if not wants_media(text):
        return plan
    videos = bool(re.search(r"\b(videos?|watch)\b", text.lower()))
    if plan.tool == "news":
        return Plan("news", categories=plan.categories, videos=videos)
    query = plan.query
    if plan.tool != "search" or not query:
        words = [w for w in re.findall(r"[A-Za-z0-9'-]+", text) if w.lower() not in _FILLER]
        query = " ".join(words[:8])
    if not query or redact(text) != text:
        return plan
    return Plan("search", query=query, videos=videos)


def messages(text: str, previous: str = "") -> list[dict]:
    system = PROMPT
    if previous:
        system += f'\n\nThe user said just before (use only to understand "and there?" style follow-ups): "{previous[:300]}"'
    return [{"role": "system", "content": system}, {"role": "user", "content": text[:1500]}]


def _mentioned(value: str, text: str) -> bool:
    """At least one word of the value was really said: guards against invented names."""
    said = re.sub(r"[^a-z0-9]+", " ", text.lower())
    words = [w for w in re.sub(r"[^a-z0-9]+", " ", value.lower()).split() if len(w) > 1]
    return any(w in said for w in words)


def parse(reply: str, text: str, previous: str = "") -> Plan | None:
    """Validate the model's choice. None means unusable."""
    try:
        data = json.loads(reply)
        tool = data["tool"]
        values = {k: " ".join(str(data.get(k, "")).split())[:150] for k in ("city", "company", "topic", "query")}
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    if tool not in TOOLS:
        return None
    heard = f"{text} {previous}"
    if tool == "weather":
        return Plan("weather", city=values["city"] if _mentioned(values["city"], heard) else "")
    if tool == "stock":
        company = re.sub(r"(?i)\b(stocks?|shares?|price|chart|graph|limited|ltd)\b", " ", values["company"])
        company = " ".join(company.split())
        # The index is spelled many ways ("NIFTY50", "nifty-fifty"); trust what was heard.
        if "nifty" in heard.lower() and (not company or "nifty" in company.lower() or "50" in company):
            return Plan("stock", company="bank nifty" if "bank nifty" in heard.lower() else "nifty")
        return Plan("stock", company=company if _mentioned(company, heard) else "")
    if tool == "news":
        topic = values["topic"] if values["topic"] in news.FEEDS else "world"
        return Plan("news", categories=[topic])
    if tool == "search":
        query = values["query"] or " ".join(text.split())[:150]
        if redact(query) != query or redact(text) != text:
            return Plan("chat")  # never send something that looks like a secret
        return Plan("search", query=query)
    return Plan("chat")

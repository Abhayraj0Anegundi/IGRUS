"""Websites IGRUS can open by name, by address, or with a YouTube search.

Every result is an https address built here and handed to the default browser. Nothing is run.
"""

from __future__ import annotations

import re
from urllib.parse import quote_plus

SITES = {
    "youtube": ("YouTube", "https://www.youtube.com"),
    "youtube music": ("YouTube Music", "https://music.youtube.com"),
    "google": ("Google", "https://www.google.com"),
    "gmail": ("Gmail", "https://mail.google.com"),
    "google drive": ("Google Drive", "https://drive.google.com"),
    "google docs": ("Google Docs", "https://docs.google.com"),
    "google maps": ("Google Maps", "https://maps.google.com"),
    "google classroom": ("Google Classroom", "https://classroom.google.com"),
    "google calendar": ("Google Calendar", "https://calendar.google.com"),
    "google meet": ("Google Meet", "https://meet.google.com"),
    "google news": ("Google News", "https://news.google.com"),
    "github": ("GitHub", "https://github.com"),
    "linkedin": ("LinkedIn", "https://www.linkedin.com"),
    "instagram": ("Instagram", "https://www.instagram.com"),
    "facebook": ("Facebook", "https://www.facebook.com"),
    "twitter": ("X", "https://x.com"),
    "reddit": ("Reddit", "https://www.reddit.com"),
    "whatsapp web": ("WhatsApp Web", "https://web.whatsapp.com"),
    "whatsapp": ("WhatsApp Web", "https://web.whatsapp.com"),
    "chatgpt": ("ChatGPT", "https://chatgpt.com"),
    "claude": ("Claude", "https://claude.ai"),
    "netflix": ("Netflix", "https://www.netflix.com"),
    "prime video": ("Prime Video", "https://www.primevideo.com"),
    "spotify": ("Spotify", "https://open.spotify.com"),
    "amazon": ("Amazon", "https://www.amazon.in"),
    "flipkart": ("Flipkart", "https://www.flipkart.com"),
    "wikipedia": ("Wikipedia", "https://www.wikipedia.org"),
    "leetcode": ("LeetCode", "https://leetcode.com"),
    "stack overflow": ("Stack Overflow", "https://stackoverflow.com"),
    "tradingview": ("TradingView", "https://www.tradingview.com"),
}
_ALIASES = {"yt": "youtube", "you tube": "youtube", "yt music": "youtube music", "mail": "gmail",
            "g mail": "gmail", "drive": "google drive", "maps": "google maps", "classroom": "google classroom",
            "git hub": "github", "linked in": "linkedin", "insta": "instagram", "chat gpt": "chatgpt",
            "x": "twitter", "trading view": "tradingview"}
_DOMAIN = re.compile(r"^(?:www\.)?(?:[a-z0-9-]+\.)+(?:com|org|net|in|io|edu|gov|ai|dev|co|uk|app|tv|me)(?:/[\w\-./]*)?$")

_LEAD = r"^\W*(?:(?:hey|ok|okay|so|and|yeah|um|please|now|igrus|can you|could you|will you|would you)[, ]+)*"
_YT = r"(?:youtube|you tube|yt)"
_SEARCHES = [re.compile(_LEAD + pattern + r"(?: for me| please)*[.?! ]*$", re.I) for pattern in (
    rf"(?:open|go to) {_YT} (?:and )?(?:search(?: for)?|play|find|look up) (.+?)",
    rf"search {_YT} for (.+?)",
    rf"(?:play|search(?: for)?|find|show(?: me)?|look up) (.+?) (?:on|in) {_YT}",
)]


def find(name: str) -> tuple[str, str] | None:
    """(title, address) for a known site or a typed or spoken web address."""
    plain = " ".join(name.lower().strip(" .?!").split())
    plain = re.sub(r" (?:in|on) (?:the |my )?(?:browser|chrome|brave|edge)$", "", plain)
    plain = re.sub(r" (?:website|site|web page)$", "", plain)
    plain = _ALIASES.get(plain, plain)
    if plain in SITES:
        return SITES[plain]
    address = plain.replace(" dot ", ".")
    if _DOMAIN.match(address):
        return address, "https://" + address
    return None


def youtube_request(text: str) -> tuple[str, str] | None:
    """(what to look for, address) if this asks to find or play something on YouTube."""
    if re.search(r"\bthen\b", text, re.I):
        return None  # several steps
    for pattern in _SEARCHES:
        match = pattern.match(text.strip())
        if match:
            query = match.group(1).strip(" ,")
            return query, "https://www.youtube.com/results?search_query=" + quote_plus(query)
    return None


def web_youtube(query: str) -> str:
    return "https://www.youtube.com/results?search_query=" + quote_plus(query)


def web_search(query: str) -> str:
    return "https://www.google.com/search?q=" + quote_plus(query)

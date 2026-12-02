"""Looking things up (Google News headlines and Wikipedia) and weather (Open-Meteo).

All three are free and need no key. The search words, or the city name, are sent to them.
Whatever comes back is untrusted text: it is summarised and shown, never obeyed.
"""

from __future__ import annotations

import json
import logging
import re
import urllib.parse
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

from ..core.tools import ToolError
from . import news
from .news import Story

log = logging.getLogger(__name__)

GOOGLE_NEWS = "https://news.google.com/rss/search?"
WIKIPEDIA = "https://en.wikipedia.org/w/api.php?"
GEOCODE = "https://geocoding-api.open-meteo.com/v1/search?"
FORECAST = "https://api.open-meteo.com/v1/forecast?"


class LookupFailed(ToolError):
    pass


# ---- deciding what needs looking up --------------------------------------

_EXPLICIT = r"^(?:please )?(?:search(?: the web| online| google)?(?: for)?|look up|google|find out(?: about)?)\s+(.+)"
_NEWS_ABOUT = r"\b(?:news|headlines|updates?)\b.*?\b(?:about|on|regarding)\s+(?!the world\b)(.+)"
_CURRENT = (
    r"\b(latest|currently|current|today|tonight|yesterday|right now|this (week|month|year)|recently|live|"
    r"score|who won|who is winning|results?|release date|price of|202[6-9])\b"
    r"|\bwho is (the )?(current )?(prime minister|president|chief minister|ceo|captain|governor)\b"
    r"|\bwhat happened\b"
)
_QUESTION = r"^(who|what|when|where|which|why|how|is|are|did|does|has|have|will|can you tell|tell me|any)\b"
# Things about the user or this conversation are not for the internet.
_PRIVATE = r"\b(i|i'm|my|mine|we|our|you|your|that|this one|the (first|second|third) (story|one|article))\b"
_LEADING = re.compile(
    r"^(?:(?:hey|ok|okay|so|and|now|well)\b[, ]*)*(?:igrus[, ]*)?(?:(?:can|could|would) you (?:please )?)?"
    r"(?:(?:please )?(?:tell|give|show) me (?:about )?)?", re.I)


def _tidy(text: str) -> str:
    text = " ".join(text.replace("’", "'").split()).strip(" ?.!")
    return _LEADING.sub("", text).strip()


# Study material and documentation are not in news headlines, and Wikipedia has only background on a subject.
_STUDY = re.compile(
    r"\b(?:study (?:guides?|notes|materials?|plans?)|notes|tutorials?|documentation|docs|syllabus|"
    r"practice (?:questions|problems|papers?|tests?)|(?:past|question|sample) papers?|cheat ?sheets?|textbooks?|"
    r"lectures?|revision|api reference|reference|manual|how to|examples?|pdfs?|exercises|worksheets?|"
    r"learn(?:ing)?|interview questions)\b", re.I)


def wants_study_material(query: str) -> bool:
    return bool(_STUDY.search(query))


def asks_about_topic(text: str) -> bool:
    """'News about X', as opposed to the general headlines."""
    return bool(re.search(_NEWS_ABOUT, _tidy(text).lower()))


def detect_search(text: str) -> str | None:
    """The words to search for, or None if the model can answer on its own."""
    cleaned = _tidy(text)
    lowered = cleaned.lower()
    for pattern in (_EXPLICIT, _NEWS_ABOUT):
        match = re.search(pattern, lowered)
        if match:
            return cleaned[match.start(1):][:150]
    bare = re.sub(r"^(do you know|i want to know|can you tell)\s+", "", lowered)
    asked = re.search(_QUESTION, lowered) or re.search(_QUESTION, text.strip().lower())
    if re.search(_CURRENT, bare) and asked and not re.search(_PRIVATE, bare):
        return cleaned[:150]
    return None


def detect_weather(text: str) -> str | None:
    """A city name, '' if weather was asked without one, or None if not about weather."""
    lowered = " ".join(text.lower().split()).strip(" ?.!")
    if not re.search(
        r"\b(weather|temperature|forecast|umbrella|rainfall|(will|going to) (it )?rain|is it raining"
        r"|(did|does|has) it rain(ed)?|how much (rain|it rained)|raining (today|tonight|tomorrow|now|in|at)|rain (today|tonight|tomorrow))\b"
        r"|\bhow (hot|cold|humid|windy) is it\b",
        lowered,
    ):
        return None
    if re.search(r"\b(cpu|gpu|laptop|processor|body|weather the|boiling|melting)\b", lowered):
        return None
    skip = r"(?!(?:the (?:next|morning|evening)|it|this|that|total)\b)([a-z][a-z .'-]*)"
    # "in Bangalore" is far more reliable than "for ..." or "of ...".
    match = re.search(r"\b(?:in|at) " + skip, lowered) or re.search(r"\b(?:for|of) " + skip, lowered)
    owner = re.search(r"\b([a-z]+)'s (?:weather|forecast)\b", lowered)
    if owner and not match and owner.group(1) not in {
            "today", "tomorrow", "tonight", "yesterday", "the", "this", "my", "our", "current", "local", "now"}:
        return owner.group(1)  # "Pune's weather"
    if not match:
        return ""
    city = re.split(r"[,;]|\b(?:today|tomorrow|tonight|yesterday|right now|now|this|please|like|how|and|so|because"
                    r"|then|also|but|remind\w*)\b", match.group(1))[0]
    return city.strip(" .'-")


# ---- search ---------------------------------------------------------------

def search(
    query: str,
    download: Callable[[str], bytes] = news.download,
    now: datetime | None = None,
    limit: int = 5,
) -> tuple[list[Story], list[str]]:
    """Recent headlines about the query plus an encyclopedia entry."""
    now = now or datetime.now(timezone.utc)
    stories: list[Story] = []
    failed: list[str] = []
    study = wants_study_material(query)  # headlines would only add noise
    if not study:
        try:
            url = GOOGLE_NEWS + urllib.parse.urlencode({"q": query, "hl": "en-IN", "gl": "IN", "ceid": "IN:en"})
            for item in news.parse_feed(download(url), "Google News", "search"):
                if now - item.published > timedelta(days=30):
                    continue
                title, _, publisher = item.title.rpartition(" - ")
                stories.append(Story(title or item.title, "", item.link, item.published, publisher or "Google News", "search"))
                if len(stories) >= limit:
                    break
        except Exception as exc:
            log.warning("News search failed: %s", exc)
            failed.append("Google News")
    try:
        params = {"action": "query", "format": "json", "generator": "search", "gsrsearch": query, "gsrlimit": 2,
                  "prop": "extracts|info", "exintro": 1, "explaintext": 1, "exlimit": 2, "inprop": "url"}
        pages = json.loads(download(WIKIPEDIA + urllib.parse.urlencode(params))).get("query", {}).get("pages", {})
        for page in sorted(pages.values(), key=lambda p: p.get("index", 9)):
            extract = " ".join(page.get("extract", "").split())
            if extract:
                stories.append(Story(
                    page["title"], extract[:700], page["fullurl"],
                    datetime.fromisoformat(page["touched"].replace("Z", "+00:00")), "Wikipedia", "background",
                ))
    except Exception as exc:
        log.warning("Wikipedia lookup failed: %s", exc)
        failed.append("Wikipedia")
    if not stories:
        if study and not failed:
            raise LookupFailed("I found no encyclopedia article about that. Headlines are not a source for study "
                               "material or documentation. Say research, then the topic, to read Google's results "
                               "in your browser.")
        if len(failed) == (1 if study else 2):
            raise LookupFailed("I could not reach the internet to look that up.")
        raise LookupFailed("I looked, but found nothing about that.")
    return stories, failed


def answer_messages(question: str, stories: list[Story]) -> list[dict]:
    system = (
        "You are IGRUS, talking aloud with the user. Answer their question in two to four natural, "
        "conversational sentences using only the information between the markers. Recent headlines are "
        "newer than background entries, so prefer them when they disagree. If the information does not "
        "answer the question, say that you could not find it. Do not guess. No markdown, links, brackets or numbered lists.\n\n"
        + news.GROUNDING.format(digest=news.digest(stories))
    )
    return [{"role": "system", "content": system}, {"role": "user", "content": question}]


# ---- weather --------------------------------------------------------------

_SKY = {0: "clear", 1: "mainly clear", 2: "partly cloudy", 3: "overcast", 45: "foggy", 48: "foggy",
        51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 61: "light rain", 63: "rain", 65: "heavy rain",
        71: "light snow", 73: "snow", 75: "heavy snow", 80: "light showers", 81: "showers", 82: "violent showers",
        95: "thunderstorms", 96: "thunderstorms with hail", 99: "thunderstorms with hail"}


# Names people still say, which the place search otherwise resolves to somewhere else.
_RENAMED = {"bangalore": "Bengaluru", "bombay": "Mumbai", "madras": "Chennai", "calcutta": "Kolkata",
            "mysore": "Mysuru", "mangalore": "Mangaluru", "gurgaon": "Gurugram", "belgaum": "Belagavi",
            "hubli": "Hubballi", "poona": "Pune"}


def weather(city: str, download: Callable[[str], bytes] = news.download) -> str:
    """A spoken weather report, computed from the data."""
    try:
        name = _RENAMED.get(city.strip().lower(), city)
        places = json.loads(download(GEOCODE + urllib.parse.urlencode({"name": name, "count": 10}))).get("results")
        if not places:
            raise LookupFailed(f"I could not find a place called {city}.")
        place = max(places, key=lambda p: p.get("population") or 0)  # the best known of that name
        data = json.loads(download(FORECAST + urllib.parse.urlencode({
            "latitude": place["latitude"], "longitude": place["longitude"], "timezone": "auto", "forecast_days": 2,
            "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code",
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code,precipitation_sum",
        })))
        now, daily = data["current"], data["daily"]
        where = ", ".join(x for x in (place.get("name"), place.get("country")) if x)
        total = (daily.get("precipitation_sum") or [None])[0]
        rain = "" if total is None else (
            f"Today's total rainfall is estimated at {total:.1f} millimetres, from a weather model rather than "
            "a rain gauge, and it includes what is still forecast. "
        )
        return rain + (
            f"In {where} it is {now['temperature_2m']:.0f} degrees and {_SKY.get(now['weather_code'], 'mixed')}, "
            f"feeling like {now['apparent_temperature']:.0f}, with {now['relative_humidity_2m']:.0f} percent humidity. "
            f"Today runs from {daily['temperature_2m_min'][0]:.0f} to {daily['temperature_2m_max'][0]:.0f} degrees "
            f"with a {daily['precipitation_probability_max'][0]:.0f} percent chance of rain. "
            f"Tomorrow: {_SKY.get(daily['weather_code'][1], 'mixed')}, up to {daily['temperature_2m_max'][1]:.0f} degrees, "
            f"{daily['precipitation_probability_max'][1]:.0f} percent chance of rain."
        )
    except LookupFailed:
        raise
    except OSError as exc:
        raise LookupFailed("I could not reach the weather service. Check the internet connection.") from exc
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise LookupFailed("The weather service sent something I could not read.") from exc

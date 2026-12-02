""""Show me that on YouTube": work out what to look for, and find the top video.

Only the search words go to YouTube, as they would from the browser. The page is read as text for the
first video's id; nothing in it is run.
"""

from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import datetime

from ..assist import sites
from . import videos

_YOUTUBE = re.compile(r"\b(?:youtube|you tube|yt)\b", re.I)
_THING = re.compile(r"\b(?:videos?|highlights?|trailer|song)\b", re.I)
_VERB = re.compile(r"\b(?:play|watch|show me|open|put on)\b", re.I)
_NOT = re.compile(
    r"^\W*(?:(?:no|please|so|and|hey|igrus)[, ]+)*(?:how|why|what|when|who|did|do not|don'?t|never|is|are|should)\b"
    r"|\b(?:close|delete|remove|search|find|record|edit|download|folder|files?|document|youtube music|pop[- ]?ups?|articles?|news|cards?)\b|\bmy videos\b",
    re.I)
# Words that say nothing about which video is wanted.
_FILLER = set("""a an and are can could for go hey i igrus in it its like me no now of on open please put show some
that the them this to want you your yeah watch play see video videos youtube yt tube up page web""".split())
_REFERS_BACK = re.compile(r"\b(?:it|that|this|them|those)\b", re.I)

SCHEMA = {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}


def wants_to_watch(text: str) -> bool:
    if _NOT.search(text) or not _VERB.search(text) or not (_YOUTUBE.search(text) or _THING.search(text)):
        return False
    words = set(re.findall(r"[a-z0-9]+", text.lower()))
    # "open YouTube" and "play the video" name nothing to find.
    return bool(words - _FILLER) or bool(_YOUTUBE.search(text) and _REFERS_BACK.search(text))


def named_query(text: str) -> str | None:
    """The words to search for, when the sentence itself says them plainly."""
    found = sites.youtube_request(text)
    if found and not _REFERS_BACK.search(found[0]) and set(re.findall(r"[a-z0-9]+", found[0].lower())) - _FILLER:
        return found[0]
    return None


def messages(text: str, recent: list[str], now: datetime | None = None) -> list[dict]:
    earlier = "\n".join(f"- {line[:200]}" for line in recent[-4:])
    system = ("Write the YouTube search words for the video the user wants to watch, as JSON. Use the earlier "
              "messages to work out what \"it\" means. Keep names and events, drop words like \"show me\". "
              f"Today is {(now or datetime.now()):%d %B %Y}; add the date or year only if they ask for the latest.")
    return [{"role": "system", "content": system},
            {"role": "user", "content": f"Earlier messages from the user:\n{earlier or '- none'}\n\nLatest: {text[:500]}"}]


def query(reply: str) -> str | None:
    try:
        words = " ".join(str(json.loads(reply)["query"]).split())[:120]
    except (ValueError, KeyError, TypeError):
        return None
    return words or None


def _download(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en"})
    with urllib.request.urlopen(request, timeout=12) as response:
        return response.read(4_000_000)


def top_video(words: str, download: Callable[[str], bytes] = _download) -> str | None:
    """The address of the first ordinary result (advertisements are listed differently)."""
    key = videos.api_key()
    try:
        if key:
            return videos.search(words, key, limit=1)[0].link
        page = download("https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(words))
    except (OSError, videos.ToolError):
        return None
    video = first_id(page.decode("utf-8", "replace"))
    return f"https://www.youtube.com/watch?v={video}" if video else None


_ID = re.compile(r"[A-Za-z0-9_-]{11}")


def first_id(page: str) -> str | None:
    """YouTube sends one of two page layouts; take whichever ordinary video comes first."""
    found: list[tuple[int, str]] = []
    old = re.search(r'"videoRenderer":\{"videoId":"([A-Za-z0-9_-]{11})"', page)
    if old:
        found.append((old.start(), old.group(1)))
    for marker in re.finditer(r'"lockupViewModel":', page):
        try:
            item, _ = json.JSONDecoder().raw_decode(page, marker.end())
        except ValueError:
            continue
        video = str(item.get("contentId", ""))
        if item.get("contentType") == "LOCKUP_CONTENT_TYPE_VIDEO" and _ID.fullmatch(video):  # not a playlist
            found.append((marker.start(), video))
            break
    return min(found)[1] if found else None


_AGAIN = re.compile(
    r"^\W*(?:(?:yeah|yes|ok|okay|so|no|please|just|and|then)[, ]+)*(?:(?:i want you to|can you|could you) )?"
    r"(?:show|play|open|watch|put on) (?:me )?(?:it|that|this|the video|that video|that one|the first one|the highlights?)"
    r"(?: (?:to me|for me|please|now))*\W*$", re.I)


def asks_again(text: str) -> bool:
    """"Yeah, show it" after IGRUS looked for a video."""
    return bool(_AGAIN.match(text))

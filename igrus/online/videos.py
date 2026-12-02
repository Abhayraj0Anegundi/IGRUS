"""Video results from the official YouTube Data API.

Needs a free key in the environment variable IGRUS_YOUTUBE_API_KEY. The key is never written to
settings, history or logs. Without it IGRUS only offers to open a YouTube search page.
"""

from __future__ import annotations

import html
import json
import os
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass

from ..core.tools import ToolError

ENDPOINT = "https://www.googleapis.com/youtube/v3/search?"
KEY_VARIABLE = "IGRUS_YOUTUBE_API_KEY"
THUMBNAIL_HOSTS = ("ytimg.com",)


@dataclass(frozen=True)
class Video:
    title: str
    channel: str
    description: str
    link: str
    thumbnail: str


def api_key() -> str:
    return os.environ.get(KEY_VARIABLE, "").strip()


def _download(url: str) -> bytes:
    import urllib.request

    with urllib.request.urlopen(url, timeout=10) as response:
        return response.read(1_000_000)


def search(query: str, key: str, download: Callable[[str], bytes] = _download, limit: int = 3) -> list[Video]:
    params = {"part": "snippet", "type": "video", "safeSearch": "moderate", "maxResults": limit, "q": query, "key": key}
    try:
        data = json.loads(download(ENDPOINT + urllib.parse.urlencode(params)))
        found = []
        for item in data.get("items", []):
            snippet, video_id = item["snippet"], item["id"]["videoId"]
            if not video_id.replace("-", "").replace("_", "").isalnum():
                continue
            found.append(Video(
                html.unescape(snippet["title"])[:150], snippet.get("channelTitle", "")[:60],
                html.unescape(snippet.get("description", ""))[:200], f"https://www.youtube.com/watch?v={video_id}",
                snippet.get("thumbnails", {}).get("medium", {}).get("url", ""),
            ))
    except OSError as exc:  # never include the address: it contains the key
        code = getattr(exc, "code", None)
        reason = "the key was refused or its daily limit is used up" if code in (400, 403) else "no connection"
        raise ToolError(f"YouTube search failed: {reason}.") from None
    except (ValueError, KeyError, TypeError, AttributeError):
        raise ToolError("YouTube sent something I could not read.") from None
    if not found:
        raise ToolError("YouTube returned no videos.")
    return found

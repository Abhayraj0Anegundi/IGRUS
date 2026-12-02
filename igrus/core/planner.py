"""Turn an open request ("make a plan to prepare for my exam") into a few safe steps.

The model only fills in a form: an action from a fixed list and its details. Code turns each
into a command sentence IGRUS already understands, the user approves the list, and the steps
run one at a time through the normal path, with every permission rule still applying.
"""

from __future__ import annotations

import json
import re
from datetime import datetime

from ..assist import timeparse
from ..online import news, web

ACTIONS = {
    "weather": "what is the weather in {value}",
    "news": "latest {value} news",
    "search": "search for {value}",
    "remind": "remind me {when} to {value}",
    "open": "open {value}",
    "find_files": "find my {value} file",
    "project": "create a new project called {value}",
    "system": "how is my laptop",
}
MAX_STEPS = 5

SCHEMA = {
    "type": "object",
    "properties": {"steps": {"type": "array", "maxItems": MAX_STEPS, "items": {
        "type": "object",
        # The lengths stop the model rambling until the reply is cut off and the whole plan is lost.
        "properties": {"action": {"type": "string", "enum": list(ACTIONS)}, "value": {"type": "string", "maxLength": 80},
                       "when": {"type": "string", "maxLength": 40}},
        "required": ["action", "value", "when"],
    }}},
    "required": ["steps"],
}

PROMPT = """Make a short practical plan (2 to 5 steps) for the user's goal, using only these actions:
- search: look something up online (value: 2 to 5 words naming the topic; no dates, no "free" or "pdf")
- remind: a reminder (value: the task, starting with a verb; when: for example "today at 6 pm", \
"tomorrow at 9 am", "every day at 7 pm")
- project: a new project folder (value: short name), only if the goal needs files
- find_files: find the user's existing file about a topic (value: topic)
- open: open an installed app (value: app name)
- weather: (value: city), news: (value: topic), system: laptop readings
Do everything the goal asks for, and no more. For weather use the weather action, never search.
If the goal only asks for reminders, a project or the weather, do not add a search. Never add apps, cities, projects, files or school \
subjects the user did not mention. Leave unused fields empty. Reply with JSON only.
It is now {now}."""

_TRIGGER = re.compile(
    r"^\W*(?:(?:hey|ok|okay|please|igrus|can you|could you|will you)[, ]+)*"
    r"(?:(?:make|create|draw up|give me) (?:me )?a plan (?:to|for)|plan (?:out )?(?:how to |my |for )|"
    r"help me (?:prepare|get ready) for|(?:prepare|get (?:me )?ready) (?:me )?for (?:my|the|an?|tomorrow'?s))\s*(.+)", re.I)
# A goal about an exam, test or interview that names nothing else says nothing to plan with: the model made up
# subjects. Whatever words are left after these are the subject.
_EVENT = re.compile(r"\b(exam|test|interview|quiz|viva|assignment|presentation)s?\b", re.I)
GENERIC = frozenset("""a an the my me i to for of on in at by with and then also please can you could will would
    help make create give draw up plan plans planning out how get ready prepare preparing preparation exam exams test
    tests interview interviews quiz viva assignment presentation next this coming upcoming final finals week weekend
    month tomorrow today tonight soon day days daily every morning afternoon evening night am pm remind reminder
    reminders monday tuesday wednesday thursday friday saturday sunday igrus hey ok okay some something it that what
    should do study studying revise revising review about need want like revision schedule timetable session
    sessions have has got with ahead before after is are be there one best way""".split())
_PROJECT_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 _-]{0,40}")
# A plan is fixed before it runs, so it cannot choose a step from what an earlier one finds.
_CONDITIONAL = re.compile(r"\b(?:unless|only if|if (?:it|the|there|that)|depending on|based on (?:the|what))\b", re.I)
_LOOKUPS = ("search for ", "research ", "what is the weather in ", "latest ", "how is my laptop", "find my ")
# Dates and clock times the model copies from "it is now ..." into search words.
_STAMP = re.compile(
    r"\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}:\d{2}\b"
    r"|\b\d{1,2} (?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*(?: \d{4})?\b", re.I)


# Asking for help getting ready for an exam, however it is worded: "I want to prepare for my exam", "can you help me
# study for my exam", "I have an exam tomorrow, help me get ready", "plan my exam revision". A question about an
# exam ("when is my exam", "what should I study") or a statement ("I will prepare tomorrow") is left alone.
_EVENT_INTENT = re.compile(
    r"\b(?:exams?|interviews?|quiz(?:zes)?|viva|assignments?|presentations?|(?<!unit )(?<!integration )(?<!load )"
    r"(?<!smoke )(?<!regression )(?<!speed )(?<!usability )tests?(?! (?:case|cases|suite|file|code|script|plan|"
    r"coverage|results?)))\b", re.I)
_PREPARING = re.compile(r"\b(?:prepar\w*|study\w*|revis\w*|ready|plan\w*|practi[sc]e|cram\w*)\b", re.I)
_ASKS_FOR_HELP = re.compile(
    r"^\W*(?:(?:hey|ok|okay|please|igrus|can you|could you|would you|will you|i (?:want|need) to|i would like to|"
    r"i'?d like to|i have (?:an?|my|the) [a-z ]{1,30}?)[, ]+)*"
    r"(?:help(?: me)?|plan|make (?:me )?a plan|give me a plan|draw up|prepare|get (?:me )?ready|study|revise|"
    r"set up a (?:study )?plan)\b", re.I)


def exam_intent(text: str) -> bool:
    return bool(_EVENT_INTENT.search(text) and _PREPARING.search(text) and _ASKS_FOR_HELP.match(text))


def wants_plan(text: str) -> bool:
    return bool(_TRIGGER.match(text)) or exam_intent(text)


def question_for(text: str) -> str:
    """What to ask when the goal is too bare to plan, or ""."""
    match = _EVENT.search(text)
    if not match or any(w not in GENERIC for w in re.findall(r"[a-z']+", text.lower())):
        return ""
    kind = match.group(1).lower()
    example = "a software engineering interview" if kind == "interview" else f"my networks {kind}"
    return f"Which {kind}? I will not guess the subject. Ask again, for example: help me prepare for {example}."


def is_conditional(text: str) -> bool:
    return bool(_CONDITIONAL.search(text))


def is_lookup(step: str) -> bool:
    """A step that only reads: safe to retry, and nothing but the summary uses its result."""
    return step.startswith(_LOOKUPS)


def left_out(reply: str, steps: list[str]) -> int:
    """How many different steps the model proposed that were not kept."""
    try:
        items = list(json.loads(reply)["steps"])
    except (ValueError, KeyError, TypeError):
        return 0
    return max(len({json.dumps(item, sort_keys=True) for item in items}) - len(steps), 0)


def messages(text: str, now: datetime) -> list[dict]:
    return [{"role": "system", "content": PROMPT.replace("{now}", now.strftime("%A %d %B %Y, %H:%M"))},
            {"role": "user", "content": text[:600]}]


def _clean(value: object) -> str:
    # One command only: nothing that the chain splitter or a rule could read as a second one.
    text = re.sub(r"[;\r\n<>|&]|\b(?:and then|then|after that|and also)\b", " ", str(value), flags=re.I)
    return " ".join(text.split()).strip(" .!?\"'")[:80]


def parse(reply: str, request: str, now: datetime) -> list[str]:
    """Validated command sentences. Anything doubtful is dropped."""
    try:
        raw = json.loads(reply)["steps"]
        items = list(raw)[:MAX_STEPS]
    except (ValueError, KeyError, TypeError):
        return []
    steps: list[str] = []
    for item in items:
        if not isinstance(item, dict) or item.get("action") not in ACTIONS:
            continue
        action = item["action"]
        value, when = _clean(item.get("value", "")), _clean(item.get("when", ""))
        if action != "system" and not value:
            continue
        # Steps that touch the laptop or name a place appear only if the user's own words call for them.
        said = request.lower()
        if action == "search":
            if re.search(r"\b(?:weather|forecast)\b", value, re.I) and (city := web.detect_weather(request)):
                action, value = "weather", city  # the weather tool, with the city the user named
            elif not _STAMP.search(request):
                value = _clean(re.sub(r"(?:\s+(?:on|for|to|at))+$", "", " ".join(_STAMP.sub(" ", value).split())))
                if not value:
                    continue
        if action in ("weather", "open") and value.lower() not in said:
            continue  # a city or app the user never mentioned
        if action == "project" and not re.search(r"\b(project|folder|workspace|code|coding)\b", said):
            continue
        if action == "find_files" and not re.search(r"\b(files?|notes|documents?|reports?|slides|resume)\b", said):
            continue
        if action == "news":
            value = value.lower() if value.lower() in news.FEEDS else "world"
        if action == "remind":
            if when:  # the model often repeats the time inside the task
                value = _clean(" ".join(re.sub(re.escape(when), " ", value, flags=re.I).split()))
            value = re.sub(r"^(?:to|about)\s+", "", value, flags=re.I)
            due, _, _ = timeparse.parse(when, now)
            if due is None or not value:
                continue  # a reminder without a usable time would stop to ask
        if action == "project" and not _PROJECT_NAME.fullmatch(value):
            continue
        step = ACTIONS[action].format(value=value, when=when)
        if step not in steps:
            steps.append(step)
    return steps

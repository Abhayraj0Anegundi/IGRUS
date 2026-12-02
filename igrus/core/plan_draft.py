"""Turning the model's suggestions and the user's own words into a plan the user can check.

What the user asked for is read from their words by code. The weather, a reminder at a time they gave, a project they
named and a search they asked for are built from those words, and added back if the model left them out; if one
cannot be built (no city, no exact time, no name) the user is asked. Anything the model adds on its own is only a
suggestion, shown as optional, and reminders it makes up are dropped.

Some other requests are recognised but not built into steps (finding a file, news, laptop readings, comparing,
summarising, email, calls, downloads, purchases). If one is missing from the plan, or cannot be done at all, the plan
review says so; it is never silently dropped and never run without being shown. Nothing here runs anything: the user
approves the result first.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime

from ..assist import timeparse
from ..online import web
from . import planner

MAX_SUGGESTIONS = 2


@dataclass(frozen=True)
class Step:
    text: str  # an ordinary command sentence
    required: bool = True  # False: the model's idea, not something the user asked for
    note: str = ""  # shown beside it: when a reminder fires, where a search goes


@dataclass
class Draft:
    steps: list[Step] = field(default_factory=list)
    question: str = ""  # set when the plan cannot be made without more information
    notes: list[str] = field(default_factory=list)  # things the user should know before approving
    dropped: int = 0

    @property
    def only_suggestions(self) -> bool:
        """Nothing in the request was a fixed action, so the plan is the model's idea from start to end."""
        return bool(self.steps) and not any(s.required for s in self.steps)


_FAMILIES = {
    "reminders": (r"remind\w*|alarms?", r"\bremind\w*|\balarms?\b"),
    "searches": (r"search\w*|look(?:ing)? up|research\w*|google", r"\b(?:search|look up|research|google|find out)\b"),
    "weather": (r"weather|forecast", r"\bweather\b|\bforecast\b|\bumbrella\b"),
    "project": (r"project|workspace", r"\b(?:project|workspace)\b"),
}
# A negation applies to the action it directly modifies: "don't set a reminder", "no reminders", "skip the search".
# "Don't forget to remind me" and "skip dinner and remind me" are positive requests, so only these words may sit
# between the negation and the action.
_NOT = r"(?:don'?t|do not|never|not|no need to|without|skip|avoid|stop)"
_BETWEEN = (r"(?:(?:set|add|make|create|run|do|use|give|need|want|include|send|check|show|tell|look|bother|open|"
            r"any|a|an|the|my|some|all|more|up|me)\s+)*")
_NEGATION = r"\b(?:" + _NOT + r"\s+" + _BETWEEN + r"|no\s+(?:more\s+|any\s+)?)(%s)\b"
_CLOCK = re.compile(
    r"\b\d{1,2}(?::\d{2})? ?(?:am|pm)\b|\b(?:at|by) \d|\b\d{1,2} ?o'?clock\b|\b(?:noon|midnight|morning|afternoon|evening|tonight|night)\b"
    r"|\b(?:in|after) (?:\d+|an?|half an) ?(?:second|sec|minute|min|hour|hr)s?\b|\bin half an hour\b", re.I)
_DAYS = re.compile(r"\b(day after tomorrow|tomorrow|today|tonight|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
                   re.I)
_NAMED_PROJECT = re.compile(
    r"\b(?:project|workspace)s?\b[^.;]*?\b(?:called|named)\s+([A-Za-z0-9][A-Za-z0-9 _-]{0,40}?)"
    r"(?=\s+(?:and|then|to|with)\b|[,.;!?]|$)", re.I)
_MAKES_PROJECT = re.compile(r"\b(?:create|start|make|set up|begin|new)\b[^.;]*\b(?:project|workspace)\b", re.I)
_ASKED_SEARCH = re.compile(r"\b(?:search|look up|look for|research|google|find out)\b", re.I)
_ASKED_RESEARCH = re.compile(r"\bresearch\b", re.I)
_SEARCH_TOPIC = re.compile(
    r"\b(?:search(?: the web| online)?(?: for)?|look up|look for|research|find out(?: about)?)\s+(.+?)"
    r"(?=\s+(?:and|then)\b|[,.;!?]|$)", re.I)
_NEWS_ASKED = re.compile(r"\bnews|headlines\b", re.I)
_LAPTOP_ASKED = re.compile(r"\b(?:laptop|computer|pc|battery|memory|disk|cpu|gpu)\b", re.I)
_FILLER = re.compile(r"^(?:\b(?:me|for|to|about|that|it|a|the)\b\s*)*", re.I)

# Requests that are recognised but not built into plan steps: (label, what the user said, a step that would
# cover it or None, what to say on its own). The patterns need a verb and an object, so ordinary talk is left alone.
_RECOGNISED = [
    ("finding your files",
     r"\b(?:find|locate|search for|look for|get)\s+(?:me\s+)?(?:my|the|that|our)\s+(?:[a-z0-9_ -]{1,30}?\s)?"
     r"(?:files?|notes|documents?|docs?|reports?|pdfs?|slides|resumes?|spreadsheets?|presentations?|folders?)\b",
     ("find my ",), "find my networks notes"),
    ("reading the news",
     r"(?:^|[,;.]\s*|\b(?:and|then|also|please|you|me|to)\s+)(?:(?:show|tell|give|get|read|check|find|fetch|bring)"
     r"(?: me)?(?: the| today'?s| all the| some)?(?: latest| top| recent| current)?(?: [a-z]+)?\s+(?:news|headlines)\b"
     r"|(?:latest|today'?s|top|recent)\s(?:[a-z]+\s)?(?:news|headlines)\b)", ("latest ",), "latest technology news"),
    ("checking your laptop",
     r"\bhow(?:'s| is) my (?:laptop|computer|pc)\b|\b(?:laptop|computer|pc) (?:status|health|usage|performance)\b"
     r"|\bcheck (?:my|the) (?:laptop|battery|disk|memory|cpu|gpu)\b", ("how is my laptop",), "how is my laptop"),
    ("comparing documents", r"\bcompare\b", None, "compare my two reports"),
    ("summarising a document", r"\b(?:summari[sz]e|summary of)\b", None, "summarise my project report"),
]
_UNSUPPORTED = [
    ("sending email or messages",
     r"\be-?mail(?:s|ed|ing)?\b|\b(?:send|write|draft)\s+(?:an?\s+|the\s+|my\s+|this\s+|that\s+|it\s+|them\s+)?"
     r"(?:mail|message|text|whatsapp|dm)\b|\bwhatsapp\b|\b(?:message|text|dm)\s+(?:him|her|them|my\s+\w+|someone)\b"),
    ("making calls", r"\b(?:call|phone|ring|dial)\s+(?:him|her|them|my\s+\w+|mum|mom|dad|someone)\b"),
    ("downloading files", r"\bdownload\b"),
    ("buying or ordering things", r"\b(?:buy|order|purchase|pay for|book)\s+(?:me\s+)?(?:a|an|the|my|some|tickets?)\b"),
]
_GENERIC_SUMMARY = re.compile(r"\bsummari[sz]e (?:what you (?:found|did)|the results|everything|all of (?:that|this))", re.I)
_REMINDER_TASK = re.compile(r"(\bremind\w*\b[^.;]*?\bto\b)[^.;,]*?(?=,|;|\.|\bthen\b|\band (?:also|then)\b|$)", re.I)
_SEARCHES = ("search for ", "research ", "what is the weather in ")


def _forbidden(said: str) -> set[str]:
    """Kinds of step the user said they do not want."""
    return {name for name, (words, _) in _FAMILIES.items() if re.search(_NEGATION % words, said, re.I)}


def conflict(request: str) -> str:
    """A question if the user both asked for something and said not to do it."""
    for name, (words, positive) in _FAMILIES.items():
        for negated in re.finditer(_NEGATION % words, request, re.I):
            rest = request[:negated.start()] + " " + request[negated.end():]
            if re.search(positive, rest, re.I):
                return f"You asked for {name} and also said not to. Tell me which you want, and ask again."
    return ""


def _clean_task(text: str) -> str:
    return planner._clean(_FILLER.sub("", " ".join(text.split())).strip(" ,;:"))


def _when_words(due: datetime, repeat: str, now: datetime) -> str:
    """Words that mean the same moment however long approval takes: a weekday, not "tomorrow"."""
    clock = f"{due.hour % 12 or 12}:{due.minute:02d} {'pm' if due.hour >= 12 else 'am'}"
    if repeat == "daily":
        return f"every day at {clock}"
    if repeat == "weekly":
        return f"every {due:%A} at {clock}"
    if 0 <= (due.date() - now.date()).days <= 6:
        return f"on {due:%A} at {clock}"
    minutes = max(int((due - now).total_seconds() // 60), 1)
    return f"in {minutes} minutes"


def _explicit_times(request: str, now: datetime):
    """[(due, repeat, the user's own words for it)] for the reminders they gave an exact time for, and a question
    if their times contradict each other or leave the clock time open."""
    found = re.search(r"\b(?:remind\w*|alarms?)\b(.*)$", request, re.I | re.S)
    times: list[tuple[datetime, str, str]] = []
    if not found:
        return times, ""
    for part in re.split(r"\s*(?:,|;|\band\b|\bthen\b|\balso\b)\s*", found.group(1)):
        if not _CLOCK.search(part):
            continue
        days = {"today" if d.lower() == "tonight" else d.lower() for d in _DAYS.findall(part)}
        if len(days) > 1:
            return times, "You gave two different days for one reminder. Which day do you mean? Ask again with one."
        kind, words = timeparse.unclear(part)
        if kind == "vague":
            return times, (f"I need an exact time, not \"{words}\". Ask again with a time, for example: remind me "
                           "tomorrow at 8 am to study.")
        if kind == "meridiem":
            return times, (f"Do you mean {words} am or {words} pm? Ask again with am or pm, for example: remind me "
                           "tomorrow at 6 pm to study.")
        due, repeat, rest = timeparse.parse(part, now)
        if due is not None and all((due, repeat) != (d, r) for d, r, _ in times):
            times.append((due, repeat, _clean_task(rest)))
    return times, ""


def _reminders(request: str, model: list[str], now: datetime) -> tuple[list[Step], str]:
    times, problem = _explicit_times(request, now)
    if problem:
        return [], problem
    if not times:
        return [], ("When should I remind you? Ask again with a time, for example: remind me tomorrow at 6 pm "
                    "to study.")
    suggested: list[tuple[tuple[datetime, str] | None, str]] = []
    for step in model:
        match = re.match(r"remind me (.+?) to (.+)$", step)
        if match:
            due, repeat, _ = timeparse.parse(match.group(1), now)
            suggested.append(((due, repeat) if due else None, match.group(2)))
    keys = [(due, repeat) for due, repeat, _ in times]
    tasks = {key: task for key, task in suggested if key in keys}
    spare = [task for key, task in suggested if key not in keys]  # the model's wording, with a time it made up
    steps = []
    for due, repeat, own in times:
        # the user's own words first; then what the model wrote for that time; then its other reminder wording
        task = own or tasks.get((due, repeat)) or (spare.pop(0) if spare else "")
        if not task:
            return [], "What should the reminder say? Ask again, for example: remind me tomorrow at 6 pm to study."
        note = f"{due:%a %d %b, %I:%M %p}".replace(" 0", " ") + (f", repeats {repeat}" if repeat else "")
        steps.append(Step(f"remind me {_when_words(due, repeat, now)} to {task}", note=note))
    return steps, ""


def _route(value: str, browser: bool, research: bool = False) -> tuple[str, str]:
    """Where a lookup goes: study material and documentation are not in news headlines. The user can also say
    "research" to mean their browser."""
    if browser and (research or web.wants_study_material(value)):
        return f"research {value}", "opens a Google search in your browser and reads it"
    if web.wants_study_material(value):
        return f"search for {value}", "Wikipedia background only; I cannot read study material without your browser"
    if research:
        return f"search for {value}", "headlines and Wikipedia: researching in your browser is switched off"
    return f"search for {value}", "news headlines and Wikipedia"


def _unmet(request: str, steps: list[Step]) -> list[str]:
    """Notes for recognised requests that the plan does not cover, and for ones that cannot be done at all."""
    said = _REMINDER_TASK.sub(r"\1", request).lower()  # what a reminder says is not itself a request
    texts = [s.text for s in steps]
    notes = []
    for label, pattern, covered_by, example in _RECOGNISED:
        if not re.search(pattern, said, re.I):
            continue
        if covered_by and any(t.startswith(covered_by) for t in texts):
            continue
        if label == "summarising a document" and _GENERIC_SUMMARY.search(said) and sum(
                planner.is_lookup(t) for t in texts) >= 2:
            continue  # the plan ends with a summary of what its lookups found
        notes.append(f"Not in this plan: {label}. Nothing will be done for it. Say it on its own, for example: "
                     f"{example}.")
    for label, pattern in _UNSUPPORTED:
        if re.search(pattern, said, re.I):
            notes.append(f"I cannot do this, and it is not in this plan: {label}. Nothing will be done for it.")
    return notes


def draft(reply: str, request: str, now: datetime, home_city: str = "", browser: bool = True,
          online_search: bool = True, online_news: bool = True) -> Draft:
    """The plan for this request, or the question to ask first."""
    ask = planner.question_for(request) or conflict(request)
    if ask:
        return Draft(question=ask)
    said = request.lower()
    banned = _forbidden(said)
    model = planner.parse(reply, request, now)
    required: list[Step] = []
    optional: list[Step] = []
    notes: list[str] = []
    dropped = planner.left_out(reply, model)  # suggestions the planner already refused as unsafe or incomplete

    # weather: always the weather tool, never a guessed place
    named = _NAMED_PROJECT.search(request)
    # a project called "Weather Station" is not a weather request
    city = web.detect_weather(request.replace(named.group(1), " ") if named else request)
    if city is not None and "weather" not in banned:
        place = city or home_city
        if not place:
            return Draft(question="Which city should I check? Ask again with the city, for example: check the "
                                  "weather in Pune.")
        required.append(Step(f"what is the weather in {place}", note="" if city else "your home city setting"))
    if city is None or "weather" in banned:
        dropped += sum(s.startswith("what is the weather in") for s in model)

    # a project only when the user named one
    if "project" not in banned:
        if named and planner._PROJECT_NAME.fullmatch(named.group(1).strip()):
            required.append(Step(f"create a new project called {named.group(1).strip()}"))
        elif _MAKES_PROJECT.search(request):
            return Draft(question="What should the project be called? Ask again, for example: create a project "
                                  "called Walkthrough.")
    if not named or "project" in banned:
        dropped += sum(s.startswith("create a new project") for s in model)

    # apps and files the user mentioned are kept as the planner checked them
    for step in model:
        if step.startswith(("open ", "find my ")):
            required.append(Step(step))
    if re.search(r"\b(?:open|launch)\b", said) and not any(s.text.startswith("open ") for s in required):
        notes.append("I did not include opening an app. Say it on its own: open, then its name.")

    # searches: required only if the user asked for one and the step is about what they named;
    # everything else the model adds is a suggestion. Study material goes to the browser.
    asked_search = bool(_ASKED_SEARCH.search(request)) and "searches" not in banned
    research = bool(_ASKED_RESEARCH.search(request))

    def words(text: str) -> set[str]:
        return set(re.findall(r"[a-z0-9]+", text.lower())) - planner.GENERIC

    searches = [s for s in model if s.startswith("search for ")]
    topic = _SEARCH_TOPIC.search(request) if asked_search else None
    if asked_search:
        if topic and not any(words(s[11:]) & words(topic.group(1)) for s in searches):
            searches.insert(0, f"search for {_clean_task(topic.group(1))}")
        if not topic:
            notes.append("I could not tell what to search for. Say it on its own: search for, then the topic.")
    for step in searches:
        wanted = bool(topic) and bool(words(step[11:]) & words(topic.group(1)))
        text, note = _route(step[len("search for "):], browser, research and wanted)
        (required if wanted else optional).append(Step(text, required=wanted, note=note))
    for step in model:
        if step.startswith("latest "):
            wanted = bool(_NEWS_ASKED.search(request))
            (required if wanted else optional).append(Step(step, required=wanted, note="news headlines"))
        elif step.startswith("how is my laptop"):
            wanted = bool(_LAPTOP_ASKED.search(request))
            (required if wanted else optional).append(Step(step, required=wanted))

    # reminders: only at exact times the user gave, never made up
    if re.search(_FAMILIES["reminders"][1], said) and "reminders" not in banned:
        steps, problem = _reminders(request, model, now)
        if problem:
            return Draft(question=problem)
        required.extend(steps)
    else:
        made_up = [s for s in model if s.startswith("remind me")]
        dropped += len(made_up)
        if made_up:
            notes.append("I did not add reminders because you asked me not to." if "reminders" in banned else
                         "I did not add reminders because you did not ask for any. Say remind me, with a time, "
                         "to add one.")

    optional = optional[:MAX_SUGGESTIONS]
    seen: set[str] = set()
    steps = [s for s in (*required, *optional) if not (s.text in seen or seen.add(s.text))]
    notes += _unmet(request, steps)

    # the online switches apply to a plan as they do to a single request
    allowed: list[Step] = []
    for step in steps:
        switch = ("online_search" if step.text.startswith(_SEARCHES) else
                  "online_news" if step.text.startswith("latest ") else "")
        if switch and not (online_search if switch == "online_search" else online_news):
            if step.required:
                notes.append(f"I cannot run \"{step.text}\": {switch} is switched off in settings, so nothing "
                             "will be looked up.")
            continue
        allowed.append(step)
    return Draft(steps=allowed, notes=notes, dropped=dropped)


def render(steps: list[Step], notes: list[str], only_suggestions: bool = False) -> str:
    """Every step, numbered, with what is required and what is only a suggestion."""
    lines = list(notes) + ([""] if notes else [])
    number = 0
    for title, wanted in (("Required", True), ("Optional (my suggestions, not part of your request)", False)):
        group = [s for s in steps if s.required is wanted]
        if not group:
            continue
        if only_suggestions:
            title = "Suggested (nothing in your request was a fixed action)"
        if number:
            lines.append("")  # a blank line between the sections
        lines.append(title)
        for step in group:
            number += 1
            lines.append(f"{number}. {step.text}" + (f"  [{step.note}]" if step.note else ""))
    return "\n".join(lines)

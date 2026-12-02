"""A plan must say what the user asked, and no more. The model is faked and often wrong on purpose.

The sentences are varied wordings of the same request: nothing here is keyed to one exact phrase.
"""

from __future__ import annotations

import re
import time
from datetime import datetime

import pytest

from igrus.core import plan_draft, planner
from igrus.online import web
from test_planning import plan_json
from test_plan_execution import reminders

NOW = datetime(2026, 12, 2, 10, 0)  # a Wednesday


def draft(reply, request, **kwargs):
    return plan_draft.draft(reply, request, NOW, **kwargs)


def texts(result, required=None):
    return [s.text for s in result.steps if required is None or s.required is required]


# ---- exam goals without a subject ---------------------------------------------------------


@pytest.mark.parametrize("request_", [
    "Help me prepare for my exam.", "Make a plan to prepare for my exam.", "prepare for my exam",
    "please get ready for the test", "can you plan out how to get ready for my interview next week",
    "plan my exam preparation", "help me prepare for my exam and remind me "
    "tomorrow at 6 pm", "make a plan for the quiz on friday",
])
def test_an_exam_goal_with_no_subject_is_asked_about(controller, fake_ollama, request_):
    controller.send(request_)
    assert fake_ollama.requests == [] and not controller.proposed_plan
    assert re.match(r"Which (exam|test|interview|quiz)\?", controller.speech.said[-1])


@pytest.mark.parametrize("request_", [
    "Help me prepare for my networks exam.", "Make a plan to prepare for my computer networks exam",
    "prepare for my java interview", "get me ready for the physics test", "plan my DBMS exam preparation",
    "make a plan for my driving test",
])
def test_an_exam_goal_with_a_subject_is_planned(request_):
    assert planner.question_for(request_) == "" and planner.wants_plan(request_)


def test_both_phrasings_get_the_same_answer(controller):
    answers = []
    for sentence in ("Help me prepare for my exam.", "Make a plan to prepare for my exam."):
        controller.send(sentence)
        answers.append(controller.speech.said[-1])
    assert answers[0] == answers[1]


# ---- nothing invented ---------------------------------------------------------------------


def test_suggested_searches_are_optional_and_labelled():
    reply = plan_json(("search", "networks study guide", ""), ("search", "networks practice questions", ""))
    result = draft(reply, "help me prepare for my networks exam")
    assert [s.required for s in result.steps] == [False, False] and result.only_suggestions


def test_a_search_the_user_asked_for_is_required():
    reply = plan_json(("search", "tcp congestion", ""), ("search", "something unrelated", ""))
    result = draft(reply, "look up tcp congestion for me and also check the weather in Pune")
    assert texts(result, True)[1:] == ["search for tcp congestion"]


@pytest.mark.parametrize("request_", [
    "make a plan for my networks exam", "help me prepare for my networks exam", "plan my networks revision",
])
def test_reminders_the_user_did_not_ask_for_are_dropped_not_invented(request_):
    reply = plan_json(("remind", "revise networks", "every day at 7 pm"), ("search", "networks", ""))
    result = draft(reply, request_)
    assert not any(s.text.startswith("remind") for s in result.steps)
    assert result.dropped == 1 and any("did not add reminders" in note for note in result.notes)


@pytest.mark.parametrize("request_", [
    "make a plan to study networks and remind me tomorrow at 6 pm to revise",
    "plan my networks revision, with a reminder tomorrow at 6 pm to revise",
    "help me revise networks and set a reminder for tomorrow at 6 pm to revise",
])
def test_the_reminder_time_comes_from_the_user_not_the_model(request_):
    reply = plan_json(("remind", "revise", "every day at 9 pm"), ("search", "networks", ""))
    result = draft(reply, request_)
    assert "remind me on Thursday at 6:00 pm to revise" in texts(result, True)
    assert not any("9:00 pm" in t for t in texts(result))


@pytest.mark.parametrize("request_", [
    "check the weather in Pune and remind me tomorrow at 6 pm to study",
    "remind me tomorrow at 6 pm to study and also check Pune's weather",
    "I want the weather for Pune, then a reminder tomorrow at 6 pm to study",
])
def test_a_step_the_model_left_out_is_added_back(request_):
    result = draft(plan_json(("search", "study tips", "")), request_)
    assert texts(result, True) == ["what is the weather in pune", "remind me on Thursday at 6:00 pm to study"]


def test_a_weather_search_is_replaced_by_the_weather_not_kept_as_search():
    result = draft(plan_json(("search", "Pune weather", ""), ("weather", "Delhi", "")),
                   "check the weather in Pune please")
    assert texts(result) == ["what is the weather in pune"]


def test_a_requested_project_is_added_back_and_an_unnamed_one_is_asked_about():
    named = draft(plan_json(), "start a coding project called Weather Station and remind me tomorrow at 6 pm to work on it")
    assert texts(named, True)[0] == "create a new project called Weather Station"
    unnamed = draft(plan_json(), "create a new coding project and remind me tomorrow at 6 pm to work on it")
    assert unnamed.question.startswith("What should the project be called")


def test_a_project_the_model_invented_is_dropped():
    result = draft(plan_json(("project", "Practice", ""), ("search", "networks", "")),
                   "help me prepare for my coding project demo with networks")
    assert not any("create a new project" in t for t in texts(result)) and result.dropped == 1


# ---- missing information is asked for -----------------------------------------------------


@pytest.mark.parametrize("request_", [
    "make a plan to check the weather in Pune and remind me to study",
    "plan: weather in Pune, then remind me to study",
    "remind me to call my coach and check the weather in Pune",
    "check the weather in Pune and remind me tomorrow to study",  # a day, but no time
])
def test_a_reminder_without_a_time_is_asked_about(request_):
    result = draft(plan_json(("remind", "study", "tomorrow at 9 am")), request_)
    assert result.question.startswith("When should I remind you") and not result.steps


def test_a_reminder_without_words_to_say_is_asked_about():
    result = draft(plan_json(), "make a plan and set a reminder for tomorrow at 6 pm")
    assert result.question.startswith("What should the reminder say")


@pytest.mark.parametrize("request_", [
    "what is the weather like and remind me tomorrow at 6 pm to study", "check the forecast and then remind me at 6 pm today to rest",
])
def test_weather_without_a_city_asks_unless_a_home_city_is_set(request_):
    reply = plan_json(("search", "weather", ""))
    asked = draft(reply, request_)
    assert asked.question.startswith("Which city") and not asked.steps
    used = draft(reply, request_, home_city="Mumbai")
    first = used.steps[0]
    assert first.text == "what is the weather in Mumbai" and first.note == "your home city setting"


# ---- conflicting instructions -------------------------------------------------------------


@pytest.mark.parametrize("request_", [
    "remind me tomorrow at 6 pm to study but don't set any reminders",
    "make a plan, do not search the web, but search for networks notes and remind me at 6 pm to study",
    "never remind me of anything, remind me at 6 pm to study",
])
def test_contradictory_requests_are_asked_about(request_):
    assert plan_draft.conflict(request_) and draft(plan_json(), request_).question


def test_two_days_for_one_reminder_are_asked_about():
    result = draft(plan_json(), "remind me today at 6 pm tomorrow to study")
    assert result.question.startswith("You gave two different days")


@pytest.mark.parametrize("request_", [
    "plan my networks revision without reminders", "check the weather in Pune, no need to remind me",
])
def test_declining_something_is_respected_not_treated_as_a_conflict(request_):
    assert plan_draft.conflict(request_) == ""
    result = draft(plan_json(("remind", "study", "tomorrow at 9 am"), ("search", "networks", "")), request_)
    assert not any(s.text.startswith("remind") for s in result.steps)


# ---- the reminder is shown with its date --------------------------------------------------


def test_reminders_show_their_exact_moment_and_hold_it_past_midnight():
    result = draft(plan_json(), "remind me tomorrow at 6 pm to study and every day at 8 am to stretch")
    first, second = result.steps
    assert first.note == "Thu 3 Dec, 6:00 PM" and first.text == "remind me on Thursday at 6:00 pm to study"
    assert "repeats daily" in second.note and second.text == "remind me every day at 8:00 am to stretch"
    from igrus.assist import timeparse
    assert timeparse.parse("on Thursday at 6:00 pm", NOW)[0] == datetime(2026, 12, 3, 18, 0)


def test_render_lists_every_step_by_number_with_required_first():
    steps = [plan_draft.Step("what is the weather in pune"), plan_draft.Step("remind me on Thursday at 6:00 pm to study",
             note="Thu 3 Dec, 6:00 PM"), plan_draft.Step("research networks notes", required=False, note="opens a Google search")]
    text = plan_draft.render(steps, ["Careful."])
    lines = text.splitlines()
    assert lines[0] == "Careful." and "Required" in text and text.index("Required") < text.index("Optional")
    assert [line.split(".")[0] for line in lines if re.match(r"\d\.", line)] == ["1", "2", "3"]
    assert "[Thu 3 Dec, 6:00 PM]" in text


# ---- where searches go --------------------------------------------------------------------


class Net:
    def __init__(self):
        self.urls = []

    def __call__(self, url):
        self.urls.append(url)
        if "wikipedia" in url:
            return b'{"query": {"pages": {}}}'
        return b"<rss><channel></channel></rss>"


@pytest.mark.parametrize("query", ["tcp study guide", "python documentation", "networks practice questions",
                                   "how to subnet", "dbms syllabus"])
def test_study_material_never_goes_to_news(query):
    net = Net()
    with pytest.raises(web.LookupFailed, match="Headlines are not a source"):
        web.search(query, net, now=NOW)
    assert net.urls and all("wikipedia" in u for u in net.urls)


@pytest.mark.parametrize("query", ["champions league final", "interest rate decision", "monsoon arrival"])
def test_news_questions_still_use_news(query):
    net = Net()
    with pytest.raises(web.LookupFailed):
        web.search(query, net, now=NOW)
    assert any("news.google" in u for u in net.urls)


def test_study_searches_in_a_plan_go_to_the_browser_or_say_what_they_are():
    reply = plan_json(("search", "networks study guide", ""), ("search", "monsoon", ""))
    on = draft(reply, "help me with networks and the monsoon", browser=True)
    assert texts(on) == ["research networks study guide", "search for monsoon"]
    assert "Google search in your browser" in on.steps[0].note
    off = draft(reply, "help me with networks and the monsoon", browser=False)
    assert texts(off)[0] == "search for networks study guide" and "Wikipedia background only" in off.steps[0].note


def test_a_research_step_reads_the_browser_and_is_not_retried(controller, wait_for, fake_ollama):
    asked = []

    def read(query):
        asked.append(query)
        raise web.LookupFailed("I could not read the results page.")

    controller.read_research = read
    controller.settings.research_in_browser = True
    controller.proposed_plan = ["research networks study guide", "remind me on Thursday at 6:00 pm to study"]
    controller._start_plan()
    wait_for(lambda: not controller.chain.active and controller.cancel is None, 20)
    assert asked == ["networks study guide"] and reminders(controller) == ["study"]


def test_an_honest_ending_when_nothing_useful_was_found(controller, wait_for):
    controller.fetch_search = lambda query: (_ for _ in ()).throw(web.LookupFailed("I found no encyclopedia article."))
    controller.proposed_plan = ["search for networks study guide", "remind me on Thursday at 6:00 pm to study"]
    controller._start_plan()
    wait_for(lambda: not controller.chain.active and controller.cancel is None, 20)
    card = controller.cards.get("task").notice
    assert card.title == "Task partly finished" and "networks study guide" in card.message


# ---- reviewing the plan -------------------------------------------------------------------

REQUEST = "check the weather in Pune and remind me tomorrow at 6 pm to study"


@pytest.fixture
def proposed(controller, wait_for, fake_ollama):
    controller.fetch_weather = lambda city: f"Fine in {city}."
    controller.fetch_search = lambda q: (_ for _ in ()).throw(web.LookupFailed("nothing"))
    controller.read_research = lambda q: "x"
    fake_ollama.reply = [plan_json(("search", "networks study guide", ""), ("search", "extra idea", ""))]
    controller.send("make a plan to " + REQUEST)
    wait_for(lambda: controller.proposed_plan and controller.cancel is None)
    return controller


def test_the_plan_card_and_message_show_every_step_and_its_status(proposed):
    card = proposed.cards.get("plan").notice.message
    assert "Required" in card and "Optional" in card
    assert "what is the weather in pune" in card
    assert re.search(r"remind me on \w+day at 6:00 pm to study  \[\w{3} \d{1,2} \w{3}, 6:00 PM\]", card)
    said = " ".join(proposed.speech.said)
    assert "required" in said and "optional" in said and "start all" in said and "remove step" in said


def test_start_runs_only_the_required_steps(proposed, wait_for):
    required = [s.text for s in proposed.plan_steps if s.required]
    optional = [s.text for s in proposed.plan_steps if not s.required]
    assert required and optional
    proposed.send("start")
    wait_for(lambda: not proposed.chain.active and proposed.cancel is None, 20)
    assert reminders(proposed) == ["study"]
    executed = [step for step, _ in proposed.chain.results]  # (step, reply) for every step that ran
    assert executed == required and not set(executed) & set(optional)


def test_start_all_includes_the_optional_steps(proposed, wait_for):
    everything = list(proposed.proposed_plan)
    assert any(not s.required for s in proposed.plan_steps)
    proposed.send("start all")
    wait_for(lambda: not proposed.chain.active and proposed.cancel is None, 30)
    executed = [step for step, _ in proposed.chain.results]
    assert executed == everything and reminders(proposed) == ["study"]


def test_removing_a_step_shows_the_plan_again_and_runs_nothing(proposed):
    before = len(proposed.proposed_plan)
    proposed.send("remove step 1")
    assert len(proposed.proposed_plan) == before - 1 and not proposed.chain.active and reminders(proposed) == []
    assert proposed.speech.said[-1].startswith("Updated.")
    assert not any("weather" in step for step in proposed.proposed_plan)  # step 1 was the weather


def test_removing_by_kind_and_a_bad_number(proposed):
    proposed.send("without the search")
    assert not any(step.startswith(("search for", "research")) for step in proposed.proposed_plan)
    before = list(proposed.proposed_plan)
    proposed.send("remove step 9")
    assert proposed.proposed_plan == before and "no such step" in proposed.speech.said[-1]


def test_removing_everything_leaves_no_plan(controller):
    controller.proposed_plan = ["remind me on Thursday at 6:00 pm to study"]
    controller.plan_at = time.monotonic()
    controller.send("remove step 1")
    assert not controller.proposed_plan and "Nothing was run" in controller.speech.said[-1]


def test_a_changed_plan_still_needs_approval(proposed, wait_for):
    proposed.send("remove step 2")
    wait_for(lambda: proposed.proposed_plan, 5)
    assert not proposed.chain.active
    proposed.send("okay")  # never approval
    assert proposed.proposed_plan and not proposed.chain.active
    proposed.send("start")
    wait_for(lambda: not proposed.chain.active and proposed.cancel is None, 20)


@pytest.mark.parametrize("answer", ["cancel", "no", "what time is it", "actually add a project too"])
def test_rejecting_or_moving_on_runs_nothing(proposed, wait_for, answer):
    proposed.send(answer)
    wait_for(lambda: proposed.cancel is None, 5)
    proposed.send("start")
    wait_for(lambda: proposed.cancel is None, 5)
    assert reminders(proposed) == [] and not proposed.chain.active


def test_a_plan_that_is_only_suggestions_runs_all_of_them_on_start(controller, wait_for, fake_ollama):
    controller.fetch_search = lambda q: (_ for _ in ()).throw(web.LookupFailed("nothing"))
    controller.read_research = lambda q: "x"
    fake_ollama.reply = [plan_json(("search", "networks", ""), ("search", "tcp basics", ""))]
    controller.send("help me prepare for my networks exam")
    wait_for(lambda: controller.proposed_plan and controller.cancel is None)
    assert any("my suggestion" in said for said in controller.speech.said)
    assert "Optional" not in controller.cards.get("plan").notice.message
    controller.send("start")
    wait_for(lambda: controller.chain.active or controller.cancel is None, 5)
    wait_for(lambda: not controller.chain.active and controller.cancel is None, 30)
    assert controller.chain.next >= 2


def test_the_start_button_runs_the_required_steps_and_start_all_the_rest(proposed, wait_for):
    labels = [label for label, _ in proposed.cards.get("plan").notice.actions]
    assert labels == ["Cancel", "Start", "Start all"]

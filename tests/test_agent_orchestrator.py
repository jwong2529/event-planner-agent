import asyncio
from datetime import datetime, timedelta

import pytest

from backend import config
from backend.agent import orchestrator, tools
from backend.models import ChatRequest, PlanHistoryEntry, UserProfile
from backend.services.calendar_service import calculate_shared_free_windows
from backend.services.event_service import CalendarProviderError, LocalCalendarProvider
from backend.services.google_calendar import GoogleCalendarProvider
from tests.agent_fixtures import (
    CITY, INDOOR, MUSEUM, NOW, OUTDOOR, PRIVATE, ScriptedGemini, iso, model_response, option, plan_script,
)


@pytest.fixture
def fictional_services(monkeypatch):
    async def city(_):
        return CITY
    async def places(*_, **__):
        return [INDOOR, MUSEUM, OUTDOOR]
    async def weather(*_, **__):
        return {"summary": "Clear, 5% chance of rain", "rain_likely": False, "error": None}

    monkeypatch.setattr(tools, "resolve_city", city)
    monkeypatch.setattr(tools, "search_venues", places)
    monkeypatch.setattr(tools, "get_hourly_forecast", weather)
    monkeypatch.setattr(tools, "get_participant_profiles", lambda _: [
        UserProfile(user_id="alice", email="alice@example.test", display_name=PRIVATE,
                    dietary_restrictions=["vegetarian"], budget_preference="$$"),
    ])
    monkeypatch.setattr(tools, "get_recent_plan_history", lambda *_, **__: [
        PlanHistoryEntry(history_id=PRIVATE, participant_ids=["alice", "bob"], venue_name=PRIVATE,
                         category="coffee", status="declined", feedback=PRIVATE, created_at=iso()),
    ])


CASES = [
    pytest.param(
        [((12, 0), (14, 0)), ((16, 0), (20, 0))], [option(INDOOR), option(MUSEUM)], "clear", 2,
        id="01-two-calendars-and-two-venues",
    ),
    pytest.param(
        [((10, 0), (14, 0)), ((16, 0), (18, 0)), ((17, 0), (22, 0))],
        [option(INDOOR), option(MUSEUM), option(OUTDOOR)], "clear", 3, id="02-three-participants",
    ),
    pytest.param(
        [((10, 0), (14, 0)), ((15, 30), (22, 0))], [option(MUSEUM, end=iso(hour=15, minute=30))],
        "clear", 1, id="03-exactly-ninety-minutes",
    ),
    pytest.param(
        [((10, 0), (14, 0)), ((15, 29), (22, 0))], [option(MUSEUM, end=iso(hour=15, minute=29))],
        "clear", 0, id="04-eighty-nine-minutes",
    ),
    pytest.param(
        [((11, 0), (13, 0))], [option(INDOOR, start=iso(hour=21), end=iso(hour=23))], "clear", 0,
        id="05-past-closing",
    ),
    pytest.param(
        [((10, 0), (22, 0))], [option(INDOOR)], "clear", 0, id="06-no-shared-window",
    ),
    pytest.param(
        [((12, 0), (13, 0))], [option(INDOOR, start=iso(day=8), end=iso(day=8, hour=16))], "clear", 0,
        id="07-outside-seven-days",
    ),
    pytest.param(
        [((10, 0), (12, 0)), ((19, 0), (22, 0))], [option(OUTDOOR, backup=MUSEUM), option(INDOOR)],
        "rain", 2, id="08-rain-with-indoor-backup",
    ),
    pytest.param(
        [((11, 0), (14, 0))], [option(OUTDOOR)], "rain", 0, id="09-rain-without-backup",
    ),
    pytest.param(
        [((11, 0), (14, 0)), ((17, 0), (22, 0))], [option(INDOOR)], "forecast-error", 0,
        id="10-forecast-outage",
    ),
    pytest.param(
        [((10, 0), (11, 0)), ((17, 0), (19, 0))], [option(INDOOR)], "places-empty", 0,
        id="11-places-empty",
    ),
    pytest.param(
        [((12, 30), (14, 0))], [option(INDOOR.model_copy(update={"place_id": "invented"}))], "clear", 0,
        id="12-invented-venue",
    ),
    pytest.param(
        [((13, 30), (14, 30))], [option(INDOOR)], "clear", 0, id="13-overlaps-busy-block",
    ),
    pytest.param(
        [((10, 15), (12, 30))], [option(INDOOR)], "calendar-error", 0, id="14-calendar-unavailable",
    ),
]


@pytest.mark.parametrize("busy, options, condition, count", CASES)
def test_fictional_calendar_scenarios(monkeypatch, fictional_services, busy, options, condition, count):
    busy_intervals = [
        (datetime.fromisoformat(iso(hour=start[0], minute=start[1])),
         datetime.fromisoformat(iso(hour=end[0], minute=end[1])))
        for start, end in busy
    ]
    requested_day_start = datetime.fromisoformat(iso(hour=10))
    requested_day_end = datetime.fromisoformat(iso(hour=22))
    windows = calculate_shared_free_windows(
        busy_intervals, requested_day_start, requested_day_end, CITY["timezone"],
    )

    def availability(participants, days_ahead, min_duration_minutes, event_timezone):
        assert len(participants) >= 2
        assert (days_ahead, min_duration_minutes, event_timezone) == (7, 90, CITY["timezone"])
        if condition == "calendar-error":
            raise CalendarProviderError(PRIVATE)
        return windows

    async def weather(*_args, location, **_kwargs):
        assert location is CITY
        if condition == "forecast-error":
            return {"error": PRIVATE, "rain_likely": False}
        return {"summary": "Rain" if condition == "rain" else "Clear",
                "rain_likely": condition == "rain", "error": None}

    async def no_places(*_, **__):
        return []

    monkeypatch.setattr(tools, "find_shared_free_windows", availability)
    monkeypatch.setattr(tools, "get_hourly_forecast", weather)
    if condition == "places-empty":
        monkeypatch.setattr(tools, "search_venues", no_places)
    participants = ["alice", "bob", "casey"] if len(busy) == 3 else ["alice", "bob"]
    script = plan_script(*options)
    emitted = []
    response = asyncio.run(orchestrator.run_agent_turn(
        ChatRequest(session_id="eval", participant_ids=participants, city="New York", message="Plan a hangout."),
        LocalCalendarProvider(), generate=script, now=NOW, emit=emitted.append,
    ))
    assert len(response.proposals) == count
    assert response.event_change is None
    assert all(step.status != "running" for step in response.steps)
    assert emitted[0].status == "running"
    assert emitted[-1].status in {"completed", "error"}
    assert PRIVATE not in response.model_dump_json()
    model_input = "\n".join(content.model_dump_json() for content in script.calls[-1]["contents"])
    assert PRIVATE not in model_input
    assert "vegetarian" in model_input and "declined" in model_input
    assert "alice@example.test" not in model_input
    for proposal in response.proposals:
        slot = proposal.time_window
        assert slot.duration_minutes >= 90
        assert any(window.start_iso <= slot.start_iso and slot.end_iso <= window.end_iso for window in windows)
        if condition == "rain" and proposal.venue.is_outdoor:
            assert proposal.rain_backup == MUSEUM


def test_manual_loop_preserves_model_content_and_handles_unknown_mutation(fictional_services):
    first = model_response(("cancel_event", {"event_id": PRIVATE}), ("get_participant_profiles", {}))
    script = ScriptedGemini(first, model_response(decision={"kind": "clarify", "reply": "Which event?"}))
    response = asyncio.run(orchestrator.run_agent_turn(
        ChatRequest(session_id="test", participant_ids=["alice", "bob"], message="Cancel anything."),
        generate=script, now=NOW,
    ))
    history = script.calls[1]["contents"]
    assert history[-2] is first.candidates[0].content
    assert history[-2].parts[0].thought_signature == b"mock-signature"
    assert history[-1].role == "user"
    results = [part.function_response for part in history[-1].parts]
    assert [result.id for result in results] == ["test-call-0", "test-call-1"]
    assert "error" in results[0].response
    assert response.steps[0].tool_result is None
    assert [step.tool_result for step in response.steps[1:]] == [result.response for result in results]
    assert response.steps[1].status == "error"
    assert response.steps[2].status == "completed"
    assert PRIVATE not in response.model_dump_json()
    assert response.event_change is None


def test_google_provider_selects_google_freebusy(monkeypatch, fictional_services):
    provider = GoogleCalendarProvider(organizer=None)
    monkeypatch.setattr(provider, "participant_emails", lambda ids: [f"{value}@example.test" for value in ids])
    window = calculate_shared_free_windows([], NOW, NOW + timedelta(days=7), CITY["timezone"])
    monkeypatch.setattr(provider, "find_shared_free_windows", lambda *_args, **_kwargs: window)
    def no_local(*_args, **_kwargs):
        pytest.fail("Google mode must use Google FreeBusy.")
    monkeypatch.setattr(tools, "find_shared_free_windows", no_local)
    script = ScriptedGemini(
        model_response(("find_shared_free_windows", {})),
        model_response(decision={"kind": "clarify", "reply": "What kind of venue?"}),
    )
    result = asyncio.run(orchestrator.run_agent_turn(
        ChatRequest(session_id="test", participant_ids=["alice", "bob"], city="New York", message="Plan."),
        provider, generate=script, now=NOW,
    ))
    assert "Google Calendar" in result.steps[1].detail
    assert "@example.test" not in str(script.calls)


def test_loop_limit_and_unconfigured_model(monkeypatch, fictional_services):
    monkeypatch.setattr(orchestrator, "MAX_ROUNDS", 2)
    script = ScriptedGemini(*[model_response(("get_participant_profiles", {}))] * 3)
    request = ChatRequest(session_id="test", participant_ids=["alice", "bob"], message="Plan.")
    assert "tool limit" in asyncio.run(orchestrator.run_agent_turn(request, generate=script, now=NOW)).reply
    assert len(script.calls) == 2
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    assert "isn’t configured" in asyncio.run(orchestrator.run_agent_turn(request)).reply


def test_follow_up_recovers_when_model_omits_fresh_preferences(monkeypatch, fictional_services):
    windows = calculate_shared_free_windows([], NOW, NOW + timedelta(days=7), CITY["timezone"])
    monkeypatch.setattr(tools, "find_shared_free_windows", lambda *args, **kwargs: windows)
    plan = model_response(decision={"kind": "plan", "options": [option(MUSEUM)]})
    script = ScriptedGemini(
        model_response(("find_shared_free_windows", {})),
        model_response(("search_venues", {"query": "museum"}),
                       ("get_hourly_forecast", {"start_iso": iso(), "end_iso": iso(hour=16)})),
        plan,
        model_response(("get_participant_profiles", {}), ("get_recent_plan_history", {})),
        plan,
    )
    request = ChatRequest(
        session_id="test", participant_ids=["alice", "bob"], city="New York", message="Try a museum instead.",
    )
    response = asyncio.run(orchestrator.run_agent_turn(
        request, generate=script, now=NOW,
        history=[("user", "Find a café."), ("model", "I found café options.")],
    ))
    assert len(response.proposals) == 1
    correction = script.calls[3]["contents"][-1].parts[0].text
    assert "get_participant_profiles" in correction and "get_recent_plan_history" in correction
    assert "find_shared_free_windows" not in correction

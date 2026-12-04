from datetime import datetime, timezone
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from backend import db
from backend.main import app
from backend.routers.calendar import get_calendar_provider
from backend.services import calendar_service, google_auth
from backend.services.event_service import CalendarProvider, CalendarProviderError
from backend.services.memory_service import get_recent_plan_history


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATABASE_URL", f"sqlite:///{tmp_path / 'planner.db'}")
    monkeypatch.setattr(google_auth, "configured", lambda: False)
    with TestClient(app) as test_client:
        yield test_client


def proposal(proposal_id="first"):
    return {
        "session_id": "test-session",
        "participant_ids": ["alice", "bob"],
        "proposal": {
            "proposal_id": proposal_id,
            "title": "Coffee",
            "time_window": {
                "start_iso": "2030-01-02T14:00:00-05:00",
                "end_iso": "2030-01-02T15:30:00-05:00",
                "duration_minutes": 90,
            },
            "venue": {
                "place_id": "cafe",
                "name": "Local Cafe",
                "neighborhood": "Downtown",
                "address": "123 Main St",
                "category": "cafe",
            },
            "weather_summary": "Clear",
            "rationale": "Fits both calendars",
        },
    }


def move_request(event_id):
    return {
        "event_id": event_id,
        "new_start_iso": "2030-01-03T14:00:00Z",
        "new_end_iso": "2030-01-03T15:30:00Z",
    }


def test_confirm_reschedule_cancel_and_retry(client):
    response = client.post("/api/calendar/confirm", json=proposal())
    assert response.status_code == 200
    confirmed = response.json()
    event_id = confirmed["event_id"]
    assert confirmed["status"] == "confirmed"
    assert confirmed["calendar_event_id"] == f"local-{event_id}"
    assert client.post("/api/calendar/confirm", json=proposal()).json() == confirmed

    response = client.patch("/api/calendar/reschedule", json=move_request(event_id))
    assert response.status_code == 200
    moved = response.json()
    assert moved["status"] == "rescheduled"
    assert moved["calendar_event_id"] == confirmed["calendar_event_id"]
    assert moved["start_iso"] == "2030-01-03T14:00:00+00:00"

    response = client.post("/api/calendar/cancel", json={"event_id": event_id})
    assert response.status_code == 200
    cancelled = response.json()
    assert cancelled["status"] == "cancelled"
    assert cancelled["start_iso"] == moved["start_iso"]
    assert client.post("/api/calendar/cancel", json={"event_id": event_id}).json() == cancelled
    assert client.patch("/api/calendar/reschedule", json=move_request(event_id)).status_code == 409
    history = get_recent_plan_history(["alice"])
    assert [(item.status, item.category) for item in history] == [
        ("cancelled", "cafe"),
        ("rescheduled", "cafe"),
        ("accepted", "cafe"),
    ]


def test_local_conflict_clears_after_cancellation(client):
    first = client.post("/api/calendar/confirm", json=proposal()).json()
    second = proposal("second")
    second["participant_ids"] = ["bob", "charlie"]
    assert client.post("/api/calendar/confirm", json=second).status_code == 409

    client.post("/api/calendar/cancel", json={"event_id": first["event_id"]})
    assert client.post("/api/calendar/confirm", json=second).status_code == 200


def test_provider_failure_leaves_original_event_and_allows_retry(client, monkeypatch):
    provider = Mock(spec=CalendarProvider)
    provider.create.return_value = "provider-event"
    provider.reschedule.side_effect = CalendarProviderError("upstream failed")
    monkeypatch.setitem(app.dependency_overrides, get_calendar_provider, lambda: provider)

    confirmed = client.post("/api/calendar/confirm", json=proposal()).json()
    move = move_request(confirmed["event_id"])
    assert client.patch("/api/calendar/reschedule", json=move).status_code == 502
    assert client.post("/api/calendar/confirm", json=proposal()).json() == confirmed
    provider.create.assert_called_once()

    provider.reschedule.side_effect = None
    response = client.patch("/api/calendar/reschedule", json=move)
    assert response.status_code == 200
    current, updated = provider.reschedule.call_args.args
    assert current.start_iso == confirmed["start_iso"]
    assert updated.calendar_event_id == "provider-event"


def test_invalid_times_and_unknown_events(client):
    payload = proposal()
    payload["proposal"]["time_window"]["end_iso"] = "2030-01-02T14:00:00"
    assert client.post("/api/calendar/confirm", json=payload).status_code == 422
    assert client.patch("/api/calendar/reschedule", json=move_request("unknown")).status_code == 404
    assert client.post("/api/calendar/cancel", json={"event_id": "unknown"}).status_code == 404


def test_cancel_failure_keeps_event_active(client, monkeypatch):
    provider = Mock(spec=CalendarProvider)
    provider.create.return_value = "provider-event"
    provider.cancel.side_effect = CalendarProviderError("upstream failed")
    monkeypatch.setitem(app.dependency_overrides, get_calendar_provider, lambda: provider)

    confirmed = client.post("/api/calendar/confirm", json=proposal()).json()
    cancellation = {"event_id": confirmed["event_id"], "reason": "Change of plans"}
    assert client.post("/api/calendar/cancel", json=cancellation).status_code == 502
    assert client.post("/api/calendar/confirm", json=proposal()).json() == confirmed

    provider.cancel.side_effect = None
    assert client.post("/api/calendar/cancel", json=cancellation).json()["status"] == "cancelled"
    event, reason = provider.cancel.call_args.args
    assert event.calendar_event_id == "provider-event"
    assert reason == "Change of plans"


def test_availability_uses_current_local_event_times(client, monkeypatch):
    class FixedDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2030, 1, 2, 5, tzinfo=timezone.utc).astimezone(tz)

    monkeypatch.setattr(calendar_service, "datetime", FixedDatetime)
    params = {
        "participant_ids": "alice,charlie",
        "event_timezone": "America/New_York",
        "days_ahead": 1,
    }
    event_id = client.post("/api/calendar/confirm", json=proposal()).json()["event_id"]
    response = client.get("/api/calendar/availability", params=params)
    assert response.status_code == 200
    assert response.json()["source"] == "local"
    assert [window["duration_minutes"] for window in response.json()["windows"]] == [240, 390]

    move = {
        "event_id": event_id,
        "new_start_iso": "2030-01-02T11:00:00-05:00",
        "new_end_iso": "2030-01-02T13:00:00-05:00",
    }
    assert client.patch("/api/calendar/reschedule", json=move).status_code == 200
    windows = client.get("/api/calendar/availability", params=params).json()["windows"]
    assert [window["duration_minutes"] for window in windows] == [540]

    assert client.post("/api/calendar/cancel", json={"event_id": event_id}).status_code == 200
    windows = client.get("/api/calendar/availability", params=params).json()["windows"]
    assert [window["duration_minutes"] for window in windows] == [720]
    assert client.get("/api/calendar/availability", params={**params, "event_timezone": "Bad/Zone"}).status_code == 422

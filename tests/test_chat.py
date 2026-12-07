import asyncio
import json
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from backend import db
from backend.agent import orchestrator, session_store, tools
from backend.main import app
from backend.models import AgentStepEvent, ChatRequest, ChatResponse
from backend.routers import chat as chat_router
from backend.services import calendar_service, event_service, google_auth, google_calendar
from tests.agent_fixtures import (
    CITY, INDOOR, MUSEUM, NOW, PRIVATE, ScriptedGemini, iso, model_response, option, plan_script,
)
from tests.test_google_calendar_integration import ALICE, BOB, google, sign_in


class FixedDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW.astimezone(tz)


@pytest.fixture
def local(monkeypatch, tmp_path):
    monkeypatch.setattr(db, "DATABASE_URL", f"sqlite:///{tmp_path / 'chat.db'}")
    monkeypatch.setattr(google_auth, "configured", lambda: False)
    with TestClient(app) as client:
        yield client


@pytest.fixture
def load_script(monkeypatch):
    for module in (calendar_service, event_service, google_calendar):
        monkeypatch.setattr(module, "datetime", FixedDatetime)

    async def city(_):
        return CITY
    async def places(*_, **__):
        return [INDOOR, MUSEUM]
    async def weather(*_, **__):
        return {"summary": "Clear", "rain_likely": False, "error": None}

    monkeypatch.setattr(tools, "resolve_city", city)
    monkeypatch.setattr(tools, "search_venues", places)
    monkeypatch.setattr(tools, "get_hourly_forecast", weather)

    def install(script):
        async def run(*args, **kwargs):
            return await orchestrator.run_agent_turn(*args, **kwargs, now=NOW, generate=script)
        monkeypatch.setattr(chat_router, "run_agent_turn", run)
        return script

    return install


def request(message="Plan a café or museum.", *, session="chat-test", participants=None):
    return {"session_id": session, "city": "New York", "message": message,
            "participant_ids": ["alice", "bob"] if participants is None else participants}


def approval(action_id, *, session="chat-test"):
    return {"session_id": session, "action_id": action_id}


def event_count():
    with db.get_connection() as conn:
        return conn.execute("SELECT COUNT(*) FROM scheduled_events").fetchone()[0]


def test_chat_create_reschedule_and_cancel_require_confirmation(local, load_script):
    load_script(plan_script(option(INDOOR), option(MUSEUM)))
    response = local.post("/api/chat", json=request()).json()
    assert len(response["proposals"]) == 2
    assert event_count() == 0
    action_id = response["proposals"][0]["proposal_id"]
    assert local.post("/api/chat/confirm", json=approval(action_id, session="other")).status_code == 404
    assert local.post("/api/chat/confirm", json=approval("invented")).status_code == 404
    approved = approval(action_id)
    created = local.post("/api/chat/confirm", json=approved).json()
    assert local.post("/api/chat/confirm", json=approved).json() == created
    assert event_count() == 1

    target_start, target_end = iso(day=2), iso(day=2, hour=16)
    script = load_script(ScriptedGemini(
        model_response(("find_scheduled_events", {"query": "cafe"})),
        model_response(decision={"kind": "reschedule", "event_ref": "event-1",
                                 "start_iso": target_start, "end_iso": target_end}),
    ))
    response = local.post("/api/chat", json=request("Move my café hangout to Wednesday at 2.")).json()
    change = response["event_change"]
    assert change["start_iso"] == created["start_iso"]
    assert change["new_time_window"]["start_iso"] == target_start
    model_input = script.calls[1]["contents"][-1].parts[0].function_response.response
    assert model_input["events"] == [{"event_ref": "event-1", "start_iso": created["start_iso"],
                                      "end_iso": created["end_iso"]}]
    assert session_store.list_local_events(session_store.session_scope("chat-test", None))[0].status == "confirmed"
    moved = local.post("/api/chat/confirm", json=approval(change["action_id"])).json()
    assert moved["status"] == "rescheduled" and moved["start_iso"] == target_start
    assert local.post("/api/chat/confirm", json=approval(change["action_id"])).json() == moved

    load_script(ScriptedGemini(
        model_response(("find_scheduled_events", {"query": "cafe"})),
        model_response(decision={"kind": "cancel", "event_ref": "event-1"}),
    ))
    response = local.post("/api/chat", json=request("Cancel the café hangout.")).json()
    assert response["event_change"]["kind"] == "cancel"
    assert session_store.list_local_events(session_store.session_scope("chat-test", None))[0].status == "rescheduled"
    cancelled = local.post("/api/chat/confirm", json=approval(response["event_change"]["action_id"])).json()
    assert cancelled["status"] == "cancelled"
    assert event_count() == 1


def test_follow_up_and_expired_preview(local, load_script, monkeypatch):
    load_script(plan_script(option(INDOOR)))
    preview = local.post("/api/chat", json=request()).json()["proposals"][0]
    follow_up = load_script(ScriptedGemini(model_response(decision={"kind": "clarify", "reply": "What time?"})))
    response = local.post("/api/chat", json=request("Try Saturday instead.")).json()
    assert response["reply"] == "What time?"
    context = follow_up.calls[0]["contents"]
    assert context[0].parts[0].text == "Plan a café or museum."
    assert INDOOR.name in context[1].parts[0].text
    assert "Try Saturday instead" in context[2].parts[0].text
    assert local.post("/api/chat/confirm", json=approval(preview["proposal_id"])).status_code == 404

    monkeypatch.setattr(session_store, "time", lambda: 1000)
    load_script(plan_script(option(MUSEUM)))
    preview = local.post("/api/chat", json=request()).json()["proposals"][0]
    monkeypatch.setattr(session_store, "time", lambda: 1000 + session_store.ACTION_LIFETIME)
    assert local.post("/api/chat/confirm", json=approval(preview["proposal_id"])).status_code == 404
    assert event_count() == 0


def test_google_stream_and_explicit_confirmation_use_existing_provider(google, load_script):
    upstream, alice, bob = google
    payload = request(participants=[ALICE, BOB])
    assert alice.post("/api/chat/stream", json=payload).status_code == 401
    sign_in(alice, upstream, ALICE)
    sign_in(bob, upstream, BOB)
    load_script(plan_script(option(INDOOR), option(MUSEUM)))
    stream = alice.post("/api/chat/stream", json=payload)
    frames = [json.loads(line) for line in stream.iter_lines()]
    assert stream.headers["content-type"].startswith("application/x-ndjson")
    assert frames[0]["step"]["status"] == "running"
    assert any(frame.get("step", {}).get("tool_name") == "find_shared_free_windows" for frame in frames)
    assert frames[-1]["type"] == "result"
    tool_steps = [frame["step"] for frame in frames if frame.get("step", {}).get("tool_result") is not None]
    assert tool_steps
    assert tool_steps == [step for step in frames[-1]["response"]["steps"] if step["tool_result"] is not None]
    availability = next(step for step in tool_steps if step["tool_name"] == "find_shared_free_windows")
    assert availability["tool_result"]["windows"]
    assert PRIVATE not in stream.text
    proposals = frames[-1]["response"]["proposals"]
    assert len(proposals) == 2
    assert {call[2] for call in upstream.calls if call[1].endswith("/freeBusy")} == {ALICE, BOB}
    assert not upstream.events and event_count() == 0

    action = approval(proposals[0]["proposal_id"])
    assert bob.post("/api/chat/confirm", json=action).status_code == 404
    upstream.busy[BOB] = {"busy": [{"start": iso(), "end": iso(hour=16)}]}
    conflict = alice.post("/api/chat/confirm", json=action)
    assert conflict.status_code == 409
    assert not upstream.events and event_count() == 0

    upstream.busy.clear()
    booked = alice.post("/api/chat/confirm", json=action)
    assert booked.status_code == 200
    assert booked.json()["participant_ids"] == [ALICE, BOB]
    assert len(upstream.events) == 1


def test_stale_cancel_cannot_cancel_a_moved_event(local, load_script):
    load_script(plan_script(option(INDOOR)))
    proposal = local.post("/api/chat", json=request()).json()["proposals"][0]
    created = local.post("/api/chat/confirm", json=approval(proposal["proposal_id"])).json()
    load_script(ScriptedGemini(
        model_response(("find_scheduled_events", {"query": "cafe"})),
        model_response(decision={"kind": "cancel", "event_ref": "event-1"}),
    ))
    changed = local.post("/api/chat", json=request("Cancel café.")).json()["event_change"]
    move = local.patch("/api/calendar/reschedule", json={
        "event_id": created["event_id"], "new_start_iso": iso(day=3), "new_end_iso": iso(day=3, hour=16),
    })
    assert move.status_code == 200
    assert local.post("/api/chat/confirm", json=approval(changed["action_id"])).status_code == 409


def test_chat_stream_emits_progress_before_turn_finishes(monkeypatch):
    async def check():
        release = asyncio.Event()

        async def run(payload, provider, emit):
            emit(AgentStepEvent(step_id=1, step="Plan", status="running", detail="Working"))
            await release.wait()
            return ChatResponse(session_id=payload.session_id, reply="Finished.")

        monkeypatch.setattr(chat_router, "_run_chat", run)
        stream = await chat_router.stream_chat(ChatRequest(**request()), event_service.LocalCalendarProvider())
        frames = stream.body_iterator
        assert json.loads(await asyncio.wait_for(anext(frames), 1))["type"] == "step"
        assert not release.is_set()
        release.set()
        assert json.loads(await asyncio.wait_for(anext(frames), 1))["type"] == "result"
        await frames.aclose()

    asyncio.run(check())


def test_stream_masks_unexpected_error(local, monkeypatch):
    async def unexpected(*_, **__):
        raise RuntimeError(PRIVATE)
    monkeypatch.setattr(chat_router, "_run_chat", unexpected)
    stream = local.post("/api/chat/stream", json=request())
    assert stream.json()["type"] == "error"
    assert PRIVATE not in stream.text

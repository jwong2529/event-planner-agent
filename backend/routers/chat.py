import asyncio
import json
from collections.abc import Callable
from contextlib import suppress
from functools import partial

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from backend.agent import session_store
from backend.agent.orchestrator import run_agent_turn
from backend.agent.tools import safe_chat_text
from backend.models import (
    AgentStepEvent, CancelEventRequest, ChatConfirmationRequest, ChatRequest, ChatResponse,
    ConfirmEventRequest, EventChangePreview, RescheduleEventRequest, ScheduledEvent,
)
from backend.routers.calendar import CalendarProvider, dispatch_confirmation
from backend.services import event_service
from backend.services.google_calendar import GoogleCalendarProvider

router = APIRouter(prefix="/api/chat", tags=["chat"])


def _owner_id(provider: CalendarProvider) -> str | None:
    return provider.organizer.user_id if isinstance(provider, GoogleCalendarProvider) else None


async def _run_chat(
    payload: ChatRequest, provider: CalendarProvider, emit: Callable[[AgentStepEvent], None] | None = None,
) -> ChatResponse:
    owner_id = _owner_id(provider)
    scope = session_store.session_scope(payload.session_id, owner_id)
    turn_id, history = await asyncio.to_thread(session_store.begin_turn, scope, payload)
    list_events = partial(event_service.list_google_events, owner_id) if owner_id else (
        partial(session_store.list_local_events, scope)
    )
    response = await run_agent_turn(payload, provider, history=history, list_events=list_events, emit=emit)
    message = safe_chat_text(payload.message, payload.participant_ids)
    reply = response.reply
    if response.proposals:
        reply += "\n" + "\n".join(
            f"Option {index}: {proposal.venue.name}, {proposal.time_window.start_iso} to {proposal.time_window.end_iso}."
            for index, proposal in enumerate(response.proposals, start=1)
        )
    saved = await asyncio.to_thread(
        session_store.finish_turn, scope, turn_id, payload.participant_ids, response,
        [*history, ("user", message), ("model", reply)],
    )
    if not saved:
        return ChatResponse(
            session_id=payload.session_id, reply="A newer chat request replaced this turn.", steps=response.steps,
        )
    return response


@router.post("", response_model=ChatResponse)
async def chat(payload: ChatRequest, provider: CalendarProvider):
    return await _run_chat(payload, provider)


@router.post("/stream")
async def stream_chat(payload: ChatRequest, provider: CalendarProvider):
    async def events():
        frames: asyncio.Queue[dict] = asyncio.Queue()

        def emit(step: AgentStepEvent):
            frames.put_nowait({"type": "step", "step": step.model_dump(mode="json")})

        async def run():
            try:
                response = await _run_chat(payload, provider, emit)
                frames.put_nowait({"type": "result", "response": response.model_dump(mode="json")})
            except Exception:
                frames.put_nowait({"type": "error", "message": "Planning is temporarily unavailable."})

        task = asyncio.create_task(run())
        try:
            while True:
                frame = await frames.get()
                yield json.dumps(frame) + "\n"
                if frame["type"] != "step":
                    break
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    return StreamingResponse(
        events(), media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@router.post("/confirm", response_model=ScheduledEvent)
def confirm_chat_action(payload: ChatConfirmationRequest, provider: CalendarProvider):
    owner_id = _owner_id(provider)
    scope = session_store.session_scope(payload.session_id, owner_id)
    try:
        kind, snapshot = session_store.get_pending_action(scope, payload.action_id)
        if kind == "create":
            confirmation = ConfirmEventRequest.model_validate_json(snapshot)
            result = dispatch_confirmation(confirmation, provider, require_future=True)
            if owner_id is None:
                session_store.remember_local_event(scope, payload.action_id, result.event_id)
            return result

        change = EventChangePreview.model_validate_json(snapshot)
        expected = (change.start_iso, change.end_iso)
        if kind == "reschedule" and change.new_time_window:
            slot = change.new_time_window
            result = event_service.reschedule_event(
                RescheduleEventRequest(
                    event_id=change.event_id, new_start_iso=slot.start_iso, new_end_iso=slot.end_iso,
                ),
                provider, owner_id=owner_id, expected_times=expected, require_future=True,
            )
            return result
        if kind == "cancel":
            return event_service.cancel_event(
                CancelEventRequest(event_id=change.event_id), provider, owner_id=owner_id, expected_times=expected,
            )
        raise LookupError("This chat preview is unavailable. Request a new preview.")
    except event_service.EventConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except event_service.CalendarProviderError:
        raise HTTPException(status_code=502, detail="Calendar could not complete the update.") from None
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    except ValueError:
        raise HTTPException(status_code=422, detail="Calendar could not validate this update.") from None

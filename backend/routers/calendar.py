from contextlib import contextmanager
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from backend.models import (
    CancelEventRequest,
    ConfirmEventRequest,
    RescheduleEventRequest,
    ScheduledEvent,
)
from backend.services import event_service

router = APIRouter(prefix="/api/calendar", tags=["calendar"])
CalendarProvider = Annotated[event_service.CalendarProvider, Depends(event_service.get_calendar_provider)]


@contextmanager
def _handle_event_errors():
    try:
        yield
    except event_service.EventConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except event_service.CalendarProviderError as exc:
        raise HTTPException(status_code=502, detail="The calendar provider could not complete the operation") from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/availability")
def get_availability(participant_ids: str):
    ids = [p.strip() for p in participant_ids.split(",") if p.strip()]
    return {"participant_ids": ids, "windows": []}


@router.post("/confirm", response_model=ScheduledEvent)
def confirm_event(payload: ConfirmEventRequest, provider: CalendarProvider):
    with _handle_event_errors():
        return event_service.confirm_event(payload, provider)


@router.patch("/reschedule", response_model=ScheduledEvent)
def reschedule_event(payload: RescheduleEventRequest, provider: CalendarProvider):
    with _handle_event_errors():
        return event_service.reschedule_event(payload, provider)


@router.post("/cancel", response_model=ScheduledEvent)
def cancel_event(payload: CancelEventRequest, provider: CalendarProvider):
    with _handle_event_errors():
        return event_service.cancel_event(payload, provider)

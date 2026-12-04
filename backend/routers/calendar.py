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
from backend.services.calendar_service import find_shared_free_windows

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
def get_availability(
    participant_ids: str,
    event_timezone: str = "UTC",
    days_ahead: int = 7,
    min_duration_minutes: int = 90,
):
    ids = list(dict.fromkeys(p.strip() for p in participant_ids.split(",") if p.strip()))
    with _handle_event_errors():
        windows = find_shared_free_windows(ids, days_ahead, min_duration_minutes, event_timezone)
    return {"participant_ids": ids, "windows": windows, "source": "local"}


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

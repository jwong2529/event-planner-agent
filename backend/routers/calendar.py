from contextlib import contextmanager
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from backend.models import (
    CancelEventRequest,
    ConfirmEventRequest,
    RescheduleEventRequest,
    ScheduledEvent,
)
from backend.services import event_service, google_auth
from backend.services.calendar_service import find_shared_free_windows
from backend.services.google_calendar import GoogleCalendarProvider
from backend.services.memory_service import (
    PreferenceExtractionError,
    extract_preferences_from_events,
    merge_extracted_preferences,
)

router = APIRouter(prefix="/api/calendar", tags=["calendar"])


def get_calendar_provider(request: Request) -> event_service.CalendarProvider:
    if google_auth.configured():
        return GoogleCalendarProvider(google_auth.require_account(request))
    return event_service.LocalCalendarProvider()


CalendarProvider = Annotated[event_service.CalendarProvider, Depends(get_calendar_provider)]


@contextmanager
def _handle_event_errors():
    try:
        yield
    except event_service.EventConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (event_service.CalendarProviderError, PreferenceExtractionError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/availability")
def get_availability(
    participant_ids: str,
    provider: CalendarProvider,
    event_timezone: str = "UTC",
    days_ahead: int = 7,
    min_duration_minutes: int = 90,
):
    ids = list(dict.fromkeys(p.strip() for p in participant_ids.split(",") if p.strip()))
    with _handle_event_errors():
        if isinstance(provider, GoogleCalendarProvider):
            windows = provider.find_shared_free_windows(ids, days_ahead, min_duration_minutes, event_timezone)
            return {"participant_ids": ids, "windows": windows, "source": "google"}
        windows = find_shared_free_windows(ids, days_ahead, min_duration_minutes, event_timezone)
        return {"participant_ids": ids, "windows": windows, "source": "local"}


@router.post("/confirm", response_model=ScheduledEvent)
def confirm_event(payload: ConfirmEventRequest, provider: CalendarProvider):
    with _handle_event_errors():
        return dispatch_confirmation(payload, provider)


def dispatch_confirmation(
    payload: ConfirmEventRequest, provider: event_service.CalendarProvider, *, require_future: bool = False,
) -> ScheduledEvent:
    if isinstance(provider, GoogleCalendarProvider):
        payload = payload.model_copy(update={"participant_ids": provider.participant_emails(payload.participant_ids)})
        return event_service.confirm_event(
            payload, provider, owner_id=provider.organizer.user_id, require_future=require_future,
        )
    return event_service.confirm_event(payload, provider, require_future=require_future)


@router.patch("/reschedule", response_model=ScheduledEvent)
def reschedule_event(payload: RescheduleEventRequest, provider: CalendarProvider):
    with _handle_event_errors():
        owner_id = provider.organizer.user_id if isinstance(provider, GoogleCalendarProvider) else None
        return event_service.reschedule_event(payload, provider, owner_id=owner_id)


@router.post("/cancel", response_model=ScheduledEvent)
def cancel_event(payload: CancelEventRequest, provider: CalendarProvider):
    with _handle_event_errors():
        owner_id = provider.organizer.user_id if isinstance(provider, GoogleCalendarProvider) else None
        return event_service.cancel_event(payload, provider, owner_id=owner_id)


@router.get("/events", response_model=list[ScheduledEvent])
def list_events(request: Request):
    account = google_auth.require_account(request)
    return event_service.list_google_events(account.user_id)


@router.post("/import-preferences")
def import_preferences(request: Request):
    account = google_auth.require_account(request)
    with _handle_event_errors():
        extracted = extract_preferences_from_events(GoogleCalendarProvider(account).history(), strict=True)
        return merge_extracted_preferences(account.user_id, extracted)

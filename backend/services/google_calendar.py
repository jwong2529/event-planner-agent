from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import httpx

from backend.models import ScheduledEvent, TimeWindow
from backend.services import google_auth
from backend.services.calendar_service import calculate_google_freebusy_windows
from backend.services.event_service import CalendarProviderError, EventConflict

API_ROOT = "https://www.googleapis.com/calendar/v3"
EVENTS = "/calendars/primary/events"


class GoogleCalendarProvider:
    def __init__(self, organizer: google_auth.GoogleAccount):
        self.organizer = organizer
        self._access_tokens: dict[str, str] = {}

    def _request(
        self, account: google_auth.GoogleAccount, method: str, path: str, *,
        allow_missing: bool = False, **kwargs,
    ) -> dict | None:
        try:
            if account.user_id not in self._access_tokens:
                self._access_tokens[account.user_id] = google_auth.refresh_access_token(account.refresh_token)
            response = httpx.request(
                method, API_ROOT + path,
                headers={"Authorization": f"Bearer {self._access_tokens[account.user_id]}"},
                timeout=10, **kwargs,
            )
            if allow_missing and response.status_code in (404, 410):
                return None
            response.raise_for_status()
            return response.json() if response.content else {}
        except google_auth.GoogleAuthError as exc:
            raise CalendarProviderError("A participant needs to reconnect Google Calendar.") from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise CalendarProviderError("Google Calendar could not complete the request.") from exc

    def _participants(self, participant_ids: list[str]) -> list[google_auth.GoogleAccount]:
        people = google_auth.connected_accounts(participant_ids)
        if self.organizer.user_id not in {person.user_id for person in people}:
            raise ValueError("Include your own connected Google account in the plan.")
        return people

    def participant_emails(self, participant_ids: list[str]) -> list[str]:
        return [person.email for person in self._participants(participant_ids)]

    def _freebusy(self, people: list[google_auth.GoogleAccount], start: datetime, end: datetime) -> dict:
        time_min, time_max = start.isoformat(), end.isoformat()
        calendars = {}
        for person in people:
            result = self._request(person, "POST", "/freeBusy", json={
                "timeMin": time_min, "timeMax": time_max, "items": [{"id": "primary"}],
            })
            returned = result.get("calendars", {})
            if len(returned) != 1:
                raise CalendarProviderError("Google Calendar did not return the requested calendar.")
            calendar = next(iter(returned.values()))
            if calendar.get("errors") or not isinstance(calendar.get("busy"), list):
                raise CalendarProviderError("Google Calendar could not read a participant's availability.")
            calendars[person.user_id] = calendar
        return {"timeMin": time_min, "timeMax": time_max, "calendars": calendars}

    def find_shared_free_windows(
        self, participant_ids: list[str], days_ahead: int = 7,
        min_duration_minutes: int = 90, event_timezone: str = "UTC",
    ) -> list[TimeWindow]:
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        if not 1 <= days_ahead <= 7 or min_duration_minutes < 1:
            raise ValueError("Specify one to seven days and a positive minimum duration")
        try:
            ZoneInfo(event_timezone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Use a valid IANA time zone, such as America/New_York") from exc
        people = self._participants(participant_ids)
        start = datetime.now(timezone.utc).replace(microsecond=0)
        response = self._freebusy(people, start, start + timedelta(days=days_ahead))
        return calculate_google_freebusy_windows(
            response, [person.user_id for person in people], event_timezone, min_duration_minutes
        )

    def _check_busy(
        self, people: list[google_auth.GoogleAccount], start: datetime, end: datetime,
    ) -> None:
        response = self._freebusy(people, start, end)
        for calendar in response["calendars"].values():
            for interval in calendar["busy"]:
                if _datetime(interval["start"]) < end and start < _datetime(interval["end"]):
                    raise EventConflict("A participant is busy on Google Calendar during that time.")

    def create(self, event: ScheduledEvent) -> str:
        people = self._participants(event.participant_ids)
        path = self._event_path(event.event_id)
        existing = self._request(self.organizer, "GET", path, allow_missing=True, params={
            "fields": "id,status,extendedProperties(private)",
        })
        if existing:
            marker = existing.get("extendedProperties", {}).get("private", {}).get("plannerEventId")
            if marker == event.event_id and existing.get("status") != "cancelled":
                return existing["id"]
            raise EventConflict("An event with this ID already exists in Google Calendar.")
        self._check_busy(people, _datetime(event.start_iso), _datetime(event.end_iso))
        created = self._request(self.organizer, "POST", EVENTS, params={"sendUpdates": "all"}, json={
            "id": event.event_id,
            "summary": event.title,
            "location": event.venue_name,
            **_event_times(event),
            "attendees": [
                {"email": person.email} for person in people if person.user_id != self.organizer.user_id
            ],
            "extendedProperties": {"private": {"plannerEventId": event.event_id}},
        })
        if not created.get("id"):
            raise CalendarProviderError("Google Calendar did not return an event ID.")
        return created["id"]

    def reschedule(self, current: ScheduledEvent, updated: ScheduledEvent) -> None:
        people = self._participants(current.participant_ids)
        path = self._event_path(current.calendar_event_id)
        remote = self._request(self.organizer, "GET", path, params={"fields": "iCalUID,start,end,status"})
        if remote.get("status") == "cancelled" or not remote.get("iCalUID"):
            raise EventConflict("This event is no longer active in Google Calendar.")
        start, end = _datetime(updated.start_iso), _datetime(updated.end_iso)
        old_start = _datetime(remote["start"]["dateTime"])
        old_end = _datetime(remote["end"]["dateTime"])
        if (start, end) == (old_start, old_end):
            return
        self._check_move(people, start, end, old_start, old_end, remote["iCalUID"])
        self._request(self.organizer, "PATCH", path, params={"sendUpdates": "all"}, json=_event_times(updated))

    def check_reschedule_availability(self, current: ScheduledEvent, updated: ScheduledEvent) -> None:
        people = self._participants(current.participant_ids)
        path = self._event_path(current.calendar_event_id)
        remote = self._request(self.organizer, "GET", path, params={"fields": "iCalUID,start,end,status"})
        if remote.get("status") == "cancelled" or not remote.get("iCalUID"):
            raise EventConflict("This event is no longer active in Google Calendar.")
        self._check_move(
            people, _datetime(updated.start_iso), _datetime(updated.end_iso),
            _datetime(remote["start"]["dateTime"]), _datetime(remote["end"]["dateTime"]), remote["iCalUID"],
        )

    def _check_move(
        self, people: list[google_auth.GoogleAccount], start: datetime, end: datetime,
        old_start: datetime, old_end: datetime, event_uid: str,
    ) -> None:
        if start < old_end and old_start < end:
            # FreeBusy merges busy blocks. Read minimal event metadata to exclude the
            # current event and its invite copies without hiding other commitments.
            self._check_move_conflicts(people, start, end, event_uid)
        else:
            self._check_busy(people, start, end)

    def _check_move_conflicts(
        self, people: list[google_auth.GoogleAccount], start: datetime, end: datetime, event_uid: str,
    ) -> None:
        for person in people:
            events = self._list_events(
                person, start, end, "items(iCalUID,status,transparency,attendees(self,responseStatus))",
            )
            for event in events:
                if event.get("iCalUID") == event_uid or event.get("status") == "cancelled":
                    continue
                if event.get("transparency") == "transparent":
                    continue
                if any(a.get("self") and a.get("responseStatus") == "declined"
                       for a in event.get("attendees", [])):
                    continue
                raise EventConflict("A participant is busy on Google Calendar during that time.")

    def cancel(self, event: ScheduledEvent, reason: str | None) -> None:
        self._request(
            self.organizer, "DELETE", self._event_path(event.calendar_event_id),
            allow_missing=True, params={"sendUpdates": "all"},
        )

    def history(self) -> list[dict]:
        end = datetime.now(timezone.utc).replace(microsecond=0)
        return self._list_events(
            self.organizer, end - timedelta(days=90), end, "items(summary,visibility,status)",
        )

    def _list_events(
        self, account: google_auth.GoogleAccount, start: datetime, end: datetime, fields: str,
    ) -> list[dict]:
        params = {
            "timeMin": start.isoformat(), "timeMax": end.isoformat(),
            "singleEvents": "true", "fields": f"nextPageToken,{fields}",
        }
        items = []
        while True:
            response = self._request(account, "GET", EVENTS, params=params)
            items.extend(response.get("items", []))
            page_token = response.get("nextPageToken")
            if not page_token:
                return items
            params["pageToken"] = page_token

    @staticmethod
    def _event_path(event_id: str | None) -> str:
        if not event_id:
            raise CalendarProviderError("This event has no Google Calendar ID.")
        return f"{EVENTS}/{quote(event_id, safe='')}"


def _datetime(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _event_times(event: ScheduledEvent) -> dict:
    return {"start": {"dateTime": event.start_iso}, "end": {"dateTime": event.end_iso}}

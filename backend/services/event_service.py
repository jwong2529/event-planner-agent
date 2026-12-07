import json
from collections.abc import Iterator
from datetime import datetime, timezone
from sqlite3 import Connection
from typing import Protocol
from uuid import NAMESPACE_URL, uuid5

from backend.db import get_connection
from backend.models import CancelEventRequest, ConfirmEventRequest, RescheduleEventRequest, ScheduledEvent, TimeWindow
from backend.services.memory_service import record_plan_history


class EventConflict(ValueError):
    pass


class CalendarProviderError(RuntimeError):
    """A calendar provider could not complete the operation."""


class CalendarProvider(Protocol):
    def create(self, event: ScheduledEvent) -> str: ...

    def reschedule(self, current: ScheduledEvent, updated: ScheduledEvent) -> None: ...

    def cancel(self, event: ScheduledEvent, reason: str | None) -> None: ...


class LocalCalendarProvider:
    """Use SQLite as the calendar for local development."""

    def create(self, event: ScheduledEvent) -> str:
        return f"local-{event.event_id}"

    def reschedule(self, current: ScheduledEvent, updated: ScheduledEvent) -> None:
        pass

    def cancel(self, event: ScheduledEvent, reason: str | None) -> None:
        pass


def _parse_timestamp(value: str) -> datetime:
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    try:
        timestamp = datetime.fromisoformat(value)
    except ValueError:
        raise ValueError("Event times must be ISO timestamps with a UTC offset") from None
    if timestamp.utcoffset() is None:
        raise ValueError("Event times must be ISO timestamps with a UTC offset")
    return timestamp


def _validate_times(start_iso: str, end_iso: str) -> tuple[str, str]:
    start, end = _parse_timestamp(start_iso), _parse_timestamp(end_iso)
    if start.astimezone(timezone.utc) >= end.astimezone(timezone.utc):
        raise ValueError("Event end must follow its start")
    return start.isoformat(), end.isoformat()


def _read_event(conn: Connection, event_id: str) -> ScheduledEvent | None:
    row = conn.execute("SELECT * FROM scheduled_events WHERE event_id = ?", (event_id,)).fetchone()
    if row is None:
        return None
    values = dict(row)
    values["participant_ids"] = json.loads(values["participant_ids"])
    return ScheduledEvent.model_validate(values)


def _event_owner(conn: Connection, event_id: str) -> str | None:
    row = conn.execute("SELECT user_id FROM google_event_owners WHERE event_id = ?", (event_id,)).fetchone()
    return row["user_id"] if row else None


def _read_owned_event(conn: Connection, event_id: str, owner_id: str | None) -> ScheduledEvent:
    event = _read_event(conn, event_id)
    if event is None or _event_owner(conn, event_id) != owner_id:
        raise LookupError("Event not found")
    return event


def _active_busy_intervals(
    conn: Connection, participants: set[str], exclude_event_id: str = ""
) -> Iterator[tuple[datetime, datetime]]:
    aliases = {value.lower() if "@" in value else value for value in participants}
    for person in conn.execute("SELECT user_id, email FROM users"):
        if person["user_id"] in aliases or person["email"].lower() in aliases:
            aliases.update((person["user_id"], person["email"].lower()))
    rows = conn.execute(
        """
        SELECT participant_ids, start_iso, end_iso FROM scheduled_events
        WHERE event_id != ? AND status IN ('confirmed', 'rescheduled')
        """,
        (exclude_event_id,),
    )
    for row in rows:
        if any(
            (value.lower() if "@" in value else value) in aliases
            for value in json.loads(row["participant_ids"])
        ):
            yield _parse_timestamp(row["start_iso"]), _parse_timestamp(row["end_iso"])


def get_local_busy_intervals(participant_ids: list[str]) -> list[tuple[datetime, datetime]]:
    with get_connection() as conn:
        return list(_active_busy_intervals(conn, set(participant_ids)))


def _ensure_available(conn: Connection, event: ScheduledEvent) -> None:
    start, end = _parse_timestamp(event.start_iso), _parse_timestamp(event.end_iso)
    for busy_start, busy_end in _active_busy_intervals(conn, set(event.participant_ids), event.event_id):
        if start < busy_end and busy_start < end:
            raise EventConflict("A participant already has an event during that time")


def _record_event_change(
    conn: Connection, event: ScheduledEvent, *, category: str | None = None
) -> None:
    acceptance_id = f"{event.event_id}:accepted"
    if event.status == "confirmed":
        record_plan_history(
            event.participant_ids, event.venue_name, category or "unknown", "accepted",
            history_id=acceptance_id, connection=conn,
        )
        return

    # Events created before lifecycle logging may have no acceptance entry.
    accepted = conn.execute(
        "SELECT category FROM plan_history WHERE history_id = ?", (acceptance_id,)
    ).fetchone()
    record_plan_history(
        event.participant_ids, event.venue_name, accepted["category"] if accepted else "unknown",
        event.status, connection=conn,
    )


def confirm_event(
    payload: ConfirmEventRequest, provider: CalendarProvider, *, owner_id: str | None = None,
    require_future: bool = False,
) -> ScheduledEvent:
    proposal = payload.proposal
    participants = list(dict.fromkeys(participant.strip() for participant in payload.participant_ids))
    if "" in participants or len(participants) < 2:
        raise ValueError("At least two distinct participant IDs are required")
    if not payload.session_id.strip() or not proposal.proposal_id.strip():
        raise ValueError("Session and proposal IDs are required")
    start, end = _validate_times(proposal.time_window.start_iso, proposal.time_window.end_iso)
    event_key = [payload.session_id, proposal.proposal_id]
    if owner_id is not None:
        event_key.insert(0, owner_id)
    event = ScheduledEvent(
        event_id=uuid5(NAMESPACE_URL, json.dumps(event_key)).hex,
        title=proposal.title,
        participant_ids=participants,
        start_iso=start,
        end_iso=end,
        venue_name=proposal.venue.name,
        neighborhood=proposal.venue.neighborhood,
    )

    with get_connection() as conn:
        # Serialize the conflict check and write with other event mutations.
        conn.execute("BEGIN IMMEDIATE")
        existing = _read_event(conn, event.event_id)
        if existing is not None:
            if _event_owner(conn, event.event_id) != owner_id:
                raise LookupError("Event not found")
            if set(existing.participant_ids) != set(participants):
                raise EventConflict("This proposal is already associated with different participants")
            return existing
        if require_future:
            _ensure_future(start)
        _ensure_available(conn, event)
        event.calendar_event_id = provider.create(event)
        values = event.model_dump()
        values["participant_ids"] = json.dumps(participants)
        conn.execute(
            """
            INSERT INTO scheduled_events (
                event_id, calendar_event_id, title, participant_ids, start_iso, end_iso,
                venue_name, neighborhood, status
            ) VALUES (
                :event_id, :calendar_event_id, :title, :participant_ids, :start_iso, :end_iso,
                :venue_name, :neighborhood, :status
            )
            """,
            values,
        )
        if owner_id is not None:
            conn.execute("INSERT INTO google_event_owners VALUES (?, ?)", (event.event_id, owner_id))
        _record_event_change(conn, event, category=proposal.venue.category)
    return event


def reschedule_event(
    payload: RescheduleEventRequest, provider: CalendarProvider, *, owner_id: str | None = None,
    expected_times: tuple[str, str] | None = None,
    require_future: bool = False,
) -> ScheduledEvent:
    start, end = _validate_times(payload.new_start_iso, payload.new_end_iso)
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        current = _read_owned_event(conn, payload.event_id, owner_id)
        if current.status == "cancelled":
            raise EventConflict("A cancelled event cannot be rescheduled")
        if _parse_timestamp(current.start_iso) == _parse_timestamp(start) and (
            _parse_timestamp(current.end_iso) == _parse_timestamp(end)
        ):
            return current
        _ensure_current_times(current, expected_times)
        if require_future:
            _ensure_future(start)
        updated = current.model_copy(update={"start_iso": start, "end_iso": end, "status": "rescheduled"})
        _ensure_available(conn, updated)
        provider.reschedule(current, updated)
        conn.execute(
            "UPDATE scheduled_events SET start_iso = ?, end_iso = ?, status = ? WHERE event_id = ?",
            (start, end, updated.status, updated.event_id),
        )
        _record_event_change(conn, updated)
    return updated


def cancel_event(
    payload: CancelEventRequest, provider: CalendarProvider, *, owner_id: str | None = None,
    expected_times: tuple[str, str] | None = None,
) -> ScheduledEvent:
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        event = _read_owned_event(conn, payload.event_id, owner_id)
        if event.status != "cancelled":
            _ensure_current_times(event, expected_times)
            provider.cancel(event, payload.reason)
            event.status = "cancelled"
            conn.execute(
                "UPDATE scheduled_events SET status = ? WHERE event_id = ?", (event.status, event.event_id)
            )
            _record_event_change(conn, event)
    return event


def _ensure_current_times(event: ScheduledEvent, expected: tuple[str, str] | None) -> None:
    if expected is not None and (event.start_iso, event.end_iso) != expected:
        raise EventConflict("This event changed after the preview. Request a new preview.")


def _ensure_future(start_iso: str) -> None:
    if _parse_timestamp(start_iso) <= datetime.now(timezone.utc):
        raise EventConflict("This time has already started. Request a new preview.")


def preview_reschedule(current: ScheduledEvent, window: TimeWindow, provider: CalendarProvider) -> None:
    """Read-only preview check. The confirmed write repeats conflict checks."""
    from backend.services.google_calendar import GoogleCalendarProvider

    start, end = _validate_times(window.start_iso, window.end_iso)
    updated = current.model_copy(update={"start_iso": start, "end_iso": end})
    with get_connection() as conn:
        _ensure_available(conn, updated)
    if isinstance(provider, GoogleCalendarProvider):
        provider.check_reschedule_availability(current, updated)


def list_google_events(owner_id: str) -> list[ScheduledEvent]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT e.event_id FROM scheduled_events e JOIN google_event_owners o USING (event_id)
            WHERE o.user_id = ? ORDER BY e.created_at DESC, e.rowid DESC
            """,
            (owner_id,),
        ).fetchall()
        return [_read_event(conn, row["event_id"]) for row in rows]

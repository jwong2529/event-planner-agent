from collections.abc import Iterable
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from backend.models import TimeWindow
from backend.services.event_service import get_local_busy_intervals


def calculate_google_freebusy_windows(
    response: dict,
    calendar_ids: Iterable[str],
    event_timezone: str,
    min_duration_minutes: int = 90,
) -> list[TimeWindow]:
    """Calculate shared windows from a FreeBusy response for explicit calendar IDs."""
    expected_ids = set(calendar_ids)
    if not expected_ids:
        raise ValueError("At least one calendar ID is required")

    calendars = response.get("calendars")
    if not isinstance(calendars, dict):
        raise ValueError("Google FreeBusy response is missing calendar results")

    busy_intervals = []
    for calendar_id in expected_ids:
        calendar = calendars.get(calendar_id)
        if not isinstance(calendar, dict) or calendar.get("errors"):
            raise ValueError("Google FreeBusy could not read a requested calendar")
        busy = calendar.get("busy")
        if not isinstance(busy, list):
            raise ValueError("Google FreeBusy response is missing busy intervals")
        try:
            busy_intervals.extend(
                (_parse_google_timestamp(block["start"]), _parse_google_timestamp(block["end"]))
                for block in busy
            )
        except (KeyError, TypeError, ValueError):
            raise ValueError("Google FreeBusy returned an invalid busy interval") from None

    try:
        range_start = _parse_google_timestamp(response["timeMin"])
        range_end = _parse_google_timestamp(response["timeMax"])
    except (KeyError, TypeError, ValueError):
        raise ValueError("Google FreeBusy returned an invalid query range") from None

    return calculate_shared_free_windows(
        busy_intervals, range_start, range_end, event_timezone, min_duration_minutes
    )


def _parse_google_timestamp(value: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError("Expected a Google FreeBusy timestamp string")
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    return _as_utc(datetime.fromisoformat(value))


def _as_utc(value: datetime) -> datetime:
    if value.utcoffset() is None:
        raise ValueError("Calendar timestamps must include a time zone")
    return value.astimezone(timezone.utc)


def calculate_shared_free_windows(
    busy_intervals: Iterable[tuple[datetime, datetime]],
    range_start: datetime,
    range_end: datetime,
    event_timezone: str,
    min_duration_minutes: int = 90,
) -> list[TimeWindow]:
    """Find shared gaps from all participants' busy blocks within local planning hours."""
    start_utc, end_utc = _as_utc(range_start), _as_utc(range_end)
    if start_utc >= end_utc or min_duration_minutes <= 0:
        raise ValueError("Expected an increasing date range and a positive minimum duration")

    try:
        city_zone = ZoneInfo(event_timezone)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError("Use a valid IANA time zone, such as America/New_York") from exc
    busy = sorted((_as_utc(start), _as_utc(end)) for start, end in busy_intervals)
    if any(start >= end for start, end in busy):
        raise ValueError("Busy intervals must have increasing timestamps")

    windows = []
    day = start_utc.astimezone(city_zone).date()
    last_day = end_utc.astimezone(city_zone).date()
    minimum = timedelta(minutes=min_duration_minutes)
    while day <= last_day:
        opening = _as_utc(datetime.combine(day, time(10), city_zone))
        closing = _as_utc(datetime.combine(day, time(22), city_zone))
        cursor, day_end = max(start_utc, opening), min(end_utc, closing)

        # Moving the cursor to the latest end implicitly merges overlapping blocks.
        for busy_start, busy_end in busy:
            if busy_end <= cursor:
                continue
            if busy_start >= day_end or cursor >= day_end:
                break
            if busy_start - cursor >= minimum:
                windows.append(_time_window(cursor, busy_start, city_zone))
            cursor = max(cursor, busy_end)

        if day_end - cursor >= minimum:
            windows.append(_time_window(cursor, day_end, city_zone))
        day += timedelta(days=1)

    return windows


def _time_window(start: datetime, end: datetime, city_zone: ZoneInfo) -> TimeWindow:
    return TimeWindow(
        start_iso=start.astimezone(city_zone).isoformat(),
        end_iso=end.astimezone(city_zone).isoformat(),
        duration_minutes=(end - start) // timedelta(minutes=1),
    )


def find_shared_free_windows(
    participant_ids: list[str],
    days_ahead: int = 7,
    min_duration_minutes: int = 90,
    event_timezone: str = "UTC",
) -> list[TimeWindow]:
    """Find shared availability based on events scheduled in this app."""
    ids = list(dict.fromkeys(participant.strip() for participant in participant_ids))
    if "" in ids or len(ids) < 2:
        raise ValueError("At least two distinct participant IDs are required")
    if not 1 <= days_ahead <= 7 or min_duration_minutes < 1:
        raise ValueError("Specify one to seven days and a positive minimum duration")

    start = datetime.now(timezone.utc)
    return calculate_shared_free_windows(
        get_local_busy_intervals(ids),
        start,
        start + timedelta(days=days_ahead),
        event_timezone,
        min_duration_minutes,
    )

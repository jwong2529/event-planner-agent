from datetime import datetime, timezone

import pytest

from backend.services.calendar_service import (
    calculate_google_freebusy_windows,
    calculate_shared_free_windows,
)


def dt(value: str) -> datetime:
    return datetime.fromisoformat(value)


def test_shared_window_between_overlapping_and_touching_busy_blocks():
    busy = [
        (dt("2026-12-02T15:00Z"), dt("2026-12-02T16:00Z")),
        (dt("2026-12-02T10:30-05:00"), dt("2026-12-02T11:30-05:00")),
        (dt("2026-12-02T18:00Z"), dt("2026-12-02T23:00Z")),
        (dt("2026-12-02T23:00Z"), dt("2026-12-03T04:00Z")),
    ]

    windows = calculate_shared_free_windows(
        reversed(busy), dt("2026-12-02T05:00Z"), dt("2026-12-03T05:00Z"), "America/New_York"
    )

    assert [window.model_dump() for window in windows] == [
        {
            "start_iso": "2026-12-02T11:30:00-05:00",
            "end_iso": "2026-12-02T13:00:00-05:00",
            "duration_minutes": 90,
        }
    ]


def test_shared_windows_use_local_hours_across_daylight_saving_change():
    windows = calculate_shared_free_windows(
        [], dt("2026-03-07T17:00Z"), dt("2026-03-08T16:00Z"), "America/New_York"
    )

    assert [(window.start_iso, window.end_iso) for window in windows] == [
        ("2026-03-07T12:00:00-05:00", "2026-03-07T22:00:00-05:00"),
        ("2026-03-08T10:00:00-04:00", "2026-03-08T12:00:00-04:00"),
    ]


def test_all_day_busy_block_and_short_gap_leave_no_shared_window():
    windows = calculate_shared_free_windows(
        [(dt("2026-12-02T00:00Z"), dt("2026-12-03T20:31Z"))],
        dt("2026-12-02T00:00Z"),
        dt("2026-12-04T00:00Z"),
        "UTC",
    )

    assert windows == []


def test_rejects_busy_timestamps_without_a_timezone():
    with pytest.raises(ValueError, match="must include a time zone"):
        calculate_shared_free_windows(
            [(dt("2026-12-02T13:00"), dt("2026-12-02T14:00Z"))],
            datetime(2026, 12, 2, tzinfo=timezone.utc),
            datetime(2026, 12, 3, tzinfo=timezone.utc),
            "UTC",
        )


@pytest.fixture
def google_freebusy_response():
    return {
        "kind": "calendar#freeBusy",
        "timeMin": "2026-12-02T15:00:00Z",
        "timeMax": "2026-12-03T03:00:00Z",
        "calendars": {
            "a@example.com": {
                "busy": [{"start": "2026-12-02T15:00:00Z", "end": "2026-12-02T16:00:00Z"}]
            },
            "b@example.com": {
                "busy": [
                    {"start": "2026-12-02T10:30:00-05:00", "end": "2026-12-02T11:30:00-05:00"},
                    {"start": "2026-12-02T18:00:00Z", "end": "2026-12-03T03:00:00Z"},
                ]
            },
            "c@example.com": {"busy": []},
        },
    }


def test_google_freebusy_response_produces_shared_window(google_freebusy_response):
    windows = calculate_google_freebusy_windows(
        google_freebusy_response,
        ["a@example.com", "b@example.com", "c@example.com"],
        "America/New_York",
    )

    assert [window.model_dump() for window in windows] == [
        {
            "start_iso": "2026-12-02T11:30:00-05:00",
            "end_iso": "2026-12-02T13:00:00-05:00",
            "duration_minutes": 90,
        }
    ]


@pytest.mark.parametrize("calendar_result", [None, {"errors": [{"reason": "notFound"}], "busy": []}])
def test_google_freebusy_rejects_missing_or_failed_calendar(google_freebusy_response, calendar_result):
    calendars = google_freebusy_response["calendars"]
    calendars.pop("c@example.com")
    if calendar_result is not None:
        calendars["c@example.com"] = calendar_result

    with pytest.raises(ValueError, match="could not read a requested calendar"):
        calculate_google_freebusy_windows(
            google_freebusy_response, ["a@example.com", "c@example.com"], "America/New_York"
        )

import json
from datetime import datetime, timedelta, timezone

from google.genai import types

from backend.models import VenueOption

NOW = datetime(2031, 1, 13, 13, tzinfo=timezone.utc)
CITY = {"name": "New York City", "admin1": "New York", "country": "United States",
        "country_code": "US", "timezone": "America/New_York", "latitude": 40.71, "longitude": -74.0}
INDOOR = VenueOption(
    place_id="cafe", name="Fictional Hudson Café", category="cafe", neighborhood="Downtown",
    address="101 Fictional St, New York, NY", price_level="$",
)
MUSEUM = VenueOption(
    place_id="museum", name="Fictional Local Museum", category="museum", neighborhood="Downtown",
    address="202 Fictional St, New York, NY", price_level="$$",
)
OUTDOOR = VenueOption(
    place_id="park", name="Fictional Meadow Park", category="park", neighborhood="Downtown",
    address="303 Fictional St, New York, NY", is_outdoor=True,
)
PRIVATE = "SENTINEL_PRIVATE_CALENDAR_INFORMATION"


def iso(day=1, hour=14, minute=0):
    return (NOW.date() + timedelta(days=day)).isoformat() + f"T{hour:02d}:{minute:02d}:00-05:00"


def model_response(*calls, decision=None):
    if decision is not None:
        parts = [types.Part(text=json.dumps(decision))]
    else:
        parts = [
            types.Part(
                function_call=types.FunctionCall(name=name, args=args, id=f"test-call-{index}"),
                thought_signature=b"mock-signature" if index == 0 else None,
            )
            for index, (name, args) in enumerate(calls)
        ]
    return types.GenerateContentResponse(candidates=[
        types.Candidate(content=types.Content(role="model", parts=parts))
    ])


class ScriptedGemini:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.calls = []

    async def __call__(self, **kwargs):
        self.calls.append(kwargs)
        return next(self.responses)


def option(venue, start=None, end=None, backup=None):
    return {
        "place_id": venue.place_id, "start_iso": start or iso(), "end_iso": end or iso(hour=16),
        "title": venue.category.title(), "rationale": "Fits the group's fictional preferences.",
        "backup_place_id": backup.place_id if backup else None,
    }


def plan_script(*options):
    slots = list(dict.fromkeys((option["start_iso"], option["end_iso"]) for option in options))
    return ScriptedGemini(
        model_response(
            ("find_shared_free_windows", {}),
            ("get_participant_profiles", {}),
            ("get_recent_plan_history", {}),
        ),
        model_response(
            ("search_venues", {"query": "museums, cafés, and parks downtown"}),
            *(("get_hourly_forecast", {"start_iso": start, "end_iso": end}) for start, end in slots),
        ),
        model_response(decision={"kind": "plan", "options": list(options)}),
    )

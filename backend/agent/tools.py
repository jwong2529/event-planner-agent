import asyncio
import re
from collections.abc import Callable
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from google.genai import types
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from backend.models import ChatRequest, ScheduledEvent, TimeWindow, VenueOption
from backend.services import event_service, google_auth
from backend.services.calendar_service import find_shared_free_windows
from backend.services.google_calendar import GoogleCalendarProvider
from backend.services.memory_service import get_participant_profiles, get_recent_plan_history
from backend.services.places_service import PlacesUnavailable, search_venues
from backend.services.weather_service import get_hourly_forecast, resolve_city


class ToolError(ValueError):
    """A safe message the model can use to recover from a tool failure."""


class NoArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class CityArguments(NoArguments):
    city: str = Field(default="", max_length=160)


class QueryArguments(NoArguments):
    query: str = Field(min_length=1, max_length=120)


class EventArguments(NoArguments):
    query: str = Field(default="", max_length=120)


class SlotArguments(NoArguments):
    start_iso: str
    end_iso: str


# Only these read operations can be dispatched by the model.
TOOL_REGISTRY = {
    "find_shared_free_windows": (
        CityArguments, "Find shared free windows for the selected group in the next seven days. "
        "Supply a city only when the app's city field is blank.",
    ),
    "get_participant_profiles": (NoArguments, "Read the selected group's planning preferences."),
    "get_recent_plan_history": (NoArguments, "Read recent hangout outcomes for the selected group."),
    "search_venues": (QueryArguments, "Search the resolved city for a venue or activity category."),
    "get_hourly_forecast": (SlotArguments, "Check weather for a specific slot inside a shared window."),
    "find_scheduled_events": (
        EventArguments, "Look up active events in this planner. A query matches part of the event "
        "title or venue locally. Omit it to look up events by their times.",
    ),
}

GEMINI_TOOLS = [types.Tool(function_declarations=[
    types.FunctionDeclaration(name=name, description=description, parameters_json_schema=args.model_json_schema())
    for name, (args, description) in TOOL_REGISTRY.items()
])]

TIME_ZONE_HINT = "Use ISO timestamps with a UTC offset."


def safe_chat_text(value: str, participant_ids: list[str]) -> str:
    cleaned = re.sub(r"https?://\S+|[\w.+-]+@[\w.-]+", "[redacted]", value, flags=re.IGNORECASE)
    for participant in participant_ids:
        if participant and "@" not in participant:
            cleaned = re.sub(
                rf"(?<![\w-]){re.escape(participant)}(?![\w-])", "[participant]", cleaned, flags=re.IGNORECASE,
            )
    return cleaned


def parse_timestamp(value: str) -> datetime:
    try:
        result = datetime.fromisoformat(value)
    except ValueError:
        raise ToolError(TIME_ZONE_HINT) from None
    if result.utcoffset() is None:
        raise ToolError(TIME_ZONE_HINT)
    return result


class TurnTools:
    def __init__(
        self, request: ChatRequest, provider: event_service.CalendarProvider, now: datetime,
        list_events: Callable[[], list[ScheduledEvent]],
    ):
        self.request = request
        self.provider = provider
        self.now = now
        self.list_events = list_events
        self.participants: list[str] | None = None
        self.city = request.city
        self.location: dict | None = None
        self.windows: list[TimeWindow] | None = None
        self.venues: dict[str, VenueOption] = {}
        self.forecasts: dict[tuple[str, str], dict] = {}
        self.events: dict[str, ScheduledEvent] = {}
        self.completed: set[str] = set()

    async def invoke(self, name: str, arguments: dict) -> dict:
        if name not in TOOL_REGISTRY:
            raise ToolError("This tool is unavailable.")
        try:
            args = TOOL_REGISTRY[name][0].model_validate(arguments)
        except ValidationError:
            raise ToolError("Invalid tool arguments. Check the tool schema.") from None
        result = await getattr(self, name)(**args.model_dump())
        self.completed.add(name)
        return result

    async def _participants(self) -> list[str]:
        if self.participants is None:
            ids = self.request.participant_ids
            if len(ids) < 2:
                raise ToolError("Add at least two distinct participants to plan a hangout.")
            if isinstance(self.provider, GoogleCalendarProvider):
                try:
                    ids = await asyncio.to_thread(self.provider.participant_emails, ids)
                except ValueError as exc:
                    raise ToolError(str(exc)) from None
            else:
                profiles = await asyncio.to_thread(get_participant_profiles, ids)
                aliases = {profile.email.lower(): profile.user_id for profile in profiles}
                if len({aliases.get(value, value) for value in ids}) < 2:
                    raise ToolError("Add at least two distinct participants to plan a hangout.")
            self.participants = ids
        return self.participants

    async def _location(self, city: str = "") -> dict:
        if self.location is None:
            try:
                location = await resolve_city(self.request.city or city)
                ZoneInfo(location["timezone"])
            except ValueError as exc:
                raise ToolError(str(exc)) from None
            except ZoneInfoNotFoundError:
                raise ToolError("The city's time zone could not be resolved.") from None
            self.location = location
            self.city = ", ".join(dict.fromkeys(
                self.location[key] for key in ("name", "admin1", "country") if self.location.get(key)
            ))
        return self.location

    async def resolve_event_location(self, city: str) -> None:
        await self._location(city)

    async def find_shared_free_windows(self, city: str = "") -> dict:
        ids = await self._participants()
        location = await self._location(city)
        google = isinstance(self.provider, GoogleCalendarProvider)
        if self.windows is None:
            find_windows = self.provider.find_shared_free_windows if google else find_shared_free_windows
            try:
                self.windows = await asyncio.to_thread(
                    find_windows, ids, days_ahead=7, min_duration_minutes=90,
                    event_timezone=location["timezone"],
                )
            except ValueError as exc:
                raise ToolError(str(exc) or "Shared availability could not be verified. Check the calendar connections.") from None
            except event_service.CalendarProviderError:
                raise ToolError("Shared availability could not be verified. Check the calendar connections.") from None
        return {
            "city": self.city, "event_timezone": location["timezone"],
            "local_now": self.now.astimezone(ZoneInfo(location["timezone"])).isoformat(),
            "source": "google" if google else "local",
            "windows": [window.model_dump() for window in self.windows],
        }

    async def get_participant_profiles(self) -> dict:
        ids = await self._participants()
        profiles = await asyncio.to_thread(get_participant_profiles, ids)
        preferences = []
        for profile in profiles:
            redactions = [*ids, profile.user_id, profile.email, profile.display_name]
            fields = profile.model_dump(exclude={"email", "user_id", "display_name"})
            preferences.append({
                key: [safe_chat_text(item, redactions) for item in value] if isinstance(value, list)
                else safe_chat_text(value, redactions) if value else None
                for key, value in fields.items()
            })
        return {"preferences": preferences}

    async def get_recent_plan_history(self) -> dict:
        ids = await self._participants()
        if isinstance(self.provider, GoogleCalendarProvider):
            accounts = await asyncio.to_thread(google_auth.connected_accounts, ids)
            aliases = {value: person.email for person in accounts for value in (person.user_id, person.email)}
            aliases.update((value, value) for value in ids)
        else:
            profiles = await asyncio.to_thread(get_participant_profiles, ids)
            aliases = {value: value for value in ids}
            for profile in profiles:
                canonical = profile.user_id if profile.user_id in ids else profile.email
                aliases.update({profile.user_id: canonical, profile.email: canonical})
        entries = await asyncio.to_thread(get_recent_plan_history, list(aliases), limit=20)
        group = {aliases[value] for value in ids}
        return {"history": [
            {
                "same_group": group == {aliases.get(value, value) for value in entry.participant_ids},
                "category": entry.category,
                "status": entry.status,
            }
            for entry in entries
        ]}

    async def search_venues(self, query: str) -> dict:
        if not self.windows or self.location is None:
            raise ToolError("Find a shared free window before searching for venues.")
        try:
            venues = await search_venues(
                self.city, query, locality=self.location["name"],
                region=self.location.get("admin1", ""), country_code=self.location.get("country_code", ""),
                strict=True,
            )
        except PlacesUnavailable as exc:
            raise ToolError(str(exc)) from None
        venues = [venue for venue in venues if venue.place_id and venue.address and venue.name != "Unknown Venue"]
        if not venues:
            raise ToolError("No verified venues were returned. Try a different venue category.")
        self.venues.update((venue.place_id, venue) for venue in venues)
        return {"venues": [venue.model_dump() for venue in venues]}

    def slot(self, start_iso: str, end_iso: str, *, require_shared: bool = True) -> TimeWindow:
        start, end = parse_timestamp(start_iso), parse_timestamp(end_iso)
        duration = end.astimezone(timezone.utc) - start.astimezone(timezone.utc)
        if duration < timedelta(minutes=90) or start < self.now or end > self.now + timedelta(days=7):
            raise ToolError("Choose at least 90 minutes within the next seven days.")
        zone = ZoneInfo(self.location["timezone"]) if self.location else start.tzinfo
        local_start, local_end = start.astimezone(zone), end.astimezone(zone)
        if (local_start.date() != local_end.date() or local_start.time() < time(10)
                or local_end.time() > time(22)):
            raise ToolError("Choose a slot between 10 AM and 10 PM in the event's local time.")
        if require_shared and not any(
            parse_timestamp(window.start_iso) <= start and end <= parse_timestamp(window.end_iso)
            for window in self.windows or []
        ):
            raise ToolError("Choose a slot entirely inside a verified shared free window.")
        return TimeWindow(
            start_iso=local_start.isoformat(), end_iso=local_end.isoformat(),
            duration_minutes=duration // timedelta(minutes=1),
        )

    async def get_hourly_forecast(self, start_iso: str, end_iso: str) -> dict:
        window = self.slot(start_iso, end_iso)
        key = (window.start_iso, window.end_iso)
        if key not in self.forecasts:
            forecast = await get_hourly_forecast(self.city, *key, location=self.location)
            if forecast.get("error") or not forecast.get("summary"):
                raise ToolError("Weather could not be verified for this slot. Try another slot.")
            adverse_weather = any(
                hour.get("weather_code") in {56, 57, 66, 67, 71, 73, 75, 77, 85, 86, 95, 96, 99}
                for hour in forecast.get("hourly", [])
            )
            self.forecasts[key] = {
                "summary": forecast["summary"], "rain_likely": forecast["rain_likely"],
                "indoor_backup_needed": forecast["rain_likely"] or adverse_weather,
            }
        return self.forecasts[key]

    async def find_scheduled_events(self, query: str = "") -> dict:
        events = await asyncio.to_thread(self.list_events)
        matches = [
            event for event in events
            if event.status != "cancelled" and parse_timestamp(event.end_iso) > self.now
            and query.casefold() in f"{event.title} {event.venue_name}".casefold()
        ]
        results = []
        for event in matches[:12]:
            ref = next((key for key, saved in self.events.items() if saved.event_id == event.event_id), None)
            if ref is None:
                ref = f"event-{len(self.events) + 1}"
                self.events[ref] = event
            results.append({"event_ref": ref, "start_iso": event.start_iso, "end_iso": event.end_iso})
        return {"events": results, "more_matches": len(matches) > len(results)}

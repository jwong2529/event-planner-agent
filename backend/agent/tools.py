from backend.services.calendar_service import find_shared_free_windows
from backend.services.memory_service import get_participant_profiles, get_recent_plan_history
from backend.services.places_service import search_venues
from backend.services.weather_service import get_hourly_forecast

TOOL_REGISTRY = {
    "find_shared_free_windows": find_shared_free_windows,
    "get_participant_profiles": get_participant_profiles,
    "get_recent_plan_history": get_recent_plan_history,
    "search_venues": search_venues,
    "get_hourly_forecast": get_hourly_forecast,
}

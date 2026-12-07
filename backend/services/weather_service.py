from datetime import datetime
from typing import Optional
import httpx

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
RAIN_LIKELY_THRESHOLD = 40

WMO_CONDITIONS = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Foggy",
    48: "Foggy",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    61: "Light rain",
    63: "Moderate rain",
    65: "Heavy rain",
    71: "Light snow",
    73: "Moderate snow",
    75: "Heavy snow",
    80: "Rain showers",
    81: "Moderate rain showers",
    82: "Violent rain showers",
    95: "Thunderstorm",
    96: "Thunderstorm with hail",
    99: "Thunderstorm with hail",
}


def _describe_weather_code(code: Optional[int]) -> str:
    if code is None:
        return "Unknown conditions"
    return WMO_CONDITIONS.get(code, "Cloudy")


def _fallback_response(city: str, start_iso: str, end_iso: str, reason: str) -> dict:
    return {
        "city": city,
        "start_iso": start_iso,
        "end_iso": end_iso,
        "summary": f"Weather unavailable: {reason}",
        "condition": "Unknown",
        "average_temp_f": None,
        "precipitation_probability": 0,
        "rain_likely": False,
        "hourly": [],
        "error": reason,
    }


async def _geocode_city(client: httpx.AsyncClient, city: str) -> Optional[dict]:
    response = await client.get(
        GEOCODING_URL,
        params={"name": city, "count": 1, "language": "en", "format": "json"},
    )
    response.raise_for_status()
    results = response.json().get("results") or []
    return results[0] if results else None


async def search_cities(city: str, client: Optional[httpx.AsyncClient] = None) -> list[dict]:
    parts = [part.strip() for part in city.split(",") if part.strip()]
    if not parts or len(parts[0]) < 2:
        return []
    if parts[0].casefold() == "nyc":
        parts = ["New York", "New York", "United States", *parts[1:]]

    async def search(active_client):
        response = await active_client.get(
            GEOCODING_URL, params={"name": parts[0], "count": 20, "language": "en", "format": "json"},
        )
        response.raise_for_status()
        return response.json().get("results") or []

    try:
        if client is None:
            async with httpx.AsyncClient(timeout=10) as active_client:
                results = await search(active_client)
        else:
            results = await search(client)
    except httpx.HTTPError:
        raise ValueError("City lookup is temporarily unavailable. Try again.") from None

    def regions(result):
        return {str(result.get(key, "")).casefold() for key in ("admin1", "admin2", "country", "country_code")}

    return [result for result in results if result.get("name") and result.get("timezone")
            and result.get("feature_code", "PPL").startswith("PPL")
            and all(part.casefold() in regions(result) for part in parts[1:])]


async def resolve_city(city: str, client: Optional[httpx.AsyncClient] = None) -> dict:
    if not city.strip():
        raise ValueError("Enter a city for the plan.")
    matches = await search_cities(city, client)
    if not matches:
        raise ValueError("City not found. Try the city followed by its full state or country name.")
    name = city.split(",")[0].strip().casefold()
    exact = [item for item in matches if item["name"].casefold() == name]
    matches = exact or matches
    first = matches[0]
    same_name_elsewhere = any(
        item.get("name") == first.get("name")
        and (item.get("admin1"), item.get("country")) != (first.get("admin1"), first.get("country"))
        for item in matches[1:]
    )
    if same_name_elsewhere:
        raise ValueError("Multiple cities match. Add the state or country to the city field.")
    return first


def _filter_hourly_window(hourly_data: dict, start_dt: datetime, end_dt: datetime) -> list[dict]:
    times = hourly_data.get("time") or []
    temps = hourly_data.get("temperature_2m") or []
    probs = hourly_data.get("precipitation_probability") or []
    codes = hourly_data.get("weather_code") or []

    window_start = start_dt.replace(minute=0, second=0, microsecond=0)
    entries = []
    for idx, time_str in enumerate(times):
        hour_dt = datetime.fromisoformat(time_str)
        if window_start <= hour_dt <= end_dt:
            temp = temps[idx] if idx < len(temps) else None
            prob = probs[idx] if idx < len(probs) else 0
            code = codes[idx] if idx < len(codes) else None
            entries.append(
                {
                    "time": time_str,
                    "temperature_f": temp,
                    "precipitation_probability": prob or 0,
                    "condition": _describe_weather_code(code),
                    "weather_code": code,
                }
            )
    return entries


async def get_hourly_forecast(
    city: str,
    start_iso: str,
    end_iso: str,
    client: Optional[httpx.AsyncClient] = None,
    *,
    location: Optional[dict] = None,
) -> dict:
    cleaned_city = city.strip()
    if not cleaned_city:
        return _fallback_response(city, start_iso, end_iso, "City name is required")

    try:
        start_dt = datetime.fromisoformat(start_iso).replace(tzinfo=None)
        end_dt = datetime.fromisoformat(end_iso).replace(tzinfo=None)
    except ValueError:
        return _fallback_response(cleaned_city, start_iso, end_iso, "Invalid ISO timestamp")

    if end_dt < start_dt:
        return _fallback_response(cleaned_city, start_iso, end_iso, "End time must be after start time")

    owns_client = client is None
    active_client = client or httpx.AsyncClient(timeout=10.0)

    try:
        location = location or await _geocode_city(active_client, cleaned_city)
        if not location:
            return _fallback_response(cleaned_city, start_iso, end_iso, f"City '{cleaned_city}' not found")

        forecast_resp = await active_client.get(
            FORECAST_URL,
            params={
                "latitude": location["latitude"],
                "longitude": location["longitude"],
                "hourly": "temperature_2m,precipitation_probability,weather_code",
                "temperature_unit": "fahrenheit",
                "timezone": "auto",
                "start_date": start_dt.date().isoformat(),
                "end_date": end_dt.date().isoformat(),
            },
        )
        forecast_resp.raise_for_status()
        hourly_data = forecast_resp.json().get("hourly") or {}
    except httpx.HTTPError as exc:
        return _fallback_response(cleaned_city, start_iso, end_iso, f"Weather API request failed: {exc}")
    finally:
        if owns_client:
            await active_client.aclose()

    window_hours = _filter_hourly_window(hourly_data, start_dt, end_dt)
    if not window_hours:
        return _fallback_response(cleaned_city, start_iso, end_iso, "No forecast hours in requested window")

    probs = [h["precipitation_probability"] for h in window_hours]
    temps = [h["temperature_f"] for h in window_hours if h["temperature_f"] is not None]
    max_prob = max(probs)
    avg_temp = round(sum(temps) / len(temps), 1) if temps else None
    rain_likely = max_prob >= RAIN_LIKELY_THRESHOLD
    primary_condition = window_hours[0]["condition"]

    temp_text = f"{avg_temp}F" if avg_temp is not None else "N/A"
    summary = f"{primary_condition}, ~{temp_text}, {max_prob}% chance of rain"
    if rain_likely:
        summary += " (indoor backup recommended)"

    return {
        "city": location.get("name", cleaned_city),
        "start_iso": start_iso,
        "end_iso": end_iso,
        "summary": summary,
        "condition": primary_condition,
        "average_temp_f": avg_temp,
        "precipitation_probability": max_prob,
        "rain_likely": rain_likely,
        "hourly": window_hours,
        "error": None,
    }

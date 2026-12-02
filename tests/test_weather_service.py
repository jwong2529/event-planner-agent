import asyncio
import httpx
from backend.services.weather_service import get_hourly_forecast


def _mock_transport(geocode_payload: dict, forecast_payload: dict, status_code: int = 200):
    def handler(request: httpx.Request) -> httpx.Response:
        if status_code >= 400:
            return httpx.Response(status_code=status_code, json={"error": True})
        if "geocoding-api.open-meteo.com" in str(request.url):
            return httpx.Response(200, json=geocode_payload)
        return httpx.Response(200, json=forecast_payload)

    return httpx.MockTransport(handler)


def test_get_hourly_forecast_clear_weather():
    geocode_payload = {
        "results": [{"name": "New York", "latitude": 40.71, "longitude": -74.01}]
    }
    forecast_payload = {
        "hourly": {
            "time": ["2026-12-05T13:00", "2026-12-05T14:00", "2026-12-05T15:00"],
            "temperature_2m": [50.0, 52.0, 54.0],
            "precipitation_probability": [5, 10, 15],
            "weather_code": [0, 1, 2],
        }
    }

    async def run():
        async with httpx.AsyncClient(transport=_mock_transport(geocode_payload, forecast_payload)) as client:
            return await get_hourly_forecast(
                "New York",
                "2026-12-05T14:00:00",
                "2026-12-05T15:30:00",
                client=client,
            )

    result = asyncio.run(run())
    assert result["city"] == "New York"
    assert result["rain_likely"] is False
    assert result["precipitation_probability"] == 15
    assert result["average_temp_f"] == 53.0
    assert result["error"] is None
    assert len(result["hourly"]) == 2


def test_get_hourly_forecast_rainy_weather():
    geocode_payload = {
        "results": [{"name": "Seattle", "latitude": 47.61, "longitude": -122.33}]
    }
    forecast_payload = {
        "hourly": {
            "time": ["2026-12-05T14:00", "2026-12-05T15:00"],
            "temperature_2m": [46.0, 48.0],
            "precipitation_probability": [60, 80],
            "weather_code": [63, 65],
        }
    }

    async def run():
        async with httpx.AsyncClient(transport=_mock_transport(geocode_payload, forecast_payload)) as client:
            return await get_hourly_forecast(
                "Seattle",
                "2026-12-05T14:00:00",
                "2026-12-05T15:00:00",
                client=client,
            )

    result = asyncio.run(run())
    assert result["rain_likely"] is True
    assert result["precipitation_probability"] == 80
    assert "indoor backup recommended" in result["summary"]


def test_get_hourly_forecast_city_not_found():
    async def run():
        async with httpx.AsyncClient(transport=_mock_transport({"results": []}, {})) as client:
            return await get_hourly_forecast(
                "Atlantis",
                "2026-12-05T14:00:00",
                "2026-12-05T15:00:00",
                client=client,
            )

    result = asyncio.run(run())
    assert result["error"] == "City 'Atlantis' not found"
    assert result["rain_likely"] is False


def test_get_hourly_forecast_invalid_inputs():
    empty_city = asyncio.run(
        get_hourly_forecast("   ", "2026-12-05T14:00:00", "2026-12-05T15:00:00")
    )
    assert empty_city["error"] == "City name is required"

    bad_time = asyncio.run(
        get_hourly_forecast("New York", "not-a-date", "2026-12-05T15:00:00")
    )
    assert bad_time["error"] == "Invalid ISO timestamp"

    reversed_time = asyncio.run(
        get_hourly_forecast("New York", "2026-12-05T16:00:00", "2026-12-05T15:00:00")
    )
    assert reversed_time["error"] == "End time must be after start time"


def test_get_hourly_forecast_api_error():
    async def run():
        async with httpx.AsyncClient(transport=_mock_transport({}, {}, status_code=500)) as client:
            return await get_hourly_forecast(
                "New York",
                "2026-12-05T14:00:00",
                "2026-12-05T15:00:00",
                client=client,
            )

    result = asyncio.run(run())
    assert result["error"] is not None
    assert "Weather API request failed" in result["error"]

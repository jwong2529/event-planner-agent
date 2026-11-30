async def get_hourly_forecast(city: str, start_iso: str, end_iso: str) -> dict:
    return {
        "city": city,
        "start_iso": start_iso,
        "end_iso": end_iso,
        "summary": "Forecast not yet connected",
        "precipitation_probability": 0,
    }

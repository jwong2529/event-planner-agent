import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.routers import locations
from backend.services.weather_service import resolve_city, search_cities


NEW_YORK = {
    "name": "New York", "admin1": "New York", "admin2": "New York County",
    "country": "United States", "country_code": "US", "timezone": "America/New_York",
    "feature_code": "PPL", "latitude": 40.71, "longitude": -74.01,
}
OTHER = {**NEW_YORK, "admin1": "Other State", "admin2": "Other County"}


def test_nyc_alias_and_selected_label_resolve_to_the_same_city():
    def handler(request):
        assert request.url.params["name"] == "New York"
        return httpx.Response(200, json={"results": [OTHER, NEW_YORK]})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            assert await search_cities("NYC", client) == [NEW_YORK]
            assert await resolve_city("NYC", client) == NEW_YORK
            assert await resolve_city("New York, New York County, United States", client) == NEW_YORK
            with pytest.raises(ValueError, match="Multiple cities"):
                await resolve_city("New York", client)

    asyncio.run(run())


def test_search_filters_non_cities_and_missing_timezones():
    async def run():
        results = [NEW_YORK, {**NEW_YORK, "feature_code": "ADM1"}, {**NEW_YORK, "timezone": None}]
        transport = httpx.MockTransport(lambda _: httpx.Response(200, json={"results": results}))
        async with httpx.AsyncClient(transport=transport) as client:
            assert await search_cities("New", client) == [NEW_YORK]
            assert await search_cities(" ", client) == []

    asyncio.run(run())


def test_suggestions_endpoint_labels_deduplicates_and_handles_outages(monkeypatch):
    async def search(query):
        assert query == "NYC"
        return [NEW_YORK, NEW_YORK, OTHER]

    monkeypatch.setattr(locations, "search_cities", search)
    client = TestClient(app)
    response = client.get("/api/locations/cities", params={"q": "NYC"})
    assert response.status_code == 200
    assert response.json() == [
        {"label": "New York, New York County, United States"},
        {"label": "New York, Other County, Other State, United States"},
    ]
    assert client.get("/api/locations/cities", params={"q": "N"}).status_code == 422

    async def unavailable(query):
        raise ValueError("City lookup is temporarily unavailable. Try again.")

    monkeypatch.setattr(locations, "search_cities", unavailable)
    response = client.get("/api/locations/cities", params={"q": "NYC"})
    assert response.status_code == 503
    assert "Try again" in response.json()["detail"]

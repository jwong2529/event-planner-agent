import asyncio
import httpx
from backend.services.places_service import search_venues


def _mock_transport(payload: dict, status_code: int = 200):
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code=status_code, json=payload)

    return httpx.MockTransport(handler)


def test_search_venues_maps_places_correctly():
    api_payload = {
        "places": [
            {
                "id": "place-1",
                "displayName": {"text": "Devocion"},
                "formattedAddress": "69 Grand St, Brooklyn, NY 11249",
                "addressComponents": [
                    {"longText": "Williamsburg", "types": ["neighborhood", "political"]}
                ],
                "primaryType": "coffee_shop",
                "types": ["coffee_shop", "cafe"],
                "rating": 4.7,
                "priceLevel": "PRICE_LEVEL_MODERATE",
                "outdoorSeating": False,
            },
            {
                "id": "place-2",
                "displayName": {"text": "McCarren Park"},
                "shortFormattedAddress": "776 Lorimer St, Brooklyn, NY",
                "addressComponents": [
                    {"longText": "Brooklyn", "types": ["sublocality_level_1", "political"]}
                ],
                "primaryType": "park",
                "types": ["park"],
                "rating": 4.6,
                "priceLevel": "PRICE_LEVEL_FREE",
            },
        ]
    }

    async def run():
        async with httpx.AsyncClient(transport=_mock_transport(api_payload)) as client:
            return await search_venues(
                "New York",
                "coffee shop",
                max_results=5,
                client=client,
                api_key="test-key",
            )

    venues = asyncio.run(run())
    assert len(venues) == 2

    assert venues[0].place_id == "place-1"
    assert venues[0].name == "Devocion"
    assert venues[0].neighborhood == "Williamsburg"
    assert venues[0].category == "coffee shop"
    assert venues[0].rating == 4.7
    assert venues[0].price_level == "$$"
    assert venues[0].is_outdoor is False

    assert venues[1].place_id == "place-2"
    assert venues[1].neighborhood == "Brooklyn"
    assert venues[1].price_level == "Free"
    assert venues[1].is_outdoor is True


def test_search_venues_handles_empty_results():
    async def run():
        async with httpx.AsyncClient(transport=_mock_transport({"places": []})) as client:
            return await search_venues(
                "New York",
                "nonexistent spot",
                client=client,
                api_key="test-key",
            )

    assert asyncio.run(run()) == []


def test_search_venues_handles_missing_inputs_or_key():
    assert asyncio.run(search_venues("", "coffee", api_key="test-key")) == []
    assert asyncio.run(search_venues("New York", "   ", api_key="test-key")) == []
    assert asyncio.run(search_venues("New York", "coffee", api_key="")) == []


def test_search_venues_handles_api_error():
    async def run():
        async with httpx.AsyncClient(transport=_mock_transport({}, status_code=500)) as client:
            return await search_venues(
                "New York",
                "coffee",
                client=client,
                api_key="test-key",
            )

    assert asyncio.run(run()) == []

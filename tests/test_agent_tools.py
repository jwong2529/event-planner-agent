import asyncio
import json

import httpx
import pytest
from google import genai
from google.genai import types

from backend import config
from backend.agent import orchestrator, tools
from backend.models import ChatRequest, UserProfile
from backend.services.event_service import LocalCalendarProvider
from backend.services.places_service import search_venues
from backend.services.weather_service import resolve_city
from tests.agent_fixtures import CITY, NOW, PRIVATE, iso


def test_requires_distinct_participants_and_disallows_model_overrides(monkeypatch):
    monkeypatch.setattr(tools, "get_participant_profiles", lambda _: [
        UserProfile(user_id="alice", email="alice@example.test", display_name="Alice"),
    ])
    request = ChatRequest(session_id="test", participant_ids=["alice", "Alice@example.test"], message="Plan.")

    async def check():
        turn = tools.TurnTools(request, LocalCalendarProvider(), NOW, list)
        with pytest.raises(tools.ToolError, match="Invalid tool arguments"):
            await turn.invoke("find_shared_free_windows", {"participant_ids": ["different", "people"]})
        with pytest.raises(tools.ToolError, match="Invalid tool arguments"):
            await turn.invoke("search_venues", {"query": "café", "api_key": PRIVATE})
        with pytest.raises(tools.ToolError, match="distinct participants"):
            await turn.invoke("find_shared_free_windows", {})
        with pytest.raises(tools.ToolError, match="verified shared"):
            await turn.invoke("get_hourly_forecast", {"start_iso": iso(), "end_iso": iso(hour=16)})

    asyncio.run(check())


def test_missing_or_conflicting_city_is_recoverable():
    async def check():
        cities = {"results": [
            {"name": "Springfield", "admin1": "Illinois", "country": "United States", "timezone": "America/Chicago"},
            {"name": "Springfield", "admin1": "Oregon", "country": "United States", "timezone": "America/Los_Angeles"},
        ]}
        async with httpx.AsyncClient(transport=httpx.MockTransport(
            lambda _: httpx.Response(200, json=cities),
        )) as client:
            with pytest.raises(ValueError, match="Multiple cities"):
                await resolve_city("Springfield", client)
            city = await resolve_city("Springfield, Oregon", client)
            assert city["timezone"] == "America/Los_Angeles"
            with pytest.raises(ValueError, match="City not found"):
                await resolve_city("Springfield, Atlantis", client)

    asyncio.run(check())


def test_places_adapter_filters_locality_region_and_country():
    def place(place_id, locality, region, country):
        return {
            "id": place_id, "displayName": {"text": place_id},
            "formattedAddress": "Fictional address",
            "addressComponents": [
                {"longText": locality, "types": ["locality"]},
                {"longText": region, "types": ["administrative_area_level_1"]},
                {"shortText": country, "types": ["country"]},
            ],
        }

    async def check():
        response = {"places": [
            place("in-city", "New York", "New York", "US"),
            place("next-city", "Jersey City", "New Jersey", "US"),
            place("different-country", "New York", "New York", "GB"),
        ]}
        async with httpx.AsyncClient(transport=httpx.MockTransport(
            lambda _: httpx.Response(200, json=response),
        )) as client:
            venues = await search_venues(
                "New York City, New York", "cafe", client=client, api_key="test-key", locality=CITY["name"],
                region=CITY["admin1"], country_code=CITY["country_code"],
            )
        assert [venue.place_id for venue in venues] == ["in-city"]

    asyncio.run(check())


def test_real_sdk_serializes_tools_and_matched_calls_without_network(monkeypatch):
    real_client = genai.Client
    requests = []
    first = {"candidates": [{"content": {"role": "model", "parts": [{
        "functionCall": {"name": "get_participant_profiles", "id": "example-call", "args": {}},
        "thoughtSignature": "dGVzdC1zaWduYXR1cmU=",
    }]}}]}
    final = {"candidates": [{"content": {"role": "model", "parts": [{
        "text": '{"kind":"clarify","reply":"What activity would you prefer?"}',
    }]}}]}

    def handler(request):
        assert request.headers["x-goog-api-key"] == "fake-test-credential"
        requests.append(json.loads(request.content))
        return httpx.Response(200, json=first if len(requests) == 1 else final)

    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            monkeypatch.setattr(config, "GEMINI_API_KEY", "fake-test-credential")
            monkeypatch.setattr(config, "GEMINI_PLANNER_MODEL", "gemini-3.8-flash")
            monkeypatch.setattr(orchestrator.genai, "Client", lambda **kwargs: real_client(
                **kwargs, http_options=types.HttpOptions(httpx_async_client=http),
            ))
            monkeypatch.setattr(tools, "get_participant_profiles", lambda _: [])
            reply = await orchestrator.run_agent_turn(
                ChatRequest(session_id="test", participant_ids=["alice", "bob"], message="Plan a hangout."),
                now=NOW,
            )
            assert reply.reply == "What activity would you prefer?"

    asyncio.run(check())
    declarations = requests[0]["tools"][0]["functionDeclarations"]
    assert {tool["name"] for tool in declarations} == set(tools.TOOL_REGISTRY)
    assert "api_key" not in json.dumps(declarations)
    assert "fake-test-credential" not in json.dumps(requests)
    generation = requests[0]["generationConfig"]
    assert generation["thinkingConfig"]["thinking_level"] == "LOW"
    assert "temperature" not in generation
    assert requests[1]["contents"][-2]["parts"][0]["thoughtSignature"] == "dGVzdC1zaWduYXR1cmU="
    assert requests[1]["contents"][-1]["parts"][0]["functionResponse"]["id"] == "example-call"


@pytest.mark.parametrize(("status", "message"), [
    (403, "Google Places access was denied"),
    (429, "Google Places reached its request limit"),
    (502, "Google Places could not complete the venue search"),
])
def test_places_strict_search_reports_safe_provider_error(status, message):
    from backend.services.places_service import PlacesUnavailable

    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(
            lambda _: httpx.Response(status, json={"error": PRIVATE}),
        )) as client:
            with pytest.raises(PlacesUnavailable, match=message) as error:
                await search_venues("New York", "café", client=client, api_key="test-key", strict=True)
            assert PRIVATE not in str(error.value)
            assert await search_venues("New York", "café", client=client, api_key="test-key") == []

    asyncio.run(check())


@pytest.mark.parametrize(("status", "message"), [
    (403, "Gemini access was denied"),
    (404, "configured Gemini model is unavailable"),
    (429, "Gemini reached its request limit"),
])
def test_gemini_uses_actionable_errors_without_raw_provider_details(status, message):
    from google.genai import errors

    async def generate(**_):
        raise errors.ClientError(status, {"error": {"message": PRIVATE}})

    reply = asyncio.run(orchestrator.run_agent_turn(
        ChatRequest(session_id="test", message="Plan a hangout."), now=NOW, generate=generate,
    ))
    assert message in reply.reply
    assert PRIVATE not in reply.model_dump_json()
    assert reply.steps[-1].status == "error"

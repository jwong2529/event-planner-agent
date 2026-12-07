from typing import Optional
import httpx
from backend.config import GOOGLE_PLACES_API_KEY
from backend.models import VenueOption


class PlacesUnavailable(RuntimeError):
    """Google Places could not complete a search."""


PLACES_TEXT_SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"
PLACES_FIELD_MASK = ",".join(
    [
        "places.id",
        "places.displayName",
        "places.formattedAddress",
        "places.shortFormattedAddress",
        "places.addressComponents",
        "places.primaryType",
        "places.types",
        "places.rating",
        "places.priceLevel",
        "places.outdoorSeating",
    ]
)

PRICE_LEVEL_MAP = {
    "PRICE_LEVEL_FREE": "Free",
    "PRICE_LEVEL_INEXPENSIVE": "$",
    "PRICE_LEVEL_MODERATE": "$$",
    "PRICE_LEVEL_EXPENSIVE": "$$$",
    "PRICE_LEVEL_VERY_EXPENSIVE": "$$$$",
}

OUTDOOR_TYPES = {
    "park",
    "botanical_garden",
    "garden",
    "playground",
    "hiking_area",
    "beach",
    "plaza",
    "zoo",
    "campground",
    "national_park",
    "state_park",
}


def _extract_neighborhood(place: dict, fallback_city: str) -> str:
    components = place.get("addressComponents") or []
    preferred_types = ("neighborhood", "sublocality_level_1", "sublocality", "locality")
    for target_type in preferred_types:
        for comp in components:
            if target_type in (comp.get("types") or []):
                text = comp.get("longText") or comp.get("shortText")
                if text:
                    return text
    return fallback_city


def _is_outdoor_place(place: dict) -> bool:
    primary_type = place.get("primaryType") or ""
    all_types = set(place.get("types") or [])
    if primary_type in OUTDOOR_TYPES or bool(all_types & OUTDOOR_TYPES):
        return True
    return bool(place.get("outdoorSeating"))


def _map_place_to_venue(place: dict, fallback_city: str) -> VenueOption:
    display_name = (place.get("displayName") or {}).get("text") or "Unknown Venue"
    primary_type = place.get("primaryType") or "venue"
    category = primary_type.replace("_", " ")
    address = place.get("formattedAddress") or place.get("shortFormattedAddress") or ""
    raw_price = place.get("priceLevel")

    return VenueOption(
        place_id=place.get("id") or "",
        name=display_name,
        neighborhood=_extract_neighborhood(place, fallback_city),
        address=address,
        category=category,
        rating=place.get("rating"),
        price_level=PRICE_LEVEL_MAP.get(raw_price) if raw_price else None,
        is_outdoor=_is_outdoor_place(place),
    )


def _matches_city(place: dict, locality: str, region: str, country_code: str) -> bool:
    components = place.get("addressComponents") or []

    def matches(types: set[str], value: str, *, city: bool = False):
        for component in components:
            if types.intersection(component.get("types") or []):
                for field in ("longText", "shortText"):
                    name = (component.get(field) or "").casefold()
                    if (name.removesuffix(" city") if city else name) == value:
                        return True
        return False

    return (
        matches({"locality", "postal_town", "sublocality"}, locality.casefold().removesuffix(" city"), city=True)
        and (not region or matches({"administrative_area_level_1"}, region.casefold()))
        and (not country_code or matches({"country"}, country_code.casefold()))
    )


async def search_venues(
    city: str,
    query: str,
    max_results: int = 5,
    client: Optional[httpx.AsyncClient] = None,
    api_key: Optional[str] = None,
    *,
    locality: Optional[str] = None,
    region: str = "",
    country_code: str = "",
    strict: bool = False,
) -> list[VenueOption]:
    cleaned_city = city.strip()
    cleaned_query = query.strip()
    resolved_key = api_key if api_key is not None else GOOGLE_PLACES_API_KEY

    if not cleaned_city or not cleaned_query:
        return []
    if not resolved_key:
        if strict:
            raise PlacesUnavailable("Google Places isn’t configured. Set GOOGLE_PLACES_API_KEY on the backend.")
        return []

    bounded_max = min(max(max_results, 1), 20)
    headers = {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": resolved_key,
        "X-Goog-FieldMask": PLACES_FIELD_MASK,
    }
    payload = {
        "textQuery": f"{cleaned_query} in {cleaned_city}",
        "maxResultCount": bounded_max,
    }

    owns_client = client is None
    active_client = client or httpx.AsyncClient(timeout=10.0)

    try:
        response = await active_client.post(
            PLACES_TEXT_SEARCH_URL,
            headers=headers,
            json=payload,
        )
        response.raise_for_status()
        places = response.json().get("places") or []
    except httpx.HTTPStatusError as exc:
        if strict:
            if exc.response.status_code in (401, 403):
                raise PlacesUnavailable(
                    "Google Places access was denied. Check the API key and Places API (New) configuration."
                ) from None
            if exc.response.status_code == 429:
                raise PlacesUnavailable("Google Places reached its request limit. Try again later.") from None
            raise PlacesUnavailable("Google Places could not complete the venue search.") from None
        return []
    except (httpx.HTTPError, ValueError):
        if strict:
            raise PlacesUnavailable("Google Places could not complete the venue search.") from None
        return []
    finally:
        if owns_client:
            await active_client.aclose()

    if locality:
        places = [place for place in places if _matches_city(place, locality, region, country_code)]
    return [_map_place_to_venue(place, locality or cleaned_city) for place in places[:bounded_max]]

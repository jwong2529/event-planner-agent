from backend.models import VenueOption


async def search_venues(
    city: str,
    query: str,
    max_results: int = 5,
) -> list[VenueOption]:
    return []

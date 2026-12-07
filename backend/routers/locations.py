from fastapi import APIRouter, HTTPException, Query

from backend.services.weather_service import search_cities

router = APIRouter(prefix="/api/locations", tags=["locations"])


@router.get("/cities")
async def city_suggestions(q: str = Query(min_length=2, max_length=160)):
    try:
        results = await search_cities(q)
    except ValueError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None
    labels = dict.fromkeys(
        ", ".join(dict.fromkeys(
            result[key] for key in ("name", "admin2", "admin1", "country") if result.get(key)
        ))
        for result in results
    )
    return [{"label": label} for label in list(labels)[:8]]

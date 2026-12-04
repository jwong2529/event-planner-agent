from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from backend.models import UserProfile
from backend.services import google_auth
from backend.services.memory_service import (
    extract_preferences_from_events,
    list_all_profiles,
    merge_extracted_preferences,
    upsert_user_preferences,
)

router = APIRouter(prefix="/api/users", tags=["users"])


class ExtractPreferencesRequest(BaseModel):
    event_summaries: list[str | dict[str, object]]


@router.get("", response_model=list[UserProfile])
def list_users():
    return list_all_profiles()


@router.put("/{user_id}/preferences", response_model=UserProfile)
def update_user_preferences(user_id: str, profile: UserProfile, request: Request):
    if profile.user_id != user_id:
        raise HTTPException(status_code=400, detail="user_id in path and body must match")
    if google_auth.configured():
        account = google_auth.require_account(request)
        if account.user_id != user_id:
            raise HTTPException(status_code=403, detail="You can only update your own preferences.")
        profile = profile.model_copy(update={"email": account.email, "display_name": account.display_name})
    return upsert_user_preferences(profile)


@router.post("/{user_id}/extract-preferences", response_model=UserProfile)
def extract_user_preferences(user_id: str, payload: ExtractPreferencesRequest, request: Request):
    if google_auth.configured() and google_auth.require_account(request).user_id != user_id:
        raise HTTPException(status_code=403, detail="You can only update your own preferences.")
    extracted = extract_preferences_from_events(payload.event_summaries)
    updated = merge_extracted_preferences(user_id, extracted)
    if updated is None:
        raise HTTPException(status_code=404, detail="User not found")
    return updated

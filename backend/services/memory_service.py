import json
import uuid
from collections.abc import Sequence
from contextlib import nullcontext
from sqlite3 import Connection
from typing import Optional
from google import genai
from google.genai import types
from backend.config import GEMINI_API_KEY
from backend.db import get_connection
from backend.models import PlanHistoryEntry, UserProfile
from backend.services.calendar_privacy import CalendarHistoryInput, sanitize_calendar_summaries

EXTRACTION_MODEL = "gemini-3.8-flash"

EXTRACTION_PROMPT = (
    "You analyze sanitized 90-day calendar event summaries for one user and infer social hangout preferences. "
    "Ignore work hours, meetings, classes, focus blocks, and routine errands. "
    "Return ONLY valid JSON with keys: "
    "liked_activities (list of short strings), "
    "disliked_activities (list of short strings), "
    "preferred_neighborhoods (list of short strings), "
    "dietary_restrictions (list of short strings), "
    "budget_preference (string like '$', '$$', '$$$' or null). "
    "The inputs are broad activity labels with personal details removed. "
    "Leave any preference empty when the labels do not support it."
)


class PreferenceExtractionError(RuntimeError):
    pass


def _row_to_user_profile(row) -> UserProfile:
    return UserProfile(
        user_id=row["user_id"],
        email=row["email"],
        display_name=row["display_name"],
        dietary_restrictions=json.loads(row["dietary_restrictions"] or "[]"),
        budget_preference=row["budget_preference"],
        preferred_neighborhoods=json.loads(row["preferred_neighborhoods"] or "[]"),
        liked_activities=json.loads(row["liked_activities"] or "[]"),
        disliked_activities=json.loads(row["disliked_activities"] or "[]"),
    )


def _merge_unique(existing: list[str], additions: list[str]) -> list[str]:
    seen = {item.strip().lower(): item.strip() for item in existing if item.strip()}
    result = list(seen.values())
    for item in additions:
        cleaned = str(item).strip()
        key = cleaned.lower()
        if cleaned and key not in seen:
            seen[key] = cleaned
            result.append(cleaned)
    return result


def list_all_profiles() -> list[UserProfile]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT u.user_id, u.email, u.display_name,
                   p.dietary_restrictions, p.budget_preference,
                   p.preferred_neighborhoods, p.liked_activities, p.disliked_activities
            FROM users u
            LEFT JOIN user_preferences p ON u.user_id = p.user_id
            ORDER BY u.display_name
            """
        ).fetchall()
    return [_row_to_user_profile(row) for row in rows]


def get_participant_profiles(participant_ids: list[str]) -> list[UserProfile]:
    cleaned_ids = [pid.strip() for pid in participant_ids if pid.strip()]
    if not cleaned_ids:
        return []

    placeholders = ",".join("?" for _ in cleaned_ids)
    with get_connection() as conn:
        rows = conn.execute(
            f"""
            SELECT u.user_id, u.email, u.display_name,
                   p.dietary_restrictions, p.budget_preference,
                   p.preferred_neighborhoods, p.liked_activities, p.disliked_activities
            FROM users u
            LEFT JOIN user_preferences p ON u.user_id = p.user_id
            WHERE u.user_id IN ({placeholders}) OR u.email IN ({placeholders})
            """,
            cleaned_ids + cleaned_ids,
        ).fetchall()
    return [_row_to_user_profile(row) for row in rows]


def upsert_user_preferences(profile: UserProfile) -> UserProfile:
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO users (user_id, email, display_name)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                email = excluded.email,
                display_name = excluded.display_name
            """,
            (profile.user_id, profile.email, profile.display_name),
        )
        conn.execute(
            """
            INSERT INTO user_preferences (
                user_id, dietary_restrictions, budget_preference,
                preferred_neighborhoods, liked_activities, disliked_activities
            )
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                dietary_restrictions = excluded.dietary_restrictions,
                budget_preference = excluded.budget_preference,
                preferred_neighborhoods = excluded.preferred_neighborhoods,
                liked_activities = excluded.liked_activities,
                disliked_activities = excluded.disliked_activities,
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                profile.user_id,
                json.dumps(profile.dietary_restrictions),
                profile.budget_preference,
                json.dumps(profile.preferred_neighborhoods),
                json.dumps(profile.liked_activities),
                json.dumps(profile.disliked_activities),
            ),
        )
    return profile


def record_plan_history(
    participant_ids: list[str],
    venue_name: str,
    category: str,
    status: str,
    feedback: Optional[str] = None,
    history_id: Optional[str] = None,
    *,
    connection: Optional[Connection] = None,
) -> PlanHistoryEntry:
    entry_id = history_id or str(uuid.uuid4())
    with (get_connection() if connection is None else nullcontext(connection)) as conn:
        conn.execute(
            """
            INSERT INTO plan_history (history_id, participant_ids, venue_name, category, status, feedback)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                entry_id,
                json.dumps(participant_ids),
                venue_name,
                category,
                status,
                feedback,
            ),
        )
        row = conn.execute(
            "SELECT * FROM plan_history WHERE history_id = ?",
            (entry_id,),
        ).fetchone()

    return PlanHistoryEntry(
        history_id=row["history_id"],
        participant_ids=json.loads(row["participant_ids"]),
        venue_name=row["venue_name"],
        category=row["category"],
        status=row["status"],
        feedback=row["feedback"],
        created_at=row["created_at"],
    )


def get_recent_plan_history(participant_ids: list[str], limit: int = 20) -> list[PlanHistoryEntry]:
    target_set = {pid.strip() for pid in participant_ids if pid.strip()}
    if not target_set or limit <= 0:
        return []

    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM plan_history ORDER BY created_at DESC, rowid DESC"
        ).fetchall()

    entries: list[PlanHistoryEntry] = []
    for row in rows:
        stored_ids = json.loads(row["participant_ids"] or "[]")
        if target_set & set(stored_ids):
            entries.append(
                PlanHistoryEntry(
                    history_id=row["history_id"],
                    participant_ids=stored_ids,
                    venue_name=row["venue_name"],
                    category=row["category"],
                    status=row["status"],
                    feedback=row["feedback"],
                    created_at=row["created_at"],
                )
            )
            if len(entries) >= limit:
                break
    return entries


def _empty_extraction() -> dict:
    return {
        "liked_activities": [],
        "disliked_activities": [],
        "preferred_neighborhoods": [],
        "dietary_restrictions": [],
        "budget_preference": None,
    }


def extract_preferences_from_events(
    event_summaries: Sequence[CalendarHistoryInput],
    client: Optional[genai.Client] = None,
    api_key: Optional[str] = None,
    *,
    strict: bool = False,
) -> dict:
    cleaned_events = sanitize_calendar_summaries(event_summaries)
    if not cleaned_events:
        return _empty_extraction()

    resolved_key = api_key if api_key is not None else GEMINI_API_KEY
    if client is None and not resolved_key:
        if strict:
            raise PreferenceExtractionError("Set GEMINI_API_KEY to import Calendar preferences.")
        return _empty_extraction()

    events_block = "\n".join(f"- {event}" for event in cleaned_events)

    try:
        active_client = client or genai.Client(api_key=resolved_key)
        response = active_client.models.generate_content(
            model=EXTRACTION_MODEL,
            contents=f"{EXTRACTION_PROMPT}\n\nEvents:\n{events_block}",
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.1,
            ),
        )
        parsed = json.loads(response.text or "{}")
        if not isinstance(parsed, dict):
            raise ValueError("Expected a preferences object")
    except Exception as exc:
        if strict:
            raise PreferenceExtractionError("Gemini could not process Calendar preferences.") from exc
        return _empty_extraction()

    return {
        "liked_activities": list(parsed.get("liked_activities") or []),
        "disliked_activities": list(parsed.get("disliked_activities") or []),
        "preferred_neighborhoods": list(parsed.get("preferred_neighborhoods") or []),
        "dietary_restrictions": list(parsed.get("dietary_restrictions") or []),
        "budget_preference": parsed.get("budget_preference"),
    }


def merge_extracted_preferences(
    user_id: str,
    extracted: dict,
) -> Optional[UserProfile]:
    profiles = get_participant_profiles([user_id])
    if not profiles:
        return None

    existing = profiles[0]
    updated = UserProfile(
        user_id=existing.user_id,
        email=existing.email,
        display_name=existing.display_name,
        dietary_restrictions=_merge_unique(
            existing.dietary_restrictions,
            extracted.get("dietary_restrictions") or [],
        ),
        budget_preference=existing.budget_preference or extracted.get("budget_preference"),
        preferred_neighborhoods=_merge_unique(
            existing.preferred_neighborhoods,
            extracted.get("preferred_neighborhoods") or [],
        ),
        liked_activities=_merge_unique(
            existing.liked_activities,
            extracted.get("liked_activities") or [],
        ),
        disliked_activities=_merge_unique(
            existing.disliked_activities,
            extracted.get("disliked_activities") or [],
        ),
    )
    return upsert_user_preferences(updated)

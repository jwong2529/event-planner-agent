import json
from fastapi import APIRouter
from backend.db import get_connection
from backend.models import UserProfile

router = APIRouter(prefix="/api/users", tags=["users"])


@router.get("", response_model=list[UserProfile])
def list_users():
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT u.user_id, u.email, u.display_name,
                   p.dietary_restrictions, p.budget_preference,
                   p.preferred_neighborhoods, p.liked_activities, p.disliked_activities
            FROM users u
            LEFT JOIN user_preferences p ON u.user_id = p.user_id
            """
        ).fetchall()
    profiles = []
    for row in rows:
        profiles.append(
            UserProfile(
                user_id=row["user_id"],
                email=row["email"],
                display_name=row["display_name"],
                dietary_restrictions=json.loads(row["dietary_restrictions"] or "[]"),
                budget_preference=row["budget_preference"],
                preferred_neighborhoods=json.loads(row["preferred_neighborhoods"] or "[]"),
                liked_activities=json.loads(row["liked_activities"] or "[]"),
                disliked_activities=json.loads(row["disliked_activities"] or "[]"),
            )
        )
    return profiles

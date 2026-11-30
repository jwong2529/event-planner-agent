from backend.models import PlanHistoryEntry, UserProfile


def get_participant_profiles(participant_ids: list[str]) -> list[UserProfile]:
    return []


def get_recent_plan_history(participant_ids: list[str], limit: int = 20) -> list[PlanHistoryEntry]:
    return []

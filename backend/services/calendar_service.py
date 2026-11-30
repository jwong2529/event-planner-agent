from backend.models import TimeWindow


def find_shared_free_windows(
    participant_ids: list[str],
    days_ahead: int = 7,
    min_duration_minutes: int = 90,
) -> list[TimeWindow]:
    return []

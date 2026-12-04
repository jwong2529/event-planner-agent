import re
from collections.abc import Iterable, Mapping


CalendarHistoryInput = str | Mapping[str, object]


_LINK_OR_EMAIL = re.compile(r"(?:[a-z][a-z0-9+.-]*://|www\.|mailto:)\S+|[\w.+-]+@[\w.-]+", re.IGNORECASE)
_ACTIVITY_PATTERNS = {
    "coffee": r"coffee|caf[eé]",
    "dining": r"brunch|lunch|dinner|restaurant",
    "museums and exhibitions": r"museums?|exhibitions?|exhibits?|galler(?:y|ies)",
    "parks and gardens": r"parks?|gardens?",
    "walking and hiking": r"walks?|walking|hik(?:e|es|ing)",
    "movies": r"movies?|cinema",
    "live music": r"concerts?|live music",
    "performing arts": r"theat(?:er|re)|comedy show",
    "games": r"board games?|bowling|karaoke",
    "fitness": r"yoga|pilates|cycling",
}
_ACTIVITY_RULES = [
    (label, re.compile(rf"\b(?:{pattern})\b", re.IGNORECASE))
    for label, pattern in _ACTIVITY_PATTERNS.items()
]


def sanitize_calendar_summaries(summaries: Iterable[CalendarHistoryInput]) -> list[str]:
    """Extract fixed activity labels from titles or Google Calendar event objects."""
    activities = []
    for event in summaries:
        if isinstance(event, str):
            summary = event
        else:
            if event.get("visibility") not in (None, "default", "public"):
                continue
            if event.get("status") == "cancelled":
                continue
            # Read only the title. Notes, locations, links, and people fields stay out.
            summary = event.get("summary")
            if not isinstance(summary, str):
                continue
        lines = summary.strip().splitlines()
        if not lines:
            continue
        title = _LINK_OR_EMAIL.sub(" ", lines[0])
        labels = [label for label, rule in _ACTIVITY_RULES if rule.search(title)]
        if labels:
            activities.append(", ".join(labels))
    return activities

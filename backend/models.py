from typing import Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator


class UserProfile(BaseModel):
    user_id: str
    email: str
    display_name: str
    dietary_restrictions: list[str] = Field(default_factory=list)
    budget_preference: Optional[str] = None
    preferred_neighborhoods: list[str] = Field(default_factory=list)
    liked_activities: list[str] = Field(default_factory=list)
    disliked_activities: list[str] = Field(default_factory=list)


class TimeWindow(BaseModel):
    start_iso: str
    end_iso: str
    duration_minutes: int


class VenueOption(BaseModel):
    place_id: str
    name: str
    neighborhood: str
    address: str
    category: str
    rating: Optional[float] = None
    price_level: Optional[str] = None
    is_outdoor: bool = False


class HangoutProposal(BaseModel):
    proposal_id: str
    title: str
    time_window: TimeWindow
    venue: VenueOption
    weather_summary: str
    rain_backup: Optional[VenueOption] = None
    rationale: str


class ScheduledEvent(BaseModel):
    event_id: str
    calendar_event_id: Optional[str] = None
    title: str
    participant_ids: list[str]
    start_iso: str
    end_iso: str
    venue_name: str
    neighborhood: str
    status: Literal["confirmed", "rescheduled", "cancelled"] = "confirmed"


class PlanHistoryEntry(BaseModel):
    history_id: str
    participant_ids: list[str]
    venue_name: str
    category: str
    status: Literal["proposed", "accepted", "declined", "cancelled", "rescheduled"]
    feedback: Optional[str] = None
    created_at: str


class ChatRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=128)
    participant_ids: list[str] = Field(default_factory=list, max_length=20)
    city: str = Field(default="", max_length=160)
    message: str = Field(min_length=1, max_length=2000)

    @field_validator("session_id", "message", "city", mode="before")
    @classmethod
    def trim(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("participant_ids")
    @classmethod
    def clean_participants(cls, values: list[str]) -> list[str]:
        return list(dict.fromkeys(
            (value.strip().lower() if "@" in value else value.strip())
            for value in values if value.strip()
        ))


class ConfirmEventRequest(BaseModel):
    session_id: str
    proposal: HangoutProposal
    participant_ids: list[str] = Field(min_length=2)


class RescheduleEventRequest(BaseModel):
    event_id: str
    new_start_iso: str
    new_end_iso: str


class CancelEventRequest(BaseModel):
    event_id: str
    reason: Optional[str] = None


class AgentStepEvent(BaseModel):
    step_id: int = 0
    step: str
    tool_name: Optional[str] = None
    status: Literal["running", "completed", "error"]
    detail: str
    tool_result: dict[str, object] | None = None


class EventChangePreview(BaseModel):
    action_id: str
    kind: Literal["reschedule", "cancel"]
    event_id: str
    title: str
    start_iso: str
    end_iso: str
    new_time_window: TimeWindow | None = None


class ChatConfirmationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(min_length=1, max_length=128)
    action_id: str = Field(min_length=1, max_length=64)


class ChatResponse(BaseModel):
    session_id: str
    reply: str
    proposals: list[HangoutProposal] = Field(default_factory=list)
    steps: list[AgentStepEvent] = Field(default_factory=list)
    event_change: EventChangePreview | None = None

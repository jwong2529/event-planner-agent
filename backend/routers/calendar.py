from fastapi import APIRouter
from backend.models import (
    CancelEventRequest,
    ConfirmEventRequest,
    RescheduleEventRequest,
)

router = APIRouter(prefix="/api/calendar", tags=["calendar"])


@router.get("/availability")
def get_availability(participant_ids: str):
    ids = [p.strip() for p in participant_ids.split(",") if p.strip()]
    return {"participant_ids": ids, "windows": []}


@router.post("/confirm")
def confirm_event(payload: ConfirmEventRequest):
    return {"status": "pending_implementation", "proposal_id": payload.proposal.proposal_id}


@router.patch("/reschedule")
def reschedule_event(payload: RescheduleEventRequest):
    return {"status": "pending_implementation", "event_id": payload.event_id}


@router.post("/cancel")
def cancel_event(payload: CancelEventRequest):
    return {"status": "pending_implementation", "event_id": payload.event_id}

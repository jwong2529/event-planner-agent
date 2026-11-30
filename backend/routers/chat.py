from fastapi import APIRouter
from backend.agent.orchestrator import run_agent_turn
from backend.models import ChatRequest, ChatResponse

router = APIRouter(prefix="/api/chat", tags=["chat"])


@router.post("", response_model=ChatResponse)
async def chat(payload: ChatRequest):
    return await run_agent_turn(payload)

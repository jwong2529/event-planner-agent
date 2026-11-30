from backend.models import AgentStepEvent, ChatRequest, ChatResponse


async def run_agent_turn(request: ChatRequest) -> ChatResponse:
    steps = [
        AgentStepEvent(
            step="Initialize agent",
            tool_name=None,
            status="completed",
            detail=f"Received request for {len(request.participant_ids)} participants in {request.city}",
        )
    ]
    return ChatResponse(
        session_id=request.session_id,
        reply="Agent orchestrator scaffold is ready. Connect Gemini API and tools to generate proposals.",
        proposals=[],
        steps=steps,
    )

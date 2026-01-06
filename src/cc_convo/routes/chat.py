"""Chat routes for Phase 2 multi-turn conversations."""

import json

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from ..database import db
from ..models import (
    ChatEndRequest,
    ChatEndResponse,
    ChatMessageRequest,
    ChatRequest,
    ChatResponse,
    ChatStartRequest,
    ChatStartResponse,
)
from ..services.agent import AgentService

router = APIRouter(prefix="/api", tags=["chat"])
agent = AgentService()

# Inject database reference for tool access
agent.set_database(db)


@router.post("/chat/start", response_model=ChatStartResponse)
async def start_chat_session(request: ChatStartRequest | None = None) -> ChatStartResponse:
    """Start a new chat session.

    Args:
        request: Optional request body with project_id for project-scoped chat.
                If omitted or project_id is None, chat has global scope.

    Returns a session ID that must be used for subsequent messages.
    """
    try:
        project_id = request.project_id if request else None
        session_id = await agent.start_session(project_id=project_id)
        return ChatStartResponse(session_id=session_id, project_id=project_id)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to start chat session: {str(e)}")


@router.post("/chat/message")
async def send_chat_message(request: ChatMessageRequest) -> StreamingResponse:
    """Send a message in a chat session and stream the response via SSE.

    Returns Server-Sent Events with the following format:
    - data: {"type": "text", "content": "..."} - Text content
    - data: {"type": "source", "conversation_id": 123} - Referenced conversation
    - data: {"type": "error", "content": "..."} - Error message
    - data: {"type": "done"} - Stream complete
    """

    async def event_generator():
        async for chunk in agent.send_message(request.session_id, request.message):
            yield f"data: {json.dumps(chunk)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",  # Disable nginx buffering
        }
    )


@router.post("/chat/end", response_model=ChatEndResponse)
async def end_chat_session(request: ChatEndRequest) -> ChatEndResponse:
    """End a chat session and cleanup resources."""
    success = await agent.end_session(request.session_id)
    return ChatEndResponse(success=success)


# Legacy endpoint for backwards compatibility
@router.post("/chat", response_model=ChatResponse)
async def chat_query(request: ChatRequest) -> ChatResponse:
    """Natural language query about conversation history.

    This is the legacy single-turn endpoint. For multi-turn conversations,
    use /chat/start, /chat/message, and /chat/end.
    """
    result = await agent.chat_query(request.question, context={})

    return ChatResponse(
        answer=result["answer"],
        sources=result.get("sources", []),
    )

"""Conversation API routes."""

from datetime import datetime

from fastapi import APIRouter, HTTPException, Query

from ..database import db
from ..models import (
    ConversationContent,
    ConversationDetail,
    ConversationList,
    ConversationSummary,
    Message,
    MessageContent,
)
from ..services.scanner import ScannerService

router = APIRouter(prefix="/api", tags=["conversations"])
scanner = ScannerService()


@router.get("/conversations", response_model=ConversationList)
async def list_conversations(
    project_id: int | None = Query(None, description="Filter by project ID"),
    search: str | None = Query(None, description="Search term"),
    limit: int = Query(50, ge=1, le=100, description="Number of results"),
    offset: int = Query(0, ge=0, description="Offset for pagination"),
) -> ConversationList:
    """Get conversations with optional filtering and pagination."""
    conversations, total = await db.get_conversations(
        project_id=project_id,
        search=search,
        limit=limit,
        offset=offset,
    )

    return ConversationList(
        conversations=[ConversationSummary.from_db_row(row) for row in conversations],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/conversation/{conversation_id}", response_model=ConversationDetail)
async def get_conversation(conversation_id: int) -> ConversationDetail:
    """Get conversation metadata by ID."""
    row = await db.get_conversation(conversation_id)
    if not row:
        raise HTTPException(status_code=404, detail="Conversation not found")

    return ConversationDetail(
        id=row["id"],
        project_id=row["project_id"],
        project_name=row.get("project_name", ""),
        file_path=row["file_path"],
        file_name=row["file_name"],
        created_at=datetime.fromisoformat(row["created_at"]) if row.get("created_at") else None,
        modified_at=datetime.fromisoformat(row["modified_at"]) if row.get("modified_at") else None,
        message_count=row.get("message_count", 0) or 0,
        human_message_count=row.get("human_message_count", 0) or 0,
        assistant_message_count=row.get("assistant_message_count", 0) or 0,
        total_input_tokens=row.get("total_input_tokens", 0) or 0,
        total_output_tokens=row.get("total_output_tokens", 0) or 0,
        tools_used=row.get("tools_used", []) or [],
        first_message_preview=row.get("first_message_preview"),
        summary=row.get("summary"),
        summary_generated_at=(
            datetime.fromisoformat(row["summary_generated_at"])
            if row.get("summary_generated_at")
            else None
        ),
    )


@router.get("/conversation/{conversation_id}/content", response_model=ConversationContent)
async def get_conversation_content(conversation_id: int) -> ConversationContent:
    """Get full conversation messages for display."""
    row = await db.get_conversation(conversation_id)
    if not row:
        raise HTTPException(status_code=404, detail="Conversation not found")

    # Load messages from file
    raw_messages = scanner.load_conversation_messages(row["file_path"])

    messages = []
    for raw in raw_messages:
        content_blocks = []
        raw_content = raw.get("content", [])

        if isinstance(raw_content, str):
            content_blocks.append(MessageContent(type="text", text=raw_content))
        elif isinstance(raw_content, list):
            for block in raw_content:
                if isinstance(block, dict):
                    content_blocks.append(
                        MessageContent(
                            type=block.get("type", "text"),
                            text=block.get("text"),
                            name=block.get("name"),
                            input=block.get("input"),
                            tool_use_id=block.get("tool_use_id"),
                        )
                    )

        timestamp = None
        if raw.get("timestamp"):
            try:
                timestamp = datetime.fromisoformat(raw["timestamp"].replace("Z", "+00:00"))
            except (ValueError, TypeError):
                pass

        messages.append(
            Message(
                uuid=raw.get("uuid", ""),
                role=raw.get("role", "unknown"),
                content=content_blocks,
                timestamp=timestamp,
                tools=raw.get("tools", []),
                usage=raw.get("usage"),
            )
        )

    return ConversationContent(id=conversation_id, messages=messages)

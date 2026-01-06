"""Pydantic models for API requests and responses."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

# Project models


class Project(BaseModel):
    """A project containing conversations."""

    id: int
    directory_name: str
    display_name: str
    first_seen_at: datetime | None = None
    conversation_count: int = 0
    last_activity: datetime | None = None
    summary: str | None = None


class ProjectList(BaseModel):
    """List of projects."""

    projects: list[Project]


# Conversation models


class ConversationSummary(BaseModel):
    """Summary view of a conversation for list display."""

    id: int
    project_id: int
    project_name: str
    file_name: str
    created_at: datetime | None = None
    modified_at: datetime | None = None
    message_count: int = 0
    human_message_count: int = 0
    assistant_message_count: int = 0
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    tools_used: list[str] = Field(default_factory=list)
    first_message_preview: str | None = None
    summary: str | None = None
    has_summary: bool = False

    @classmethod
    def from_db_row(cls, row: dict[str, Any]) -> "ConversationSummary":
        """Create from database row."""
        return cls(
            id=row["id"],
            project_id=row["project_id"],
            project_name=row.get("project_name", ""),
            file_name=row["file_name"],
            created_at=datetime.fromisoformat(row["created_at"]) if row.get("created_at") else None,
            modified_at=(
                datetime.fromisoformat(row["modified_at"]) if row.get("modified_at") else None
            ),
            message_count=row.get("message_count", 0) or 0,
            human_message_count=row.get("human_message_count", 0) or 0,
            assistant_message_count=row.get("assistant_message_count", 0) or 0,
            total_input_tokens=row.get("total_input_tokens", 0) or 0,
            total_output_tokens=row.get("total_output_tokens", 0) or 0,
            tools_used=row.get("tools_used", []) or [],
            first_message_preview=row.get("first_message_preview"),
            summary=row.get("summary"),
            has_summary=bool(row.get("summary")),
        )


class ConversationList(BaseModel):
    """Paginated list of conversations."""

    conversations: list[ConversationSummary]
    total: int
    limit: int
    offset: int


class ConversationDetail(BaseModel):
    """Detailed view of a conversation."""

    id: int
    project_id: int
    project_name: str
    file_path: str
    file_name: str
    created_at: datetime | None = None
    modified_at: datetime | None = None
    message_count: int = 0
    human_message_count: int = 0
    assistant_message_count: int = 0
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    tools_used: list[str] = Field(default_factory=list)
    first_message_preview: str | None = None
    summary: str | None = None
    summary_generated_at: datetime | None = None


# Message models for conversation content


class MessageContent(BaseModel):
    """A single content block within a message."""

    type: str  # text, tool_use, tool_result, thinking
    text: str | None = None
    name: str | None = None  # tool name for tool_use
    input: dict[str, Any] | None = None  # tool input for tool_use
    tool_use_id: str | None = None  # for tool_result


class Message(BaseModel):
    """A message in a conversation."""

    uuid: str
    role: str  # user, assistant
    content: list[MessageContent] = Field(default_factory=list)
    timestamp: datetime | None = None
    tools: list[str] = Field(default_factory=list)
    usage: dict[str, Any] | None = None


class ConversationContent(BaseModel):
    """Full conversation content for display."""

    id: int
    messages: list[Message]


# Action models


class ScanResult(BaseModel):
    """Result of a directory scan."""

    projects_found: int
    projects_summarized: int = 0
    conversations_found: int
    conversations_new: int
    conversations_updated: int
    conversations_unchanged: int
    conversations_deleted: int
    duration_ms: int


class SummaryRequest(BaseModel):
    """Request to generate a summary."""

    force: bool = False  # Force regeneration even if summary exists


class SummaryResult(BaseModel):
    """Result of summary generation."""

    conversation_id: int
    summary: str
    generated_at: datetime


class DeleteResult(BaseModel):
    """Result of deleting a conversation."""

    conversation_id: int
    deleted: bool
    ignored: bool


# Chat models (Phase 2)


class ChatRequest(BaseModel):
    """Request for natural language query."""

    question: str


class ChatSource(BaseModel):
    """A source conversation referenced in a chat response."""

    conversation_id: int
    relevance: str = "medium"  # high, medium, low


class ChatResponse(BaseModel):
    """Response from natural language query."""

    answer: str
    sources: list[ChatSource] = Field(default_factory=list)


# Chat session models (Phase 2 multi-turn)


class ChatStartRequest(BaseModel):
    """Request to start a chat session."""

    project_id: int | None = None  # None = global scope, int = project-scoped


class ChatStartResponse(BaseModel):
    """Response with session ID for starting a chat."""

    session_id: str
    project_id: int | None = None  # Echo back for confirmation


class ChatMessageRequest(BaseModel):
    """Request to send a message in a chat session."""

    session_id: str
    message: str


class ChatEndRequest(BaseModel):
    """Request to end a chat session."""

    session_id: str


class ChatEndResponse(BaseModel):
    """Response confirming session ended."""

    success: bool

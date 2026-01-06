"""Agent SDK wrapper for generating summaries and answering questions."""

import logging
import os
import uuid
from collections.abc import AsyncIterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    ClaudeSDKError,
    CLINotFoundError,
    ProcessError,
    TextBlock,
    ToolUseBlock,
    create_sdk_mcp_server,
    tool,
)

from ..auth import auth_manager
from ..config import settings

logger = logging.getLogger(__name__)


@contextmanager
def sdk_auth_env():
    """Context manager to set up env vars for SDK auth.

    For CLI auth: removes ANTHROPIC_API_KEY to prevent global env leak.
    For API key auth: sets ANTHROPIC_API_KEY from config.
    Restores original env on exit.
    """
    original_api_key = os.environ.get("ANTHROPIC_API_KEY")
    sdk_env = auth_manager.get_sdk_env_vars()

    try:
        if auth_manager.auth_method == "claude_cli":
            # Ensure global API key doesn't leak into SDK
            os.environ.pop("ANTHROPIC_API_KEY", None)
        else:
            # Set API key for anthropic auth
            for key, value in sdk_env.items():
                os.environ[key] = value
        yield
    finally:
        # Restore original env
        if original_api_key is not None:
            os.environ["ANTHROPIC_API_KEY"] = original_api_key
        elif "ANTHROPIC_API_KEY" in os.environ:
            del os.environ["ANTHROPIC_API_KEY"]

if TYPE_CHECKING:
    from ..database import Database


SUMMARY_SYSTEM_PROMPT = """You are a helpful assistant that summarizes Claude Code conversations.

Your task is to read a conversation transcript and provide a concise 1-2 sentence summary.

Focus on:
- What was the user trying to build or solve
- Key outcomes or current state

Be concise and specific. Do not include preamble like "This conversation..." - just state the summary directly.
"""

PROJECT_SUMMARY_SYSTEM_PROMPT = """You are a helpful assistant that describes software projects.

Given project documentation (CLAUDE.md, README.md, or package.json), provide a single-line description of what the project is.

Requirements:
- Output exactly ONE line (no newlines)
- Maximum 100 characters
- Start with an action verb or noun phrase (e.g., "A web app for...", "CLI tool that...", "React component library for...")
- Be specific about the project's purpose
- Do not include preamble like "This project is..." - just state the description directly
"""

CHAT_SYSTEM_PROMPT = """You are a helpful assistant with access to the user's Claude Code conversation history.

You have access to summaries of all projects and conversations. When you need more detail about a specific conversation, use the get_conversation_content tool to fetch the full message history.

Available data format:
- Projects: id, display_name, summary, conversation_count
- Conversations: id, project, created_at, modified_at, message_count, tokens, tools_used, summary

When referencing specific conversations, include their IDs (e.g., "conversation #42") so the UI can create links.
Be concise and helpful. Cite specific conversations when relevant.
"""


@dataclass
class ChatSession:
    """Represents an active chat session with Claude."""

    session_id: str
    client: ClaudeSDKClient
    project_id: int | None = None  # None = global scope, int = project-scoped
    created_at: datetime = field(default_factory=datetime.utcnow)
    last_activity: datetime = field(default_factory=datetime.utcnow)

    def is_stale(self, max_idle_minutes: int = 30) -> bool:
        """Check if session has been idle too long."""
        idle_time = datetime.utcnow() - self.last_activity
        return idle_time > timedelta(minutes=max_idle_minutes)


class AgentService:
    """Wrapper for Claude Agent SDK - used for summaries (Phase 1) and chat (Phase 2)."""

    def __init__(self):
        self._client: ClaudeSDKClient | None = None
        self._sessions: dict[str, ChatSession] = {}
        self._db: Database | None = None
        self._scanner: Any = None  # Lazy-loaded to avoid circular import

    def set_database(self, db: "Database") -> None:
        """Set database reference for tool access."""
        self._db = db

    def _get_scanner(self) -> Any:
        """Lazy-load scanner to avoid circular import."""
        if self._scanner is None:
            from .scanner import ScannerService
            self._scanner = ScannerService()
        return self._scanner

    def _truncate_messages(
        self,
        messages: list[dict[str, Any]],
        max_messages: int | None = None,
        keep_first: int | None = None,
        keep_last: int | None = None,
    ) -> tuple[list[dict[str, Any]], bool]:
        """Truncate messages if needed, keeping first and last N messages.

        Returns (truncated_messages, was_truncated).
        """
        max_messages = max_messages or settings.summary_max_messages
        keep_first = keep_first or settings.summary_truncate_keep_first
        keep_last = keep_last or settings.summary_truncate_keep_last

        if len(messages) <= max_messages:
            return messages, False

        # Keep first N and last M messages
        truncated = messages[:keep_first] + messages[-keep_last:]
        return truncated, True

    def _format_messages_for_summary(
        self, messages: list[dict[str, Any]], was_truncated: bool
    ) -> str:
        """Format messages into a readable transcript for summarization."""
        lines = []

        if was_truncated:
            lines.append("[Note: This conversation has been truncated for summarization.]")
            lines.append("")

        for msg in messages:
            role = msg.get("role", "unknown").upper()
            content = msg.get("content", [])

            # Extract text content
            text_parts = []
            tools_used = []

            if isinstance(content, str):
                text_parts.append(content)
            elif isinstance(content, list):
                for block in content:
                    if isinstance(block, dict):
                        if block.get("type") == "text":
                            text = block.get("text", "")
                            if text:
                                text_parts.append(text)
                        elif block.get("type") == "tool_use":
                            tool_name = block.get("name", "unknown")
                            tools_used.append(tool_name)

            # Format the message
            if text_parts:
                text = "\n".join(text_parts)
                # Truncate very long messages
                if len(text) > 2000:
                    text = text[:2000] + "... [truncated]"
                lines.append(f"{role}: {text}")

            if tools_used:
                lines.append(f"[Tools used: {', '.join(tools_used)}]")

            lines.append("")

        return "\n".join(lines)

    async def generate_summary(self, messages: list[dict[str, Any]]) -> str:
        """Generate a 1-2 sentence summary of a conversation.

        Args:
            messages: List of message dicts from the conversation

        Returns:
            A concise summary string

        Raises:
            RuntimeError: If SDK is not available or fails
        """
        # Truncate if needed
        truncated_messages, was_truncated = self._truncate_messages(messages)

        # Format for the prompt
        transcript = self._format_messages_for_summary(truncated_messages, was_truncated)

        prompt = f"""Please summarize the following Claude Code conversation in 1-2 sentences:

{transcript}

Summary:"""

        options = ClaudeAgentOptions(
            system_prompt=SUMMARY_SYSTEM_PROMPT,
            allowed_tools=[],  # No tools needed for summarization
            max_turns=1,
            permission_mode="bypassPermissions",
        )

        result_text = ""

        with sdk_auth_env():
            try:
                async with ClaudeSDKClient(options=options) as client:
                    await client.query(prompt)

                    async for message in client.receive_response():
                        if isinstance(message, AssistantMessage):
                            for block in message.content:
                                if isinstance(block, TextBlock):
                                    result_text += block.text
            except CLINotFoundError:
                logger.error("Claude Code CLI not found")
                raise RuntimeError(
                    "Claude Code CLI not found. Please install it: "
                    "npm install -g @anthropic-ai/claude-code"
                )
            except ProcessError as e:
                logger.error(f"SDK process failed: {e}")
                raise RuntimeError(f"SDK process failed: {e.stderr or str(e)}")
            except ClaudeSDKError as e:
                logger.error(f"SDK error: {e}")
                raise RuntimeError(f"SDK error: {str(e)}")

        return result_text.strip()

    async def generate_project_summary(self, readme_content: str) -> str:
        """Generate a 1-line description of a project from its documentation.

        Args:
            readme_content: Content from CLAUDE.md, README.md, or package.json

        Returns:
            A single-line project description (max 100 chars)

        Raises:
            RuntimeError: If SDK is not available or fails
        """
        prompt = f"""Based on the following project documentation, provide a single-line description:

{readme_content}

Description:"""

        options = ClaudeAgentOptions(
            system_prompt=PROJECT_SUMMARY_SYSTEM_PROMPT,
            allowed_tools=[],
            max_turns=1,
            permission_mode="bypassPermissions",
        )

        result_text = ""

        with sdk_auth_env():
            try:
                async with ClaudeSDKClient(options=options) as client:
                    await client.query(prompt)

                    async for message in client.receive_response():
                        if isinstance(message, AssistantMessage):
                            for block in message.content:
                                if isinstance(block, TextBlock):
                                    result_text += block.text
            except CLINotFoundError:
                logger.error("Claude Code CLI not found")
                raise RuntimeError(
                    "Claude Code CLI not found. Please install it: "
                    "npm install -g @anthropic-ai/claude-code"
                )
            except ProcessError as e:
                logger.error(f"SDK process failed: {e}")
                raise RuntimeError(f"SDK process failed: {e.stderr or str(e)}")
            except ClaudeSDKError as e:
                logger.error(f"SDK error: {e}")
                raise RuntimeError(f"SDK error: {str(e)}")

        # Clean up: take first line only and limit to 100 chars
        summary = result_text.strip().split("\n")[0][:100]
        return summary

    def _format_messages_for_agent(self, messages: list[dict[str, Any]]) -> str:
        """Format conversation messages into readable transcript for the agent."""
        lines = []
        for msg in messages[:100]:  # Limit to prevent token overflow
            role = msg.get("role", "unknown").upper()
            content = msg.get("content", [])

            text_parts = []
            if isinstance(content, str):
                text_parts.append(content)
            elif isinstance(content, list):
                for block in content:
                    if isinstance(block, dict) and block.get("type") == "text":
                        text = block.get("text", "")
                        if text:
                            text_parts.append(text[:1000])  # Truncate long messages

            if text_parts:
                lines.append(f"{role}: {' '.join(text_parts)}")

        return "\n\n".join(lines)

    async def _prepare_context_summary(self, project_id: int | None = None) -> str:
        """Prepare summary of projects and conversations for the agent's context.

        Args:
            project_id: If provided, only include conversations from this project.
                       If None, include all conversations (global scope).
        """
        if not self._db:
            return "No database connected."

        if project_id:
            # Project-scoped: get only this project and its conversations
            project = await self._db.get_project(project_id)
            if not project:
                return f"Project {project_id} not found."

            conversations, _ = await self._db.get_conversations(
                project_id=project_id, limit=100
            )

            context_lines = [f"## Project: {project['display_name']}\n"]
            if project.get("summary"):
                context_lines.append(f"Description: {project['summary']}\n")
            context_lines.append(
                f"\n## Conversations in this project ({len(conversations)}):\n"
            )

            for conv in conversations[:50]:
                summary = (
                    conv.get("summary")
                    or conv.get("first_message_preview")
                    or "No summary"
                )
                context_lines.append(f"- **#{conv['id']}**: {summary[:150]}")
        else:
            # Global scope: all projects and conversations
            projects = await self._db.get_all_projects()
            conversations, _ = await self._db.get_conversations(limit=100)

            context_lines = ["## Available Projects\n"]

            for project in projects[:20]:
                summary = project.get("summary") or "No description"
                context_lines.append(
                    f"- **{project['display_name']}** (ID {project['id']}): {summary} "
                    f"({project.get('conversation_count', 0)} conversations)"
                )

            context_lines.append("\n## Recent Conversations\n")

            for conv in conversations[:50]:
                summary = (
                    conv.get("summary")
                    or conv.get("first_message_preview")
                    or "No summary"
                )
                project_name = conv.get("project_name", "Unknown")
                context_lines.append(
                    f"- **#{conv['id']}** ({project_name}): {summary[:150]}"
                )

        return "\n".join(context_lines)

    def _create_conversation_tool(self, project_id: int | None = None) -> Any:
        """Create the tool for fetching full conversation content.

        Args:
            project_id: If provided, restrict tool to only fetch conversations
                       from this project. If None, allow fetching any conversation.
        """

        # Store reference to self for use in closure
        agent_self = self

        @tool(
            "get_conversation_content",
            "Fetch the full message content of a specific conversation by ID. "
            "Use this when you need more detail than the summary provides.",
            {"conversation_id": int}
        )
        async def get_conversation_content(args: dict[str, Any]) -> dict[str, Any]:
            conv_id = args.get("conversation_id")
            if not conv_id:
                return {
                    "content": [{"type": "text", "text": "Error: conversation_id is required"}],
                    "is_error": True
                }

            if not agent_self._db:
                return {
                    "content": [{"type": "text", "text": "Error: Database not connected"}],
                    "is_error": True
                }

            # Get conversation from database
            row = await agent_self._db.get_conversation(conv_id)
            if not row:
                return {
                    "content": [{"type": "text", "text": f"Conversation #{conv_id} not found."}],
                    "is_error": True
                }

            # Check project scope
            if project_id is not None and row["project_id"] != project_id:
                return {
                    "content": [{
                        "type": "text",
                        "text": f"Conversation #{conv_id} is not in the current project scope."
                    }],
                    "is_error": True
                }

            # Load full messages from file
            scanner = agent_self._get_scanner()
            messages = scanner.load_conversation_messages(row["file_path"])

            if not messages:
                return {
                    "content": [{"type": "text", "text": f"No messages found in conversation #{conv_id}."}],
                    "is_error": True
                }

            # Format messages for the agent
            formatted = agent_self._format_messages_for_agent(messages)
            project_name = row.get("project_name", "Unknown")

            return {
                "content": [{
                    "type": "text",
                    "text": f"Full content of conversation #{conv_id} ({project_name}):\n\n{formatted}"
                }]
            }

        return get_conversation_content

    async def start_session(self, project_id: int | None = None) -> str:
        """Start a new chat session and return session ID.

        Args:
            project_id: If provided, scope chat to this project only.
                       If None, chat has global scope across all conversations.

        Raises:
            RuntimeError: If database not connected or SDK is not available
        """
        if not self._db:
            raise RuntimeError("Database not connected. Call set_database() first.")

        session_id = str(uuid.uuid4())

        # Prepare context summary (filtered if project-scoped)
        context_summary = await self._prepare_context_summary(project_id)

        # Create the custom tool (with project filtering if scoped)
        conv_tool = self._create_conversation_tool(project_id)

        # Create SDK MCP server with the tool
        tools_server = create_sdk_mcp_server(
            name="cc_convo",
            version="1.0.0",
            tools=[conv_tool]
        )

        # Build system prompt based on scope
        if project_id:
            project = await self._db.get_project(project_id)
            project_name = project["display_name"] if project else f"Project {project_id}"
            system_prompt = f"""You are a helpful assistant with access to conversations from the project "{project_name}".

{CHAT_SYSTEM_PROMPT}

IMPORTANT: You only have access to conversations within this specific project. If the user asks about conversations from other projects, politely explain that this chat session is scoped to "{project_name}"."""
        else:
            system_prompt = CHAT_SYSTEM_PROMPT

        # Configure options
        options = ClaudeAgentOptions(
            system_prompt=system_prompt,
            mcp_servers={"cc_convo": tools_server},
            allowed_tools=["mcp__cc_convo__get_conversation_content"],
            max_turns=10,  # Allow multi-turn tool usage
            permission_mode="bypassPermissions",
        )

        # Create client (don't use context manager since we need to keep it alive)
        # Use sdk_auth_env to set up auth env vars during client creation and connect
        with sdk_auth_env():
            client = ClaudeSDKClient(options=options)

            try:
                await client.connect()

                # Send initial context as first message to prime the agent
                if project_id:
                    initial_prompt = f"""Here is a summary of the project's conversation history:

{context_summary}

The user will now ask questions about conversations in this project. Use the get_conversation_content tool when you need more detail about specific conversations. Respond with a brief greeting acknowledging you're ready to help with this project."""
                else:
                    initial_prompt = f"""Here is a summary of the user's conversation history:

{context_summary}

The user will now ask questions about their conversation history. Use the get_conversation_content tool when you need more detail about specific conversations. Respond with a brief greeting acknowledging you're ready to help."""

                await client.query(initial_prompt)

                # Consume the initial response (acknowledgment) - don't yield to caller
                async for _ in client.receive_response():
                    pass
            except CLINotFoundError:
                logger.error("Claude Code CLI not found")
                raise RuntimeError(
                    "Claude Code CLI not found. Please install it: "
                    "npm install -g @anthropic-ai/claude-code"
                )
            except ProcessError as e:
                logger.error(f"SDK process failed during session start: {e}")
                raise RuntimeError(f"SDK process failed: {e.stderr or str(e)}")
            except ClaudeSDKError as e:
                logger.error(f"SDK error during session start: {e}")
                raise RuntimeError(f"SDK error: {str(e)}")

        # Store session with project_id
        self._sessions[session_id] = ChatSession(
            session_id=session_id,
            client=client,
            project_id=project_id,
        )

        logger.info(f"Started chat session {session_id} (project_id={project_id})")
        return session_id

    async def send_message(self, session_id: str, message: str) -> AsyncIterator[dict[str, Any]]:
        """Send a message and stream the response."""
        session = self._sessions.get(session_id)
        if not session:
            yield {"type": "error", "content": "Session not found or expired"}
            return

        # Update last activity timestamp
        session.last_activity = datetime.utcnow()

        # Send the user's message
        await session.client.query(message)

        # Stream the response
        sources_mentioned: set[int] = set()

        async for msg in session.client.receive_response():
            if isinstance(msg, AssistantMessage):
                for block in msg.content:
                    if isinstance(block, TextBlock):
                        yield {"type": "text", "content": block.text}
                    elif isinstance(block, ToolUseBlock):
                        # Check if it's our conversation content tool
                        if block.name == "mcp__cc_convo__get_conversation_content":
                            conv_id = block.input.get("conversation_id")
                            if conv_id and conv_id not in sources_mentioned:
                                sources_mentioned.add(conv_id)
                                yield {"type": "source", "conversation_id": conv_id}

        # Update last activity after response completes
        session.last_activity = datetime.utcnow()

        yield {"type": "done"}

    async def end_session(self, session_id: str) -> bool:
        """End a chat session and cleanup."""
        session = self._sessions.pop(session_id, None)
        if session:
            try:
                await session.client.disconnect()
                logger.info(f"Ended chat session {session_id}")
            except Exception as e:
                logger.warning(f"Error disconnecting session {session_id}: {e}")
            return True
        return False

    async def cleanup_stale_sessions(self, max_idle_minutes: int = 30) -> int:
        """Remove sessions that have been idle too long.

        Args:
            max_idle_minutes: Maximum idle time before a session is considered stale.

        Returns:
            Number of sessions cleaned up.
        """
        stale_session_ids = [
            sid for sid, session in self._sessions.items()
            if session.is_stale(max_idle_minutes)
        ]

        for sid in stale_session_ids:
            logger.info(f"Cleaning up stale session {sid}")
            await self.end_session(sid)

        if stale_session_ids:
            logger.info(f"Cleaned up {len(stale_session_ids)} stale sessions")

        return len(stale_session_ids)

    async def chat_query(self, question: str, context: dict[str, Any]) -> dict[str, Any]:
        """Answer natural language questions about conversation history.

        Deprecated: Use start_session/send_message/end_session for multi-turn chat.
        This method is kept for backwards compatibility.
        """
        # For backwards compat, create a one-off session
        try:
            session_id = await self.start_session()
            result_text = ""
            sources = []

            async for chunk in self.send_message(session_id, question):
                if chunk["type"] == "text":
                    result_text += chunk.get("content", "")
                elif chunk["type"] == "source":
                    sources.append({"conversation_id": chunk["conversation_id"], "relevance": "high"})

            await self.end_session(session_id)

            return {
                "answer": result_text,
                "sources": sources,
            }
        except Exception as e:
            return {
                "answer": f"Error processing query: {str(e)}",
                "sources": [],
            }

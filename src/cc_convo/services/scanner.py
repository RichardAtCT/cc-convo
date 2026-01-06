"""Scanner service for discovering and parsing Claude Code conversations."""

import hashlib
import json
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from ..config import settings
from ..database import db
from ..models import ScanResult


@dataclass
class ParsedConversation:
    """Parsed metadata from a conversation file."""

    file_path: str
    file_name: str
    created_at: datetime | None
    modified_at: datetime | None
    message_count: int
    human_message_count: int
    assistant_message_count: int
    total_input_tokens: int
    total_output_tokens: int
    tools_used: list[str]
    first_message_preview: str | None
    file_hash: str


class ScannerService:
    """Service for scanning and parsing Claude Code conversations."""

    def __init__(self, projects_path: Path | None = None):
        self.projects_path = projects_path or settings.claude_projects_path

    def parse_directory_name(self, directory_name: str) -> str:
        """Convert directory name to human-readable display name.

        Example: '-Users-richard-projects-wine-app' -> 'wine-app'
        """
        # Remove leading dash
        if directory_name.startswith("-"):
            directory_name = directory_name[1:]

        # Split by dash and try to find the last meaningful part
        parts = directory_name.split("-")

        # Look for 'projects' and take everything after it
        try:
            projects_idx = parts.index("projects")
            if projects_idx < len(parts) - 1:
                return "-".join(parts[projects_idx + 1 :])
        except ValueError:
            pass

        # Fallback: take the last part
        return parts[-1] if parts else directory_name

    def decode_directory_to_path(self, directory_name: str) -> Path | None:
        """Decode a Claude projects directory name back to the original project path.

        Example: '-Users-richard-projects-wine-app' -> Path('/Users/richard/projects/wine-app')

        Since dashes can be either path separators OR literal dashes in folder names,
        we recursively find valid paths by checking which combinations exist.
        """
        # Remove leading dash
        if directory_name.startswith("-"):
            directory_name = directory_name[1:]

        parts = directory_name.split("-")
        return self._find_valid_path(Path("/"), parts)

    def _find_valid_path(self, current: Path, remaining_parts: list[str]) -> Path | None:
        """Recursively find a valid path by trying different dash interpretations."""
        if not remaining_parts:
            return current if current.is_dir() else None

        # Try combining 1, 2, 3... parts with dashes to find existing directories
        for i in range(1, len(remaining_parts) + 1):
            # Combine first i parts with dashes (treating them as a single folder name)
            folder_name = "-".join(remaining_parts[:i])
            candidate = current / folder_name

            if candidate.exists() and candidate.is_dir():
                # Found a valid directory, recurse with remaining parts
                result = self._find_valid_path(candidate, remaining_parts[i:])
                if result is not None:
                    return result

        return None

    def find_project_readme(self, project_path: Path) -> str | None:
        """Find and read a project description file (CLAUDE.md, README.md, or package.json).

        Returns the first 2000 characters of the content, or None if not found.
        """
        # Files to look for, in priority order
        readme_files = ["CLAUDE.md", "README.md", "readme.md", "README", "package.json"]

        for filename in readme_files:
            file_path = project_path / filename
            if file_path.exists() and file_path.is_file():
                try:
                    content = file_path.read_text(encoding="utf-8")
                    # Return first 2000 chars
                    return content[:2000]
                except (OSError, UnicodeDecodeError):
                    continue

        return None

    def compute_file_hash(self, file_path: Path) -> str:
        """Compute MD5 hash of a file for change detection."""
        hasher = hashlib.md5()
        try:
            with open(file_path, "rb") as f:
                for chunk in iter(lambda: f.read(8192), b""):
                    hasher.update(chunk)
            return hasher.hexdigest()
        except OSError:
            return ""

    def parse_jsonl_file(self, file_path: Path) -> ParsedConversation | None:
        """Parse a JSONL conversation file and extract metadata."""
        if not file_path.exists():
            return None

        # Compute hash first
        file_hash = self.compute_file_hash(file_path)

        # Parse messages
        messages: list[dict[str, Any]] = []
        first_timestamp: datetime | None = None
        last_timestamp: datetime | None = None
        human_count = 0
        assistant_count = 0
        total_input_tokens = 0
        total_output_tokens = 0
        tools_used: set[str] = set()
        first_human_message: str | None = None

        try:
            with open(file_path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue

                    try:
                        record = json.loads(line)
                    except json.JSONDecodeError:
                        continue

                    # Skip non-message records
                    record_type = record.get("type")
                    if record_type in ("summary", "file-history-snapshot"):
                        continue

                    # Skip meta messages and sidechain (warmup) messages
                    if record.get("isMeta") or record.get("isSidechain"):
                        continue

                    # Must have a message object
                    message = record.get("message")
                    if not message:
                        continue

                    # Skip warmup messages by content
                    content = message.get("content")
                    if content == "Warmup" or (isinstance(content, list) and len(content) == 1
                            and isinstance(content[0], dict) and content[0].get("text") == "Warmup"):
                        continue

                    messages.append(record)

                    # Extract timestamp
                    timestamp_str = record.get("timestamp")
                    if timestamp_str:
                        try:
                            timestamp = datetime.fromisoformat(
                                timestamp_str.replace("Z", "+00:00")
                            )
                            if first_timestamp is None:
                                first_timestamp = timestamp
                            last_timestamp = timestamp
                        except (ValueError, TypeError):
                            pass

                    # Count by role
                    role = message.get("role")
                    if role == "user":
                        human_count += 1
                    elif role == "assistant":
                        assistant_count += 1

                    # Extract usage
                    usage = message.get("usage", {})
                    if usage:
                        total_input_tokens += usage.get("input_tokens", 0)
                        total_output_tokens += usage.get("output_tokens", 0)

                    # Extract tools and first human message from content
                    content = message.get("content", [])
                    if isinstance(content, list):
                        for block in content:
                            if isinstance(block, dict):
                                block_type = block.get("type")
                                if block_type == "tool_use":
                                    tool_name = block.get("name")
                                    if tool_name:
                                        tools_used.add(tool_name)
                                elif block_type == "text" and role == "user":
                                    if first_human_message is None:
                                        text = block.get("text", "")
                                        if text and not text.startswith("<"):
                                            # Skip XML-like content (commands, etc.)
                                            first_human_message = text[:500]
                    elif isinstance(content, str) and role == "user":
                        if first_human_message is None and not content.startswith("<"):
                            first_human_message = content[:500]

        except OSError:
            return None

        # Return None for empty files
        if not messages:
            return None

        return ParsedConversation(
            file_path=str(file_path),
            file_name=file_path.name,
            created_at=first_timestamp,
            modified_at=last_timestamp,
            message_count=len(messages),
            human_message_count=human_count,
            assistant_message_count=assistant_count,
            total_input_tokens=total_input_tokens,
            total_output_tokens=total_output_tokens,
            tools_used=sorted(tools_used),
            first_message_preview=first_human_message,
            file_hash=file_hash,
        )

    def discover_projects(self) -> list[tuple[str, Path]]:
        """Discover all project directories.

        Returns list of (directory_name, path) tuples.
        """
        if not self.projects_path.exists():
            return []

        projects = []
        for item in self.projects_path.iterdir():
            if item.is_dir() and item.name.startswith("-"):
                projects.append((item.name, item))

        return projects

    def discover_conversations(self, project_path: Path) -> list[Path]:
        """Discover all conversation files in a project directory."""
        if not project_path.exists():
            return []

        return list(project_path.glob("*.jsonl"))

    async def scan(self) -> ScanResult:
        """Perform a full scan of the conversations directory."""
        start_time = time.time()

        projects_found = 0
        conversations_found = 0
        conversations_new = 0
        conversations_updated = 0
        conversations_unchanged = 0
        all_file_paths: set[str] = set()

        # Get ignored paths to skip
        ignored_paths = await db.get_ignored_paths()

        # Discover and process projects
        for directory_name, project_path in self.discover_projects():
            display_name = self.parse_directory_name(directory_name)

            # Skip cc-convo's own conversations (generated by Agent SDK)
            if display_name == "cc-convo":
                continue

            projects_found += 1

            # Upsert project
            project_id = await db.upsert_project(directory_name, display_name)

            # Process conversations
            for conv_path in self.discover_conversations(project_path):
                file_path_str = str(conv_path)

                # Skip ignored paths
                if file_path_str in ignored_paths:
                    continue

                conversations_found += 1
                all_file_paths.add(file_path_str)

                # Parse the file
                parsed = self.parse_jsonl_file(conv_path)

                # If no valid messages (e.g., only warmups), delete existing and skip
                if parsed is None:
                    existing = await db.get_conversation_by_path(file_path_str)
                    if existing:
                        await db.delete_conversation(existing["id"])
                    continue

                # Check if this is new/updated/unchanged
                existing = await db.get_conversation_by_path(file_path_str)
                if existing is None:
                    conversations_new += 1
                elif existing.get("file_hash") != parsed.file_hash:
                    conversations_updated += 1
                else:
                    conversations_unchanged += 1

                # Upsert conversation
                await db.upsert_conversation(
                    project_id=project_id,
                    file_path=parsed.file_path,
                    file_name=parsed.file_name,
                    created_at=parsed.created_at,
                    modified_at=parsed.modified_at,
                    message_count=parsed.message_count,
                    human_message_count=parsed.human_message_count,
                    assistant_message_count=parsed.assistant_message_count,
                    total_input_tokens=parsed.total_input_tokens,
                    total_output_tokens=parsed.total_output_tokens,
                    tools_used=parsed.tools_used,
                    first_message_preview=parsed.first_message_preview,
                    file_hash=parsed.file_hash,
                )

        # Delete stale conversations (but not ignored ones - they're already deleted)
        conversations_deleted = await db.delete_stale_conversations(all_file_paths | ignored_paths)

        duration_ms = int((time.time() - start_time) * 1000)

        return ScanResult(
            projects_found=projects_found,
            conversations_found=conversations_found,
            conversations_new=conversations_new,
            conversations_updated=conversations_updated,
            conversations_unchanged=conversations_unchanged,
            conversations_deleted=conversations_deleted,
            duration_ms=duration_ms,
        )

    def load_conversation_messages(self, file_path: str) -> list[dict[str, Any]]:
        """Load all messages from a conversation file for display."""
        path = Path(file_path)
        if not path.exists():
            return []

        messages: list[dict[str, Any]] = []

        try:
            with open(path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue

                    try:
                        record = json.loads(line)
                    except json.JSONDecodeError:
                        continue

                    # Skip non-message records
                    record_type = record.get("type")
                    if record_type in ("summary", "file-history-snapshot"):
                        continue

                    # Skip meta messages and sidechain (warmup) messages
                    if record.get("isSidechain") or record.get("isMeta"):
                        continue

                    message = record.get("message")
                    if not message:
                        continue

                    # Skip warmup messages by content
                    msg_content = message.get("content")
                    if msg_content == "Warmup":
                        continue
                    if (isinstance(msg_content, list) and len(msg_content) == 1
                            and isinstance(msg_content[0], dict) and msg_content[0].get("text") == "Warmup"):
                        continue

                    # Build simplified message for display
                    content = message.get("content", [])
                    tools: list[str] = []

                    # Extract tool names
                    if isinstance(content, list):
                        for block in content:
                            if isinstance(block, dict) and block.get("type") == "tool_use":
                                tool_name = block.get("name")
                                if tool_name:
                                    tools.append(tool_name)

                    messages.append(
                        {
                            "uuid": record.get("uuid", ""),
                            "role": message.get("role", "unknown"),
                            "content": content,
                            "timestamp": record.get("timestamp"),
                            "tools": tools,
                            "usage": message.get("usage"),
                        }
                    )

        except OSError:
            return []

        return messages

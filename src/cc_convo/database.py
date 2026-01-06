"""SQLite database layer for storing conversation metadata and summaries."""

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import aiosqlite

from .config import settings


def utcnow() -> datetime:
    """Return current UTC time as timezone-aware datetime."""
    return datetime.now(timezone.utc)

# SQL schema
SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    directory_name TEXT UNIQUE NOT NULL,
    display_name TEXT NOT NULL,
    first_seen_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    summary TEXT,
    summary_generated_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS conversations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    file_path TEXT UNIQUE NOT NULL,
    file_name TEXT NOT NULL,
    created_at TIMESTAMP,
    modified_at TIMESTAMP,
    message_count INTEGER,
    human_message_count INTEGER,
    assistant_message_count INTEGER,
    total_input_tokens INTEGER,
    total_output_tokens INTEGER,
    tools_used TEXT,
    first_message_preview TEXT,
    summary TEXT,
    summary_generated_at TIMESTAMP,
    file_hash TEXT,
    last_scanned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (project_id) REFERENCES projects(id)
);

CREATE TABLE IF NOT EXISTS ignored_paths (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_path TEXT UNIQUE NOT NULL,
    ignored_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_conversations_project ON conversations(project_id);
CREATE INDEX IF NOT EXISTS idx_conversations_modified ON conversations(modified_at DESC);
CREATE INDEX IF NOT EXISTS idx_conversations_file_path ON conversations(file_path);
CREATE INDEX IF NOT EXISTS idx_ignored_paths_file_path ON ignored_paths(file_path);
"""


class Database:
    """Async SQLite database wrapper."""

    def __init__(self, db_path: Path | None = None):
        self.db_path = db_path or settings.database_path
        self._connection: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        """Connect to the database and ensure schema exists."""
        # Ensure directory exists
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

        self._connection = await aiosqlite.connect(self.db_path)
        self._connection.row_factory = aiosqlite.Row

        # Create tables
        await self._connection.executescript(SCHEMA)
        await self._connection.commit()

        # Run migrations for existing databases
        await self._run_migrations()

    async def close(self) -> None:
        """Close the database connection."""
        if self._connection:
            await self._connection.close()
            self._connection = None

    async def _run_migrations(self) -> None:
        """Run database migrations for schema changes."""
        # Check if projects table has summary columns
        cursor = await self.connection.execute("PRAGMA table_info(projects)")
        columns = {row[1] for row in await cursor.fetchall()}

        if "summary" not in columns:
            await self.connection.execute(
                "ALTER TABLE projects ADD COLUMN summary TEXT"
            )
            await self.connection.execute(
                "ALTER TABLE projects ADD COLUMN summary_generated_at TIMESTAMP"
            )
            await self.connection.commit()

    @property
    def connection(self) -> aiosqlite.Connection:
        """Get the database connection, raising if not connected."""
        if not self._connection:
            raise RuntimeError("Database not connected. Call connect() first.")
        return self._connection

    # Project operations

    async def upsert_project(self, directory_name: str, display_name: str) -> int:
        """Insert or update a project, returning its ID."""
        cursor = await self.connection.execute(
            """
            INSERT INTO projects (directory_name, display_name)
            VALUES (?, ?)
            ON CONFLICT(directory_name) DO UPDATE SET
                display_name = excluded.display_name
            RETURNING id
            """,
            (directory_name, display_name),
        )
        row = await cursor.fetchone()
        await self.connection.commit()
        return row["id"]

    async def get_project_by_directory(self, directory_name: str) -> dict[str, Any] | None:
        """Get a project by its directory name."""
        cursor = await self.connection.execute(
            "SELECT * FROM projects WHERE directory_name = ?",
            (directory_name,),
        )
        row = await cursor.fetchone()
        return dict(row) if row else None

    async def get_all_projects(self) -> list[dict[str, Any]]:
        """Get all projects with conversation counts and last activity."""
        cursor = await self.connection.execute(
            """
            SELECT
                p.*,
                COUNT(c.id) as conversation_count,
                MAX(c.modified_at) as last_activity
            FROM projects p
            LEFT JOIN conversations c ON c.project_id = p.id
            GROUP BY p.id
            ORDER BY last_activity DESC NULLS LAST
            """
        )
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]

    async def get_project(self, project_id: int) -> dict[str, Any] | None:
        """Get a project by ID with conversation count and last activity."""
        cursor = await self.connection.execute(
            """
            SELECT
                p.*,
                COUNT(c.id) as conversation_count,
                MAX(c.modified_at) as last_activity
            FROM projects p
            LEFT JOIN conversations c ON c.project_id = p.id
            WHERE p.id = ?
            GROUP BY p.id
            """,
            (project_id,),
        )
        row = await cursor.fetchone()
        return dict(row) if row else None

    async def get_projects_without_summary(self) -> list[dict[str, Any]]:
        """Get all projects that don't have a summary yet."""
        cursor = await self.connection.execute(
            """
            SELECT * FROM projects
            WHERE summary IS NULL
            ORDER BY first_seen_at DESC
            """
        )
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]

    async def update_project_summary(self, project_id: int, summary: str) -> None:
        """Update the summary for a project."""
        await self.connection.execute(
            """
            UPDATE projects
            SET summary = ?, summary_generated_at = ?
            WHERE id = ?
            """,
            (summary, utcnow().isoformat(), project_id),
        )
        await self.connection.commit()

    # Conversation operations

    async def upsert_conversation(
        self,
        project_id: int,
        file_path: str,
        file_name: str,
        created_at: datetime | None,
        modified_at: datetime | None,
        message_count: int,
        human_message_count: int,
        assistant_message_count: int,
        total_input_tokens: int,
        total_output_tokens: int,
        tools_used: list[str],
        first_message_preview: str | None,
        file_hash: str,
    ) -> int:
        """Insert or update a conversation, preserving existing summary if hash matches."""
        tools_json = json.dumps(tools_used)

        # Check if conversation exists and hash matches (to preserve summary)
        cursor = await self.connection.execute(
            "SELECT id, file_hash, summary, summary_generated_at FROM conversations WHERE file_path = ?",
            (file_path,),
        )
        existing = await cursor.fetchone()

        if existing and existing["file_hash"] == file_hash:
            # Hash matches, just update last_scanned_at
            await self.connection.execute(
                "UPDATE conversations SET last_scanned_at = ? WHERE id = ?",
                (utcnow().isoformat(), existing["id"]),
            )
            await self.connection.commit()
            return existing["id"]

        # Insert or update with new data (summary will be cleared if hash changed)
        cursor = await self.connection.execute(
            """
            INSERT INTO conversations (
                project_id, file_path, file_name, created_at, modified_at,
                message_count, human_message_count, assistant_message_count,
                total_input_tokens, total_output_tokens, tools_used,
                first_message_preview, file_hash, last_scanned_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(file_path) DO UPDATE SET
                project_id = excluded.project_id,
                file_name = excluded.file_name,
                created_at = excluded.created_at,
                modified_at = excluded.modified_at,
                message_count = excluded.message_count,
                human_message_count = excluded.human_message_count,
                assistant_message_count = excluded.assistant_message_count,
                total_input_tokens = excluded.total_input_tokens,
                total_output_tokens = excluded.total_output_tokens,
                tools_used = excluded.tools_used,
                first_message_preview = excluded.first_message_preview,
                file_hash = excluded.file_hash,
                last_scanned_at = excluded.last_scanned_at,
                summary = CASE
                    WHEN conversations.file_hash = excluded.file_hash
                    THEN conversations.summary
                    ELSE NULL
                END,
                summary_generated_at = CASE
                    WHEN conversations.file_hash = excluded.file_hash
                    THEN conversations.summary_generated_at
                    ELSE NULL
                END
            RETURNING id
            """,
            (
                project_id,
                file_path,
                file_name,
                created_at.isoformat() if created_at else None,
                modified_at.isoformat() if modified_at else None,
                message_count,
                human_message_count,
                assistant_message_count,
                total_input_tokens,
                total_output_tokens,
                tools_json,
                first_message_preview,
                file_hash,
                utcnow().isoformat(),
            ),
        )
        row = await cursor.fetchone()
        await self.connection.commit()
        return row["id"]

    async def get_conversation_by_path(self, file_path: str) -> dict[str, Any] | None:
        """Get a conversation by file path."""
        cursor = await self.connection.execute(
            "SELECT * FROM conversations WHERE file_path = ?",
            (file_path,),
        )
        row = await cursor.fetchone()
        return dict(row) if row else None

    async def get_conversation(self, conversation_id: int) -> dict[str, Any] | None:
        """Get a conversation by ID."""
        cursor = await self.connection.execute(
            """
            SELECT c.*, p.display_name as project_name
            FROM conversations c
            JOIN projects p ON p.id = c.project_id
            WHERE c.id = ?
            """,
            (conversation_id,),
        )
        row = await cursor.fetchone()
        if row:
            result = dict(row)
            result["tools_used"] = json.loads(result["tools_used"]) if result["tools_used"] else []
            return result
        return None

    async def get_conversations(
        self,
        project_id: int | None = None,
        search: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        """Get conversations with optional filtering, returns (conversations, total_count)."""
        conditions = []
        params: list[Any] = []

        if project_id is not None:
            conditions.append("c.project_id = ?")
            params.append(project_id)

        if search:
            conditions.append(
                "(c.first_message_preview LIKE ? OR c.summary LIKE ? OR p.display_name LIKE ?)"
            )
            search_pattern = f"%{search}%"
            params.extend([search_pattern, search_pattern, search_pattern])

        where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""

        # Get total count
        count_cursor = await self.connection.execute(
            f"""
            SELECT COUNT(*) as total
            FROM conversations c
            JOIN projects p ON p.id = c.project_id
            {where_clause}
            """,
            params,
        )
        count_row = await count_cursor.fetchone()
        total = count_row["total"]

        # Get paginated results
        cursor = await self.connection.execute(
            f"""
            SELECT c.*, p.display_name as project_name
            FROM conversations c
            JOIN projects p ON p.id = c.project_id
            {where_clause}
            ORDER BY c.modified_at DESC NULLS LAST
            LIMIT ? OFFSET ?
            """,
            params + [limit, offset],
        )
        rows = await cursor.fetchall()
        conversations = []
        for row in rows:
            conv = dict(row)
            conv["tools_used"] = json.loads(conv["tools_used"]) if conv["tools_used"] else []
            conversations.append(conv)

        return conversations, total

    async def update_summary(
        self,
        conversation_id: int,
        summary: str,
    ) -> None:
        """Update the summary for a conversation."""
        await self.connection.execute(
            """
            UPDATE conversations
            SET summary = ?, summary_generated_at = ?
            WHERE id = ?
            """,
            (summary, utcnow().isoformat(), conversation_id),
        )
        await self.connection.commit()

    async def delete_stale_conversations(self, current_file_paths: set[str]) -> int:
        """Delete conversations that no longer exist on disk."""
        if not current_file_paths:
            return 0

        cursor = await self.connection.execute("SELECT id, file_path FROM conversations")
        rows = await cursor.fetchall()

        stale_ids = [row["id"] for row in rows if row["file_path"] not in current_file_paths]

        if stale_ids:
            placeholders = ",".join("?" * len(stale_ids))
            await self.connection.execute(
                f"DELETE FROM conversations WHERE id IN ({placeholders})",
                stale_ids,
            )
            await self.connection.commit()

        return len(stale_ids)

    # Ignore path operations

    async def ignore_path(self, file_path: str) -> None:
        """Add a file path to the ignored list."""
        await self.connection.execute(
            """
            INSERT OR IGNORE INTO ignored_paths (file_path, ignored_at)
            VALUES (?, ?)
            """,
            (file_path, utcnow().isoformat()),
        )
        await self.connection.commit()

    async def get_ignored_paths(self) -> set[str]:
        """Get all ignored file paths."""
        cursor = await self.connection.execute("SELECT file_path FROM ignored_paths")
        rows = await cursor.fetchall()
        return {row["file_path"] for row in rows}

    async def delete_conversation(self, conversation_id: int) -> str | None:
        """Delete a conversation by ID. Returns the file_path if found."""
        # Get the file path first
        cursor = await self.connection.execute(
            "SELECT file_path FROM conversations WHERE id = ?",
            (conversation_id,),
        )
        row = await cursor.fetchone()
        if not row:
            return None

        file_path = row["file_path"]

        # Delete the conversation
        await self.connection.execute(
            "DELETE FROM conversations WHERE id = ?",
            (conversation_id,),
        )
        await self.connection.commit()

        return file_path

    async def clear_all_hashes(self) -> int:
        """Clear all file hashes to force re-processing on next scan."""
        cursor = await self.connection.execute(
            "UPDATE conversations SET file_hash = NULL"
        )
        await self.connection.commit()
        return cursor.rowcount


# Global database instance
db = Database()

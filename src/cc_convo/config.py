"""Configuration settings for the conversation manager."""

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Settings:
    """Application settings with defaults that can be overridden via environment variables."""

    # Paths
    claude_projects_path: Path
    database_path: Path

    # Server
    server_host: str
    server_port: int

    # CORS
    cors_origins: list[str]

    # Summary settings
    summary_max_messages: int
    summary_truncate_keep_first: int
    summary_truncate_keep_last: int

    @classmethod
    def from_env(cls) -> "Settings":
        """Create settings from environment variables with sensible defaults."""
        home = Path.home()

        claude_projects_path = Path(
            os.getenv("CLAUDE_PROJECTS_PATH", home / ".claude" / "projects")
        ).expanduser()

        database_dir = Path(
            os.getenv("DATABASE_DIR", home / ".claude-conversation-manager")
        ).expanduser()
        database_path = database_dir / "conversations.db"

        # Parse CORS origins from comma-separated env var
        cors_origins_str = os.getenv("CORS_ORIGINS", "")
        if cors_origins_str:
            cors_origins = [origin.strip() for origin in cors_origins_str.split(",")]
        else:
            cors_origins = ["http://localhost:8765", "http://127.0.0.1:8765"]

        return cls(
            claude_projects_path=claude_projects_path,
            database_path=database_path,
            server_host=os.getenv("SERVER_HOST", "127.0.0.1"),
            server_port=int(os.getenv("SERVER_PORT", "8765")),
            cors_origins=cors_origins,
            summary_max_messages=int(os.getenv("SUMMARY_MAX_MESSAGES", "50")),
            summary_truncate_keep_first=int(os.getenv("SUMMARY_TRUNCATE_KEEP_FIRST", "10")),
            summary_truncate_keep_last=int(os.getenv("SUMMARY_TRUNCATE_KEEP_LAST", "20")),
        )


# Global settings instance
settings = Settings.from_env()

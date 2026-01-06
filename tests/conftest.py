"""Pytest fixtures for cc-convo tests."""

import json
import tempfile
from pathlib import Path

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from cc_convo.database import Database
from cc_convo.main import app


@pytest.fixture
def sample_jsonl_content() -> str:
    """Return sample JSONL content for testing."""
    return Path(__file__).parent.joinpath("fixtures/sample_conversation.jsonl").read_text()


@pytest.fixture
def sample_project_dir(tmp_path: Path, sample_jsonl_content: str) -> Path:
    """Create a sample project directory structure for testing."""
    # Create project directory
    project_dir = tmp_path / "-Users-test-projects-myapp"
    project_dir.mkdir()

    # Create conversation file
    conv_file = project_dir / "test-conversation.jsonl"
    conv_file.write_text(sample_jsonl_content)

    # Create empty conversation file
    empty_file = project_dir / "empty-conversation.jsonl"
    empty_file.write_text("")

    return tmp_path


@pytest_asyncio.fixture
async def test_db(tmp_path: Path) -> Database:
    """Create an in-memory test database."""
    db_path = tmp_path / "test.db"
    database = Database(db_path=db_path)
    await database.connect()
    yield database
    await database.close()


@pytest_asyncio.fixture
async def client(test_db: Database) -> AsyncClient:
    """Create a test client with the test database."""
    # Patch the global db
    from cc_convo import database

    original_db = database.db
    database.db = test_db

    # Need to also patch it in the routes
    from cc_convo.routes import projects, conversations, actions

    projects.db = test_db
    conversations.db = test_db
    actions.db = test_db

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac

    # Restore
    database.db = original_db


@pytest.fixture
def sample_messages() -> list[dict]:
    """Return sample parsed messages for testing."""
    return [
        {
            "uuid": "msg-1",
            "role": "user",
            "content": "Hello, can you help me?",
            "timestamp": "2025-01-01T10:00:00.000Z",
            "tools": [],
            "usage": None,
        },
        {
            "uuid": "msg-2",
            "role": "assistant",
            "content": [{"type": "text", "text": "Of course! How can I help?"}],
            "timestamp": "2025-01-01T10:00:15.000Z",
            "tools": [],
            "usage": {"input_tokens": 100, "output_tokens": 50},
        },
        {
            "uuid": "msg-3",
            "role": "user",
            "content": "Write a function to add two numbers",
            "timestamp": "2025-01-01T10:01:00.000Z",
            "tools": [],
            "usage": None,
        },
        {
            "uuid": "msg-4",
            "role": "assistant",
            "content": [
                {"type": "text", "text": "Here's the function:"},
                {
                    "type": "tool_use",
                    "id": "tool-1",
                    "name": "Write",
                    "input": {"file_path": "add.py", "content": "def add(a, b): return a + b"},
                },
            ],
            "timestamp": "2025-01-01T10:01:30.000Z",
            "tools": ["Write"],
            "usage": {"input_tokens": 150, "output_tokens": 100},
        },
    ]

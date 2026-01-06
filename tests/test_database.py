"""Tests for the database layer."""

from datetime import datetime

import pytest

from cc_convo.database import Database


class TestDatabaseConnection:
    """Tests for database connection."""

    @pytest.mark.asyncio
    async def test_connect_creates_tables(self, test_db: Database):
        # Tables should be created on connect
        cursor = await test_db.connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )
        tables = await cursor.fetchall()
        table_names = [t["name"] for t in tables]

        assert "projects" in table_names
        assert "conversations" in table_names


class TestProjectOperations:
    """Tests for project CRUD operations."""

    @pytest.mark.asyncio
    async def test_upsert_project_creates_new(self, test_db: Database):
        project_id = await test_db.upsert_project(
            directory_name="-Users-test-projects-myapp",
            display_name="myapp",
        )

        assert project_id > 0

        project = await test_db.get_project_by_directory("-Users-test-projects-myapp")
        assert project is not None
        assert project["display_name"] == "myapp"

    @pytest.mark.asyncio
    async def test_upsert_project_updates_existing(self, test_db: Database):
        # Create project
        await test_db.upsert_project(
            directory_name="-Users-test-projects-myapp",
            display_name="myapp",
        )

        # Update project
        await test_db.upsert_project(
            directory_name="-Users-test-projects-myapp",
            display_name="myapp-updated",
        )

        project = await test_db.get_project_by_directory("-Users-test-projects-myapp")
        assert project["display_name"] == "myapp-updated"

    @pytest.mark.asyncio
    async def test_get_all_projects(self, test_db: Database):
        await test_db.upsert_project("-Users-test-project1", "project1")
        await test_db.upsert_project("-Users-test-project2", "project2")

        projects = await test_db.get_all_projects()

        assert len(projects) == 2


class TestConversationOperations:
    """Tests for conversation CRUD operations."""

    @pytest.mark.asyncio
    async def test_upsert_conversation_creates_new(self, test_db: Database):
        project_id = await test_db.upsert_project("-Users-test-myapp", "myapp")

        conv_id = await test_db.upsert_conversation(
            project_id=project_id,
            file_path="/path/to/conv.jsonl",
            file_name="conv.jsonl",
            created_at=datetime(2025, 1, 1, 10, 0, 0),
            modified_at=datetime(2025, 1, 1, 11, 0, 0),
            message_count=10,
            human_message_count=5,
            assistant_message_count=5,
            total_input_tokens=1000,
            total_output_tokens=500,
            tools_used=["Read", "Write"],
            first_message_preview="Hello!",
            file_hash="abc123",
        )

        assert conv_id > 0

        conv = await test_db.get_conversation(conv_id)
        assert conv is not None
        assert conv["message_count"] == 10
        assert conv["tools_used"] == ["Read", "Write"]

    @pytest.mark.asyncio
    async def test_upsert_conversation_preserves_summary_if_hash_unchanged(
        self, test_db: Database
    ):
        project_id = await test_db.upsert_project("-Users-test-myapp", "myapp")

        # Create conversation
        conv_id = await test_db.upsert_conversation(
            project_id=project_id,
            file_path="/path/to/conv.jsonl",
            file_name="conv.jsonl",
            created_at=datetime(2025, 1, 1),
            modified_at=datetime(2025, 1, 1),
            message_count=10,
            human_message_count=5,
            assistant_message_count=5,
            total_input_tokens=1000,
            total_output_tokens=500,
            tools_used=[],
            first_message_preview="Hello!",
            file_hash="abc123",
        )

        # Add summary
        await test_db.update_summary(conv_id, "Test summary")

        # Upsert with same hash
        await test_db.upsert_conversation(
            project_id=project_id,
            file_path="/path/to/conv.jsonl",
            file_name="conv.jsonl",
            created_at=datetime(2025, 1, 1),
            modified_at=datetime(2025, 1, 1),
            message_count=10,
            human_message_count=5,
            assistant_message_count=5,
            total_input_tokens=1000,
            total_output_tokens=500,
            tools_used=[],
            first_message_preview="Hello!",
            file_hash="abc123",  # Same hash
        )

        conv = await test_db.get_conversation(conv_id)
        assert conv["summary"] == "Test summary"

    @pytest.mark.asyncio
    async def test_get_conversations_with_filters(self, test_db: Database):
        project_id = await test_db.upsert_project("-Users-test-myapp", "myapp")

        # Create conversations
        await test_db.upsert_conversation(
            project_id=project_id,
            file_path="/path/to/conv1.jsonl",
            file_name="conv1.jsonl",
            created_at=datetime(2025, 1, 1),
            modified_at=datetime(2025, 1, 1),
            message_count=10,
            human_message_count=5,
            assistant_message_count=5,
            total_input_tokens=1000,
            total_output_tokens=500,
            tools_used=[],
            first_message_preview="Build a website",
            file_hash="hash1",
        )

        await test_db.upsert_conversation(
            project_id=project_id,
            file_path="/path/to/conv2.jsonl",
            file_name="conv2.jsonl",
            created_at=datetime(2025, 1, 2),
            modified_at=datetime(2025, 1, 2),
            message_count=5,
            human_message_count=2,
            assistant_message_count=3,
            total_input_tokens=500,
            total_output_tokens=250,
            tools_used=[],
            first_message_preview="Write a script",
            file_hash="hash2",
        )

        # Get all
        conversations, total = await test_db.get_conversations()
        assert total == 2

        # Filter by project
        conversations, total = await test_db.get_conversations(project_id=project_id)
        assert total == 2

        # Search
        conversations, total = await test_db.get_conversations(search="website")
        assert total == 1
        assert conversations[0]["first_message_preview"] == "Build a website"

    @pytest.mark.asyncio
    async def test_update_summary(self, test_db: Database):
        project_id = await test_db.upsert_project("-Users-test-myapp", "myapp")

        conv_id = await test_db.upsert_conversation(
            project_id=project_id,
            file_path="/path/to/conv.jsonl",
            file_name="conv.jsonl",
            created_at=datetime(2025, 1, 1),
            modified_at=datetime(2025, 1, 1),
            message_count=10,
            human_message_count=5,
            assistant_message_count=5,
            total_input_tokens=1000,
            total_output_tokens=500,
            tools_used=[],
            first_message_preview="Hello!",
            file_hash="abc123",
        )

        await test_db.update_summary(conv_id, "This is a test summary")

        conv = await test_db.get_conversation(conv_id)
        assert conv["summary"] == "This is a test summary"
        assert conv["summary_generated_at"] is not None

    @pytest.mark.asyncio
    async def test_delete_stale_conversations(self, test_db: Database):
        project_id = await test_db.upsert_project("-Users-test-myapp", "myapp")

        # Create conversations
        await test_db.upsert_conversation(
            project_id=project_id,
            file_path="/path/to/keep.jsonl",
            file_name="keep.jsonl",
            created_at=datetime(2025, 1, 1),
            modified_at=datetime(2025, 1, 1),
            message_count=10,
            human_message_count=5,
            assistant_message_count=5,
            total_input_tokens=1000,
            total_output_tokens=500,
            tools_used=[],
            first_message_preview="Keep me",
            file_hash="hash1",
        )

        await test_db.upsert_conversation(
            project_id=project_id,
            file_path="/path/to/delete.jsonl",
            file_name="delete.jsonl",
            created_at=datetime(2025, 1, 1),
            modified_at=datetime(2025, 1, 1),
            message_count=5,
            human_message_count=2,
            assistant_message_count=3,
            total_input_tokens=500,
            total_output_tokens=250,
            tools_used=[],
            first_message_preview="Delete me",
            file_hash="hash2",
        )

        # Delete stale (only /path/to/keep.jsonl exists)
        deleted = await test_db.delete_stale_conversations({"/path/to/keep.jsonl"})

        assert deleted == 1

        conversations, total = await test_db.get_conversations()
        assert total == 1
        assert conversations[0]["file_path"] == "/path/to/keep.jsonl"

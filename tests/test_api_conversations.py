"""Tests for conversation API endpoints."""

from datetime import datetime

import pytest
from httpx import AsyncClient

from cc_convo.database import Database


class TestConversationsAPI:
    """Tests for conversation endpoints."""

    @pytest.mark.asyncio
    async def test_list_conversations_empty(self, client: AsyncClient):
        response = await client.get("/api/conversations")

        assert response.status_code == 200
        data = response.json()
        assert data["conversations"] == []
        assert data["total"] == 0

    @pytest.mark.asyncio
    async def test_list_conversations_with_data(self, client: AsyncClient, test_db: Database):
        project_id = await test_db.upsert_project("-Users-test-myapp", "myapp")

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
            tools_used=["Read", "Write"],
            first_message_preview="Hello!",
            file_hash="abc123",
        )

        response = await client.get("/api/conversations")

        assert response.status_code == 200
        data = response.json()
        assert len(data["conversations"]) == 1
        assert data["total"] == 1

        conv = data["conversations"][0]
        assert conv["message_count"] == 10
        assert conv["tools_used"] == ["Read", "Write"]

    @pytest.mark.asyncio
    async def test_list_conversations_filter_by_project(
        self, client: AsyncClient, test_db: Database
    ):
        project1_id = await test_db.upsert_project("-Users-test-project1", "project1")
        project2_id = await test_db.upsert_project("-Users-test-project2", "project2")

        await test_db.upsert_conversation(
            project_id=project1_id,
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
            first_message_preview="Project 1 conv",
            file_hash="hash1",
        )

        await test_db.upsert_conversation(
            project_id=project2_id,
            file_path="/path/to/conv2.jsonl",
            file_name="conv2.jsonl",
            created_at=datetime(2025, 1, 1),
            modified_at=datetime(2025, 1, 1),
            message_count=5,
            human_message_count=2,
            assistant_message_count=3,
            total_input_tokens=500,
            total_output_tokens=250,
            tools_used=[],
            first_message_preview="Project 2 conv",
            file_hash="hash2",
        )

        response = await client.get(f"/api/conversations?project_id={project1_id}")

        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 1
        assert data["conversations"][0]["first_message_preview"] == "Project 1 conv"

    @pytest.mark.asyncio
    async def test_list_conversations_search(self, client: AsyncClient, test_db: Database):
        project_id = await test_db.upsert_project("-Users-test-myapp", "myapp")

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
            created_at=datetime(2025, 1, 1),
            modified_at=datetime(2025, 1, 1),
            message_count=5,
            human_message_count=2,
            assistant_message_count=3,
            total_input_tokens=500,
            total_output_tokens=250,
            tools_used=[],
            first_message_preview="Write a script",
            file_hash="hash2",
        )

        response = await client.get("/api/conversations?search=website")

        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 1
        assert "website" in data["conversations"][0]["first_message_preview"].lower()

    @pytest.mark.asyncio
    async def test_get_conversation(self, client: AsyncClient, test_db: Database):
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
            tools_used=["Read"],
            first_message_preview="Hello!",
            file_hash="abc123",
        )

        response = await client.get(f"/api/conversation/{conv_id}")

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == conv_id
        assert data["file_name"] == "conv.jsonl"
        assert data["message_count"] == 10

    @pytest.mark.asyncio
    async def test_get_conversation_not_found(self, client: AsyncClient):
        response = await client.get("/api/conversation/99999")

        assert response.status_code == 404

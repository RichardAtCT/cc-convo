"""Tests for project API endpoints."""

import pytest
from httpx import AsyncClient

from cc_convo.database import Database


class TestProjectsAPI:
    """Tests for /api/projects endpoint."""

    @pytest.mark.asyncio
    async def test_list_projects_empty(self, client: AsyncClient):
        response = await client.get("/api/projects")

        assert response.status_code == 200
        data = response.json()
        assert data["projects"] == []

    @pytest.mark.asyncio
    async def test_list_projects_with_data(self, client: AsyncClient, test_db: Database):
        # Create test projects
        await test_db.upsert_project("-Users-test-project1", "project1")
        await test_db.upsert_project("-Users-test-project2", "project2")

        response = await client.get("/api/projects")

        assert response.status_code == 200
        data = response.json()
        assert len(data["projects"]) == 2

        # Check project structure
        project = data["projects"][0]
        assert "id" in project
        assert "directory_name" in project
        assert "display_name" in project
        assert "conversation_count" in project

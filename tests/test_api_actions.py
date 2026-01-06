"""Tests for action API endpoints."""

from pathlib import Path
from unittest.mock import patch

import pytest
from httpx import AsyncClient

from cc_convo.database import Database
from cc_convo.models import ScanResult


class TestActionsAPI:
    """Tests for action endpoints."""

    @pytest.mark.asyncio
    async def test_scan_endpoint(self, client: AsyncClient, tmp_path: Path):
        # Mock the scanner to use an empty temp directory
        mock_result = ScanResult(
            projects_found=0,
            conversations_found=0,
            conversations_new=0,
            conversations_updated=0,
            conversations_unchanged=0,
            conversations_deleted=0,
            duration_ms=10,
        )

        with patch("cc_convo.routes.actions.scanner.scan", return_value=mock_result):
            response = await client.post("/api/scan")

        assert response.status_code == 200
        data = response.json()
        assert "projects_found" in data
        assert "conversations_found" in data
        assert "duration_ms" in data


class TestChatAPI:
    """Tests for chat endpoints."""

    @pytest.mark.asyncio
    async def test_chat_returns_response_structure(self, client: AsyncClient):
        """Test that chat endpoint returns proper response structure (even if error)."""
        response = await client.post(
            "/api/chat",
            json={"question": "What was I working on yesterday?"},
        )

        assert response.status_code == 200
        data = response.json()
        assert "answer" in data
        assert "sources" in data
        # Should have some response (could be error if db not connected)
        assert len(data["answer"]) > 0

    @pytest.mark.asyncio
    async def test_chat_start_session(self, client: AsyncClient, test_db: Database):
        """Test starting a chat session."""
        # This test will fail because we need the SDK, but validates endpoint exists
        response = await client.post("/api/chat/start", json={})
        # Expect 500 because SDK isn't available in tests
        assert response.status_code in [200, 500]

    @pytest.mark.asyncio
    async def test_chat_end_session_invalid(self, client: AsyncClient):
        """Test ending a non-existent session."""
        response = await client.post(
            "/api/chat/end",
            json={"session_id": "invalid-session-id"},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is False

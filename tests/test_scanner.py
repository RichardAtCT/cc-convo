"""Tests for the scanner service."""

from pathlib import Path

import pytest

from cc_convo.services.scanner import ScannerService


class TestDirectoryNameParsing:
    """Tests for parse_directory_name."""

    def test_parse_simple_project(self):
        scanner = ScannerService()
        result = scanner.parse_directory_name("-Users-richard-projects-wine-app")
        assert result == "wine-app"

    def test_parse_nested_project(self):
        scanner = ScannerService()
        result = scanner.parse_directory_name("-Users-richard-projects-my-cool-app")
        assert result == "my-cool-app"

    def test_parse_no_projects_folder(self):
        scanner = ScannerService()
        result = scanner.parse_directory_name("-Users-richard-documents")
        assert result == "documents"

    def test_parse_with_leading_dash(self):
        scanner = ScannerService()
        result = scanner.parse_directory_name("-Users-test")
        assert result == "test"


class TestFileHash:
    """Tests for compute_file_hash."""

    def test_compute_hash_returns_string(self, tmp_path: Path):
        scanner = ScannerService()
        test_file = tmp_path / "test.txt"
        test_file.write_text("Hello, World!")

        result = scanner.compute_file_hash(test_file)
        assert isinstance(result, str)
        assert len(result) == 32  # MD5 hash length

    def test_same_content_same_hash(self, tmp_path: Path):
        scanner = ScannerService()
        file1 = tmp_path / "file1.txt"
        file2 = tmp_path / "file2.txt"
        file1.write_text("Same content")
        file2.write_text("Same content")

        assert scanner.compute_file_hash(file1) == scanner.compute_file_hash(file2)

    def test_different_content_different_hash(self, tmp_path: Path):
        scanner = ScannerService()
        file1 = tmp_path / "file1.txt"
        file2 = tmp_path / "file2.txt"
        file1.write_text("Content A")
        file2.write_text("Content B")

        assert scanner.compute_file_hash(file1) != scanner.compute_file_hash(file2)

    def test_nonexistent_file_returns_empty(self, tmp_path: Path):
        scanner = ScannerService()
        result = scanner.compute_file_hash(tmp_path / "nonexistent.txt")
        assert result == ""


class TestJsonlParsing:
    """Tests for parse_jsonl_file."""

    def test_parse_valid_file(self, sample_project_dir: Path):
        scanner = ScannerService()
        conv_file = sample_project_dir / "-Users-test-projects-myapp" / "test-conversation.jsonl"

        result = scanner.parse_jsonl_file(conv_file)

        assert result is not None
        assert result.message_count == 6  # Excludes summary and file-history-snapshot
        assert result.human_message_count == 3  # Includes tool_result as user message
        assert result.assistant_message_count == 3
        assert result.total_input_tokens == 450  # 100 + 150 + 200
        assert result.total_output_tokens == 180  # 50 + 100 + 30
        assert "Write" in result.tools_used
        assert result.first_message_preview == "Hello, can you help me write a Python script?"

    def test_parse_empty_file(self, sample_project_dir: Path):
        scanner = ScannerService()
        empty_file = sample_project_dir / "-Users-test-projects-myapp" / "empty-conversation.jsonl"

        result = scanner.parse_jsonl_file(empty_file)
        assert result is None

    def test_parse_nonexistent_file(self, tmp_path: Path):
        scanner = ScannerService()
        result = scanner.parse_jsonl_file(tmp_path / "nonexistent.jsonl")
        assert result is None

    def test_skips_summary_records(self, sample_project_dir: Path):
        scanner = ScannerService()
        conv_file = sample_project_dir / "-Users-test-projects-myapp" / "test-conversation.jsonl"

        result = scanner.parse_jsonl_file(conv_file)

        # Should not count the summary or file-history-snapshot records
        assert result is not None
        assert result.message_count == 6  # 6 messages, excludes summary/snapshot records


class TestProjectDiscovery:
    """Tests for discover_projects."""

    def test_discovers_projects(self, sample_project_dir: Path):
        scanner = ScannerService(projects_path=sample_project_dir)
        projects = scanner.discover_projects()

        assert len(projects) == 1
        name, path = projects[0]
        assert name == "-Users-test-projects-myapp"
        assert path.is_dir()

    def test_empty_directory(self, tmp_path: Path):
        scanner = ScannerService(projects_path=tmp_path)
        projects = scanner.discover_projects()
        assert projects == []

    def test_nonexistent_directory(self, tmp_path: Path):
        scanner = ScannerService(projects_path=tmp_path / "nonexistent")
        projects = scanner.discover_projects()
        assert projects == []


class TestConversationDiscovery:
    """Tests for discover_conversations."""

    def test_discovers_jsonl_files(self, sample_project_dir: Path):
        scanner = ScannerService()
        project_path = sample_project_dir / "-Users-test-projects-myapp"

        conversations = scanner.discover_conversations(project_path)

        assert len(conversations) == 2
        assert all(f.suffix == ".jsonl" for f in conversations)


class TestLoadMessages:
    """Tests for load_conversation_messages."""

    def test_loads_messages(self, sample_project_dir: Path):
        scanner = ScannerService()
        conv_file = sample_project_dir / "-Users-test-projects-myapp" / "test-conversation.jsonl"

        messages = scanner.load_conversation_messages(str(conv_file))

        assert len(messages) == 6  # Includes tool_result as user message
        assert messages[0]["role"] == "user"
        assert messages[1]["role"] == "assistant"

    def test_extracts_tools(self, sample_project_dir: Path):
        scanner = ScannerService()
        conv_file = sample_project_dir / "-Users-test-projects-myapp" / "test-conversation.jsonl"

        messages = scanner.load_conversation_messages(str(conv_file))

        # Find the message with tool use
        tool_message = next((m for m in messages if m.get("tools")), None)
        assert tool_message is not None
        assert "Write" in tool_message["tools"]

    def test_nonexistent_file_returns_empty(self, tmp_path: Path):
        scanner = ScannerService()
        messages = scanner.load_conversation_messages(str(tmp_path / "nonexistent.jsonl"))
        assert messages == []


class TestScanExclusion:
    """Tests for project exclusion during scan."""

    @pytest.mark.asyncio
    async def test_excludes_cc_convo_project(self, tmp_path: Path, sample_jsonl_content: str, test_db):
        """Verify that cc-convo projects are excluded from scan results."""
        from cc_convo import database
        from cc_convo.services import scanner as scanner_module

        # Patch the global db in both locations
        original_db = database.db
        original_scanner_db = scanner_module.db
        database.db = test_db
        scanner_module.db = test_db

        try:
            # Create a regular project
            regular_project = tmp_path / "-Users-test-projects-myapp"
            regular_project.mkdir()
            (regular_project / "conversation.jsonl").write_text(sample_jsonl_content)

            # Create cc-convo project (should be excluded)
            cc_convo_project = tmp_path / "-Users-test-projects-cc-convo"
            cc_convo_project.mkdir()
            (cc_convo_project / "conversation.jsonl").write_text(sample_jsonl_content)

            # Run scan
            scanner = ScannerService(projects_path=tmp_path)
            result = await scanner.scan()

            # Should only find the regular project, not cc-convo
            assert result.projects_found == 1

            # Verify database only has the regular project
            projects = await test_db.get_all_projects()
            assert len(projects) == 1
            assert projects[0]["display_name"] == "myapp"
        finally:
            database.db = original_db
            scanner_module.db = original_scanner_db

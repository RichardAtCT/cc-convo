# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

cc-convo is a web application for viewing, searching, and summarizing Claude Code conversations stored locally. It provides a single interface to browse conversation history across all projects, with AI-generated summaries using the Claude Agent SDK.

## Development Commands

```bash
# Install dependencies
poetry install

# Run the development server (with hot reload)
poetry run uvicorn cc_convo.main:app --reload --port 8765

# Run all tests
poetry run pytest

# Run a single test file
poetry run pytest tests/test_scanner.py -v

# Run a specific test
poetry run pytest tests/test_scanner.py::test_parse_directory_name -v

# Run tests with coverage
poetry run pytest --cov=src/cc_convo --cov-report=html

# Lint code
poetry run ruff check src/

# Fix linting issues automatically
poetry run ruff check src/ --fix
```

## Architecture

**Three-layer async architecture:**

1. **Services** (`src/cc_convo/services/`):
   - `scanner.py`: Discovers and parses Claude Code JSONL files from `~/.claude/projects/`
   - `agent.py`: Claude Agent SDK wrapper for generating conversation summaries

2. **Data Layer** (`src/cc_convo/database.py`):
   - Async SQLite with aiosqlite
   - Tables: `projects`, `conversations`, `ignored_paths`
   - Uses file hash tracking for efficient summary caching

3. **API Layer** (`src/cc_convo/routes/`):
   - FastAPI routes for projects, conversations, actions (scan/summarize), chat (Phase 2 stub)

4. **Frontend** (`static/`, `templates/`):
   - Vanilla JavaScript SPA with client-side routing
   - No framework dependencies

## Key Configuration

Environment variables (see `.env.example`):
- `ANTHROPIC_API_KEY` - Required for AI summaries
- `CLAUDE_PROJECTS_PATH` - Default: `~/.claude/projects`
- `DATABASE_DIR` - Default: `~/.claude-conversation-manager`
- `SUMMARY_MAX_MESSAGES` - Default: 50 (triggers truncation)

## JSONL Message Format

Claude Code conversations are stored as newline-delimited JSON with records containing:
- `type`: "message", "summary", or "file-history-snapshot"
- `message.role`: "user" or "assistant"
- `message.content`: Array of blocks (text, tool_use, tool_result, thinking)
- `message.usage`: Token counts

The scanner filters out meta messages (`isMeta: true`), sidechain messages, and non-message record types.

## Testing

Tests use pytest-asyncio with fixtures in `tests/conftest.py`:
- `test_db`: In-memory SQLite database
- `client`: FastAPI TestClient with mocked database
- `sample_project_dir`: Temporary directory with fixture JSONL files

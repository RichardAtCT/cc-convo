# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2025-01-06

### Added

- Conversation scanner that discovers and parses Claude Code JSONL files from `~/.claude/projects/`
- AI-powered conversation summaries using Claude Agent SDK
- Project summaries generated from README files
- Full-text search across conversations
- Async SQLite database with file hash tracking for efficient caching
- REST API with FastAPI:
  - `GET /api/projects` - List all projects
  - `GET /api/conversations` - List conversations with filtering and search
  - `GET /api/conversations/{id}` - Get conversation details with messages
  - `POST /api/scan` - Trigger conversation scan
  - `POST /api/conversation/{id}/summarise` - Generate conversation summary
  - `DELETE /api/conversation/{id}` - Delete and ignore a conversation
- Vanilla JavaScript single-page application frontend
- Health check endpoint at `/health`
- CLI entry point via `cc-convo` command

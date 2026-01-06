# Claude Code Conversation Manager

A web application for viewing and summarising Claude Code conversations stored locally.

## Features

- **Scan & Parse**: Automatically discovers conversations in `~/.claude/projects/`
- **Web UI**: Clean interface for browsing projects and conversations
- **AI Summaries**: Generate concise summaries using Claude Agent SDK
- **Search**: Find conversations across all projects
- **Dark/Light Mode**: Follows system preference

## Installation

```bash
# Install dependencies
poetry install

# Set your API key
export ANTHROPIC_API_KEY=your_api_key_here

# Run the server
poetry run cc-convo
```

Then open http://localhost:8765 in your browser.

## Development

```bash
# Run tests
poetry run pytest tests/ -v

# Run with coverage
poetry run pytest tests/ --cov=src/cc_convo --cov-report=html

# Run linter
poetry run ruff check src/

# Run server in development mode
poetry run uvicorn cc_convo.main:app --reload --port 8765
```

## Configuration

Environment variables:

- `ANTHROPIC_API_KEY` - Required for generating summaries
- `CLAUDE_PROJECTS_PATH` - Override default projects path (default: `~/.claude/projects`)
- `DATABASE_PATH` - Override database location (default: `~/.claude-conversation-manager/conversations.db`)
- `SERVER_HOST` - Server host (default: `127.0.0.1`)
- `SERVER_PORT` - Server port (default: `8765`)

## API Endpoints

- `GET /api/projects` - List all projects
- `GET /api/conversations` - List conversations (supports `project_id`, `search`, pagination)
- `GET /api/conversation/{id}` - Get conversation metadata
- `GET /api/conversation/{id}/content` - Get full conversation messages
- `POST /api/conversation/{id}/summarise` - Generate/regenerate summary
- `POST /api/scan` - Trigger rescan of conversations directory

## Project Structure

```
cc-convo/
├── src/cc_convo/
│   ├── main.py           # FastAPI application
│   ├── config.py         # Configuration
│   ├── database.py       # SQLite layer
│   ├── models.py         # Pydantic models
│   ├── services/
│   │   ├── scanner.py    # JSONL parsing
│   │   └── agent.py      # Claude Agent SDK wrapper
│   └── routes/
│       ├── projects.py
│       ├── conversations.py
│       ├── actions.py
│       └── chat.py
├── static/               # Frontend assets
├── templates/            # HTML templates
└── tests/                # Test suite
```

## Phase 2 (Planned)

Natural language queries about conversation history:
- "What was I working on yesterday?"
- "Which project used the most tokens?"

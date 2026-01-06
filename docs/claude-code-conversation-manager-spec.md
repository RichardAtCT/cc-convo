# Claude Code Conversation Manager - Technical Specification

## Overview

A lightweight web application for viewing, searching, and summarising Claude Code conversations stored locally. The tool scans the central `.claude/projects/` directory, parses conversation files, generates AI-powered summaries using the Claude Agent SDK, and presents them through a simple web interface.

## Phased Approach

**Phase 1: Core Viewer + Summaries**
- Scan and parse conversation files
- Web UI for browsing projects and conversations
- AI-generated summaries via Agent SDK
- SQLite caching for metadata and summaries

**Phase 2: Conversational Interface**
- Natural language queries about conversation history
- "What was I working on last Tuesday?"
- Builds on Phase 1 Agent SDK infrastructure

## Goals

- Provide a single view of all Claude Code conversations across projects
- Generate concise AI summaries of each conversation
- Enable quick navigation and search
- Minimise API usage through intelligent caching
- Keep the implementation simple and maintainable

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                         Web Browser                              │
│                    (HTML/CSS/JavaScript)                         │
└─────────────────────────────────────────────────────────────────┘
                                │
                                ▼
┌─────────────────────────────────────────────────────────────────┐
│                      FastAPI Backend                             │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────────────────┐  │
│  │   Scanner   │  │  Summariser │  │      API Routes         │  │
│  │   Service   │  │   Service   │  │  /api/projects          │  │
│  │             │  │ (Agent SDK) │  │  /api/conversations     │  │
│  └─────────────┘  └─────────────┘  │  /api/conversation/{id} │  │
│         │                │         └─────────────────────────┘  │
│         ▼                ▼                                       │
│  ┌─────────────────────────────────────────────────────────────┐│
│  │                    SQLite Database                          ││
│  │  - conversations (metadata, summaries, cache timestamps)    ││
│  │  - projects (derived from directory structure)              ││
│  └─────────────────────────────────────────────────────────────┘│
└─────────────────────────────────────────────────────────────────┘
                                │
                                ▼
┌─────────────────────────────────────────────────────────────────┐
│                 ~/.claude/projects/                              │
│  ┌─────────────────────┐  ┌─────────────────────┐               │
│  │ -Users-richard-...  │  │ -Users-richard-...  │  ...          │
│  │   ├── abc123.jsonl  │  │   ├── xyz789.jsonl  │               │
│  │   └── def456.jsonl  │  │   └── ...           │               │
│  └─────────────────────┘  └─────────────────────┘               │
└─────────────────────────────────────────────────────────────────┘
```

## JSONL Message Schema

Claude Code stores each message as a JSON object on a single line. The confirmed schema is:

```json
{
  "parentUuid": "string",
  "sessionId": "string", 
  "version": "string",
  "gitBranch": "string",
  "cwd": "string",
  "message": {
    "role": "user|assistant",
    "content": [
      {
        "type": "text|tool_use|tool_result",
        "text": "string",
        "name": "string",
        "input": {},
        "tool_use_id": "string"
      }
    ],
    "usage": {
      "input_tokens": 0,
      "output_tokens": 0,
      "cache_creation_input_tokens": 0,
      "cache_read_input_tokens": 0
    }
  },
  "uuid": "string",
  "timestamp": "ISO-8601",
  "toolUseResult": {}
}
```

**Key fields:**
- `message.role` - Either "user" or "assistant"
- `message.content` - Array of content blocks (text, tool_use, tool_result)
- `message.content[].type` - Content type: "text" for messages, "tool_use" for tool invocations, "tool_result" for outputs
- `message.content[].text` - The actual text content (for text blocks)
- `message.content[].name` - Tool name (for tool_use blocks)
- `message.content[].input` - Tool input parameters (for tool_use blocks)
- `message.usage` - Token usage statistics
- `timestamp` - ISO-8601 formatted timestamp
- `uuid` / `parentUuid` - For conversation threading/branching
- `sessionId` - Groups messages within a session
- `cwd` - Working directory context
- `gitBranch` - Git branch context

## Components

### 1. Scanner Service

**Responsibility:** Discover and parse Claude Code conversation files.

**Functionality:**
- Recursively scan `~/.claude/projects/` directory
- Parse subdirectory names back to readable project paths (replace leading dash and convert internal dashes back to slashes where appropriate)
- Read JSONL files and extract conversation metadata using the schema above
- Detect changes by comparing file modification timestamps

**Data extracted per conversation:**
- File path (used as unique identifier)
- Project name/path
- Created timestamp (from first message's `timestamp` field)
- Last modified timestamp (from file system)
- Message count
- Participant breakdown (count of `message.role` = "user" vs "assistant")
- Tools used (extracted from `message.content[].name` where `type` = "tool_use")
- Token usage (sum of `message.usage` fields)
- First human message (first `message.content[].text` where `role` = "user")

### 2. Summariser Service (Agent SDK Wrapper)

**Responsibility:** Interface with Claude Agent SDK for AI-powered features.

**Design:** Build as a reusable service class that can be extended for Phase 2 chat functionality.

```python
class AgentService:
    """Wrapper for Claude Agent SDK - used for summaries (Phase 1) and chat (Phase 2)"""
    
    async def generate_summary(self, conversation_content: str) -> str:
        """Generate a 1-2 sentence summary of a conversation"""
        pass
    
    async def chat_query(self, question: str, context: dict) -> dict:
        """Phase 2: Answer natural language questions about conversation history"""
        pass
```

**Phase 1 Functionality (Summaries):**
- Accept conversation content (full or truncated)
- Call Claude Agent SDK with summarisation prompt
- Return 1-2 sentence summary
- Handle rate limiting gracefully

**Summarisation prompt:**
```
Summarise this Claude Code conversation in 1-2 sentences. Focus on:
- What was the user trying to build or solve
- Key outcomes or current state
Be concise and specific. Do not include preamble.
```

**Truncation strategy:**
- If conversation exceeds 50 messages, include first 10 and last 20 messages
- Always include all human messages if possible
- Include a note in context that conversation has been truncated

### 3. SQLite Database

**Tables:**

```sql
CREATE TABLE projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    directory_name TEXT UNIQUE NOT NULL,
    display_name TEXT NOT NULL,
    first_seen_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE conversations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    file_path TEXT UNIQUE NOT NULL,
    file_name TEXT NOT NULL,
    created_at TIMESTAMP,
    modified_at TIMESTAMP,
    message_count INTEGER,
    human_message_count INTEGER,
    assistant_message_count INTEGER,
    total_input_tokens INTEGER,
    total_output_tokens INTEGER,
    tools_used TEXT,  -- JSON array
    first_message_preview TEXT,
    summary TEXT,
    summary_generated_at TIMESTAMP,
    file_hash TEXT,  -- For change detection
    last_scanned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (project_id) REFERENCES projects(id)
);

CREATE INDEX idx_conversations_project ON conversations(project_id);
CREATE INDEX idx_conversations_modified ON conversations(modified_at DESC);
```

**Caching logic:**
- Summary is valid if `file_hash` matches current file hash
- On scan, update metadata but preserve valid summaries
- Summaries generated on-demand (user clicks "Generate Summary" or views conversation)

### 4. API Routes

#### Phase 1 Endpoints

**GET /api/projects**
```json
{
  "projects": [
    {
      "id": 1,
      "directory_name": "-Users-richard-projects-wine-app",
      "display_name": "wine-app",
      "conversation_count": 5,
      "last_activity": "2025-01-03T14:30:00Z"
    }
  ]
}
```

**GET /api/conversations?project_id={id}&search={term}&limit={n}&offset={n}**
```json
{
  "conversations": [
    {
      "id": 1,
      "project": "wine-app",
      "file_name": "abc123.jsonl",
      "created_at": "2025-01-02T10:00:00Z",
      "modified_at": "2025-01-03T14:30:00Z",
      "message_count": 42,
      "total_input_tokens": 15000,
      "total_output_tokens": 8000,
      "first_message_preview": "I need to build a wine cellar...",
      "summary": "Built wine inventory CRUD with SQLite backend and React frontend.",
      "has_summary": true
    }
  ],
  "total": 15,
  "limit": 20,
  "offset": 0
}
```

**GET /api/conversation/{id}**
```json
{
  "id": 1,
  "metadata": { ... }
}
```

**GET /api/conversation/{id}/content**

Returns full conversation messages for display and Phase 2 chat queries:
```json
{
  "id": 1,
  "messages": [
    {
      "uuid": "abc123",
      "role": "user",
      "content": "...",
      "timestamp": "2025-01-02T10:00:00Z",
      "tools": []
    },
    {
      "uuid": "def456",
      "role": "assistant", 
      "content": "...",
      "timestamp": "2025-01-02T10:00:15Z",
      "tools": ["Read", "Write"],
      "usage": {"input_tokens": 500, "output_tokens": 200}
    }
  ]
}
```

**POST /api/conversation/{id}/summarise**
- Triggers summary generation for a specific conversation
- Returns the generated summary

**POST /api/scan**
- Triggers a full rescan of the conversations directory
- Returns scan statistics (new, updated, unchanged counts)

#### Phase 2 Endpoints

**POST /api/chat**

Natural language queries about conversation history:
```json
// Request
{
  "question": "What was I working on yesterday?"
}

// Response
{
  "answer": "Yesterday you had 3 conversations across 2 projects. In wine-app, you worked on inventory filtering. In wordpress-tool, you debugged the migration script.",
  "sources": [
    {"conversation_id": 1, "relevance": "high"},
    {"conversation_id": 3, "relevance": "medium"}
  ]
}
```

### 5. Web Frontend

**Technology:** Plain HTML, CSS, and vanilla JavaScript (no framework).

**Pages/Views:**

1. **Dashboard (home)**
   - Project list with conversation counts
   - Recent conversations across all projects
   - Search bar (searches across all conversations)
   - "Rescan" button
   - Phase 2: Chat input at bottom for natural language queries

2. **Project View**
   - List of conversations for selected project
   - Sort by date (default: most recent first)
   - Bulk "Generate Summaries" button

3. **Conversation View**
   - Full conversation display with syntax highlighting for code blocks
   - Collapsible tool use blocks
   - Summary displayed at top (with "Regenerate" option)
   - Metadata sidebar (message count, duration, tools used, token usage)

4. **Phase 2: Chat Panel**
   - Text input with send button
   - Response area with markdown rendering
   - Clickable links to referenced conversations
   - Can be integrated into dashboard or as slide-out panel

**Styling:**
- Clean, minimal design
- Light/dark mode support (follows system preference)
- Responsive (works on mobile for quick checks)

## File Structure

```
claude-code-conversation-manager/
├── main.py                 # FastAPI app entry point
├── config.py               # Configuration (paths, defaults)
├── database.py             # SQLite setup and queries
├── services/
│   ├── scanner.py          # Directory scanning and JSONL parsing
│   └── agent.py            # Agent SDK wrapper (summaries + Phase 2 chat)
├── routes/
│   ├── projects.py         # Project endpoints
│   ├── conversations.py    # Conversation endpoints
│   ├── actions.py          # Scan/summarise actions
│   └── chat.py             # Phase 2: Natural language queries
├── static/
│   ├── style.css
│   └── app.js
├── templates/
│   └── index.html          # Single page app shell
├── requirements.txt
└── README.md
```

## Dependencies

```
fastapi>=0.104.0
uvicorn>=0.24.0
aiosqlite>=0.19.0
python-dateutil>=2.8.0
claude-agent-sdk>=0.1.0  # Or current package name
jinja2>=3.1.0
```

## Configuration

Environment variables or config file:

```python
CLAUDE_PROJECTS_PATH = "~/.claude/projects"
DATABASE_PATH = "~/.claude-conversation-manager/conversations.db"
SUMMARY_MAX_MESSAGES = 50
SUMMARY_TRUNCATE_KEEP_FIRST = 10
SUMMARY_TRUNCATE_KEEP_LAST = 20
SERVER_PORT = 8765
```

## Phase 2: Conversational Interface

A natural language interface for querying your conversation history. Builds on the Phase 1 infrastructure.

### User Experience

Users can ask questions like:
- "What was I working on last Tuesday?"
- "When did I last touch the wine app?"
- "Which project has used the most tokens this month?"
- "Show me conversations where I was debugging authentication"
- "What tools did I use most often in the WordPress project?"
- "Summarise my activity this week"

### Architecture

```
User question → Agent SDK (interpret) → Query generation → SQLite + JSONL lookup → Agent SDK (respond) → Natural response
```

### New Components

**POST /api/chat**
```json
{
  "question": "What was I working on yesterday?"
}
```
Response:
```json
{
  "answer": "Yesterday you had 3 conversations across 2 projects...",
  "sources": [
    {"conversation_id": 1, "relevance": "high"},
    {"conversation_id": 3, "relevance": "medium"}
  ]
}
```

**Chat UI Component**
- Text input with send button
- Response area with markdown rendering
- Clickable links to referenced conversations
- Loading state while Agent SDK processes

**System Prompt for Agent SDK**
```
You are a helpful assistant with access to the user's Claude Code conversation history.

Available data:
- Projects: id, display_name, conversation_count
- Conversations: project, created_at, modified_at, message_count, human_message_count, assistant_message_count, total_input_tokens, total_output_tokens, tools_used, first_message_preview, summary

You can query this data to answer questions about the user's coding history.
When referencing specific conversations, include their IDs so the UI can link to them.
```

**Query Strategy**
1. Simple metadata queries (dates, counts, projects) → SQLite only
2. Content-based queries ("debugging auth") → Search summaries first, load full JSONL if needed
3. Aggregation queries ("most tokens", "busiest day") → SQLite aggregation

### Phase 1 Infrastructure Requirements

To support Phase 2, Phase 1 must include:

1. **Full conversation content retrieval** - `/api/conversation/{id}/content` endpoint that returns complete message history (not just metadata)

2. **Searchable summaries** - Summaries stored in SQLite with basic text search capability

3. **Token usage tracking** - `total_input_tokens` and `total_output_tokens` in database for usage analytics

4. **Consistent Agent SDK wrapper** - Reusable service class for Agent SDK calls (used for summaries in Phase 1, extended for chat in Phase 2)

5. **Structured tool extraction** - Tools stored as searchable JSON array, not just comma-separated string

## Future Enhancements (Out of Scope for Phase 1 & 2)

- Export conversations to Markdown
- Conversation tagging/categorisation
- Multi-machine sync via cloud storage
- Conversation diff/compare view
- Full-text search within message content (beyond summaries)
- Keyboard navigation shortcuts
- Multi-turn chat memory

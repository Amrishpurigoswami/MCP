# Multi-MCP AI Assistant (v1)

A traditional Model Context Protocol (MCP) AI chatbot powered by **Google Gemini** (`google-genai`), **FastAPI**, and **React + Vite**. A single central Gemini model orchestrates dynamically discovered tools across three independent MCP servers:

1. **GitHub MCP Server** (`github/github-mcp-server`)
2. **Gmail MCP Server** (`@gongrzhe/server-gmail-autoauth-mcp`)
3. **Google Calendar MCP Server** (`@cocal/google-calendar-mcp`)

> **Version 1 Scope**: Implements the standard traditional MCP architecture (direct tool discovery via `tools/list`, Gemini function calling, and routed `tools/call` execution). Code Mode, dynamic code execution, and progressive token optimization are intentionally omitted in v1 and left as clean future extensions.

---

## Architecture

```
USER
  |
  v
REACT CHATBOT (frontend/)
  |  HTTP (/api/chat, /api/health, /api/mcp/status, /api/mcp/tools)
  v
FASTAPI BACKEND - MCP HOST (backend/)
  |
  +--------------------------+
  |                          |
  v                          v
GEMINI CLIENT           MCP CLIENT MANAGER
(Central Reasoning)          |
                 +-----------+-----------+
                 |           |           |
                 v           v           v
            GITHUB MCP   GMAIL MCP   CALENDAR MCP
             SERVER       SERVER       SERVER
                 |           |           |
                 v           v           v
            GITHUB API  GMAIL API  GOOGLE CALENDAR API
```

### MCP Host, Client, and Server Responsibilities

- **MCP Host (`backend/app/main.py`, `agent.py`, `tool_registry.py`)**:
  - Hosts the FastAPI HTTP API, manages conversation state, exposes discovered tools as Gemini `FunctionDeclaration` schemas, enforces read-only and confirmation policies, and coordinates the Gemini tool-calling loop.
- **MCP Client Manager (`backend/app/mcp/client_manager.py`)**:
  - Maintains three independent `mcp.ClientSession` instances over **stdio** or **Streamable HTTP** (`streamable_http_client`).
  - Isolates connection failures so one unavailable server does not prevent the other two from working.
  - Dynamically discovers tools via `session.list_tools()`, routes `session.call_tool()` to the owning server, handles timeouts/reconnections, and shuts down sessions cleanly.
- **MCP Servers**:
  - Independent external processes or HTTP endpoints that wrap GitHub, Gmail, and Google Calendar APIs. They never communicate directly with one another and do not run separate LLMs.

---

## Folder Structure

```
multi-mcp-assistant/
├── backend/
│   ├── app/
│   │   ├── main.py
│   │   ├── api/routes.py
│   │   ├── config/settings.py
│   │   ├── core/
│   │   │   ├── agent.py
│   │   │   ├── gemini_client.py
│   │   │   └── tool_registry.py
│   │   ├── mcp/
│   │   │   ├── client_manager.py
│   │   │   ├── server_config.py
│   │   │   ├── github_client.py
│   │   │   ├── gmail_client.py
│   │   │   └── calendar_client.py
│   │   ├── schemas/
│   │   │   ├── chat.py
│   │   │   └── tools.py
│   │   ├── services/
│   │   │   ├── chat_service.py
│   │   │   └── conversation_service.py
│   │   └── utils/
│   │       ├── error_handler.py
│   │       └── logging.py
│   ├── tests/
│   │   ├── test_chat.py
│   │   ├── test_gemini.py
│   │   ├── test_mcp_manager.py
│   │   └── test_tool_registry.py
│   ├── .env.example
│   ├── requirements.txt
│   └── README.md
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   │   ├── ChatInput.jsx
│   │   │   ├── ChatMessage.jsx
│   │   │   ├── ChatWindow.jsx
│   │   │   ├── ConnectionStatus.jsx
│   │   │   └── ToolActivity.jsx
│   │   ├── services/api.js
│   │   ├── App.jsx
│   │   ├── main.jsx
│   │   └── style.css
│   ├── index.html
│   ├── package.json
│   └── vite.config.js
├── .gitignore
└── README.md
```

---

## Technology Stack

- **Backend**: Python, FastAPI, `google-genai`, official `mcp` Python SDK, AsyncIO, Pydantic (`pydantic-settings`), `python-dotenv`, `httpx`
- **Frontend**: React 19, Vite 6, JavaScript, CSS

---

## Credentials & MCP Server Configuration

Copy `backend/.env.example` to `backend/.env`. **Never commit `backend/.env` or OAuth credential JSON files to version control.**

### 1. Gemini API (`GEMINI_API_KEY`)
1. Generate an API key in Google AI Studio.
2. Set in `backend/.env`:
   ```env
   GEMINI_API_KEY=your_actual_gemini_api_key
   GEMINI_MODEL=gemini-3.5-flash-lite
   ```

### 2. GitHub MCP Server (`github/github-mcp-server`)
- **Recommended (Streamable HTTP, Read-Only)**:
  1. Create a fine-grained GitHub Personal Access Token (PAT) with read-only permissions (e.g., Metadata, Contents read-only, Issues read-only, Pull Requests read-only).
  2. Set in `backend/.env`:
     ```env
     GITHUB_MCP_ENABLED=true
     GITHUB_MCP_TRANSPORT=streamable_http
     GITHUB_MCP_URL=https://api.githubcopilot.com/mcp/readonly
     GITHUB_PERSONAL_ACCESS_TOKEN=your_github_pat
     GITHUB_READ_ONLY=true
     ```
- **Alternative (Local stdio binary or Docker)**:
  Set `GITHUB_MCP_TRANSPORT=stdio`, install the `github-mcp-server` binary (or Docker image `ghcr.io/github/github-mcp-server`), and configure `GITHUB_MCP_COMMAND` and `GITHUB_MCP_ARGS`.

### 3. Gmail MCP Server (`@gongrzhe/server-gmail-autoauth-mcp`)
- Uses **stdio** transport via `npx` and Google Cloud OAuth 2.0 Desktop App credentials.
- Setup steps:
  1. In Google Cloud Console, enable the **Gmail API**.
  2. Create **OAuth 2.0 Client ID** credentials of type **Desktop app** and download the JSON file as `gcp-oauth.keys.json` (store it outside the repo, or in `~/.gmail-mcp/gcp-oauth.keys.json`).
  3. Run the one-time interactive OAuth authorization flow:
     ```bash
     npx @gongrzhe/server-gmail-autoauth-mcp auth
     ```
     (If storing outside `~/.gmail-mcp/`, set `GMAIL_OAUTH_PATH` and `GMAIL_CREDENTIALS_PATH` in `backend/.env`.)
  4. Configure `backend/.env`:
     ```env
     GMAIL_MCP_ENABLED=true
     GMAIL_MCP_TRANSPORT=stdio
     GMAIL_OAUTH_PATH=C:/path/to/gcp-oauth.keys.json
     GMAIL_CREDENTIALS_PATH=C:/path/to/credentials.json
     GMAIL_READ_ONLY=true
     ```

### 4. Google Calendar MCP Server (`@cocal/google-calendar-mcp`)
- Uses **stdio** transport via `npx` and Google Cloud OAuth 2.0 Desktop App credentials.
- Setup steps:
  1. In Google Cloud Console, enable the **Google Calendar API**.
  2. Use your Desktop app OAuth JSON file (`gcp-oauth.keys.json`).
  3. Set in `backend/.env`:
     ```env
     CALENDAR_MCP_ENABLED=true
     CALENDAR_MCP_TRANSPORT=stdio
     GOOGLE_OAUTH_CREDENTIALS=C:/path/to/gcp-oauth.keys.json
     CALENDAR_READ_ONLY=true
     ```
  4. When `CALENDAR_READ_ONLY=true` or `READ_ONLY_MODE=true`, the backend automatically restricts `@cocal/google-calendar-mcp` via `--enable-tools list-calendars,list-events,search-events,get-event,get-freebusy,get-current-time`.

### Security & Write Confirmation Controls
- `READ_ONLY_MODE=true` (default): Filters out write-capable tools before sending declarations to Gemini and blocks write execution at runtime.
- `REQUIRE_WRITE_CONFIRMATION=true` (default): If `READ_ONLY_MODE=false`, any write tool (e.g., sending an email, creating a calendar event, creating a GitHub issue) pauses execution and returns a confirmation prompt to the React UI (`Approve & Execute` / `Cancel`).

---

## Installation & Running

### Backend
```bash
cd multi-mcp-assistant/backend
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
# Edit backend/.env with your GEMINI_API_KEY and MCP server credentials

uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

### Frontend
```bash
cd multi-mcp-assistant/frontend
npm install
npm run dev
```
Open `http://localhost:5173` in your browser. Vite proxies `/api/*` requests to `http://127.0.0.1:8000`.

---

## Testing

Backend tests use `pytest` and `pytest-asyncio` with mocked Gemini responses and mocked MCP sessions so tests run deterministically without live credentials:

```bash
cd multi-mcp-assistant/backend
.\.venv\Scripts\python.exe -m pytest -v tests/
```

---

## Troubleshooting

- **A server shows `Attention Needed` in the sidebar**: Check the error message directly beneath the server card in the UI. Common causes are missing `GITHUB_PERSONAL_ACCESS_TOKEN`, missing `gcp-oauth.keys.json`, or not having run `npx @gongrzhe/server-gmail-autoauth-mcp auth` yet. Other servers remain usable.
- **Gemini returns `GEMINI_API_KEY is not configured`**: Ensure `backend/.env` exists and contains a valid `GEMINI_API_KEY`.
- **`npx` fails on Windows**: Verify Node.js (`node -v` and `npx -v`) is on `PATH`. The backend resolves `npx` to `npx.cmd` automatically via `shutil.which`.
- **Gmail / Calendar OAuth browser flow**: Ensure your Google Cloud OAuth consent screen includes your Google account as a **Test User** if the app is in Testing mode.

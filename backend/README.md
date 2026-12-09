# Multi-MCP AI Assistant — Backend

FastAPI MCP Host integrating `google-genai` and the official `mcp` Python SDK (`stdio` and `streamable_http` transports).

## Quick Start

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
# Fill in GEMINI_API_KEY and MCP credentials in .env
.\.venv\Scripts\uvicorn.exe app.main:app --reload --host 127.0.0.1 --port 8000
```

## API Endpoints

- `GET /api/health` — Backend readiness, Gemini config flag, connected server count, and total discovered tools.
- `GET /api/mcp/status` — Status of `github`, `gmail`, and `calendar` MCP connections.
- `GET /api/mcp/tools` — Dynamically discovered tools grouped by MCP server.
- `POST /api/mcp/reconnect/{server_name}` — Reconnect a specific MCP server (`github`, `gmail`, or `calendar`).
- `POST /api/chat` — Send a user message (or `confirmation_id` + `confirmed` decision) to the Gemini + MCP agent.

## Running Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -v tests/
```

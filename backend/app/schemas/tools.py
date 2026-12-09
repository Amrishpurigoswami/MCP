"""Pydantic schemas for MCP servers, discovered tools, and tool execution activity."""

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class MCPTransportType(str, Enum):
    STDIO = "stdio"
    STREAMABLE_HTTP = "streamable_http"


class ServerStatusEnum(str, Enum):
    CONNECTED = "connected"
    DISCONNECTED = "disconnected"
    ERROR = "error"
    DISABLED = "disabled"
    CONNECTING = "connecting"


class MCPServerStatus(BaseModel):
    """Public connection status for a single MCP server (no secrets exposed)."""

    name: str
    display_name: str
    enabled: bool
    transport: MCPTransportType
    status: ServerStatusEnum
    read_only: bool = True
    tool_count: int = 0
    last_error: str | None = None
    last_connected_at: datetime | None = None


class ToolMetadata(BaseModel):
    """Normalized metadata for a dynamically discovered MCP tool."""

    gemini_name: str
    original_name: str
    server_name: str
    server_display_name: str
    description: str = ""
    input_schema: dict[str, Any] = Field(default_factory=dict)
    is_write_operation: bool = False
    requires_confirmation: bool = False


class ToolActivityItem(BaseModel):
    """Represents one tool execution step returned to the UI."""

    step: int
    server_name: str
    server_display_name: str
    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    status: str = "completed"  # completed | error | blocked | awaiting_confirmation | cancelled
    duration_ms: int | None = None
    summary: str = ""
    error: str | None = None


class PendingConfirmation(BaseModel):
    """Represents a write-capable tool execution waiting for user approval."""

    confirmation_id: str
    server_name: str
    server_display_name: str
    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    reason: str


class MCPStatusResponse(BaseModel):
    """Response payload for GET /api/mcp/status."""

    servers: list[MCPServerStatus]
    connected_count: int
    total_tools: int


class MCPToolsResponse(BaseModel):
    """Response payload for GET /api/mcp/tools."""

    tools_by_server: dict[str, list[ToolMetadata]]
    total_tools: int

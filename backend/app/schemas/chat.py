"""Pydantic schemas for chat requests, responses, and backend health checks."""

from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.tools import PendingConfirmation, ToolActivityItem


class ChatRequest(BaseModel):
    """Request payload for POST /api/chat."""

    message: str = Field(..., min_length=1, max_length=8000)
    conversation_id: str | None = Field(default=None, max_length=128)
    confirmation_id: str | None = Field(default=None, max_length=128)
    confirmed: bool | None = None


class ChatResponse(BaseModel):
    """Response payload for POST /api/chat."""

    conversation_id: str
    response: str
    tool_activities: list[ToolActivityItem] = Field(default_factory=list)
    pending_confirmation: PendingConfirmation | None = None
    status: Literal["completed", "awaiting_confirmation", "error"] = "completed"


class HealthResponse(BaseModel):
    """Response payload for GET /api/health."""

    status: Literal["ok", "degraded"]
    app_name: str
    gemini_configured: bool
    connected_servers: int
    total_servers: int
    total_tools: int

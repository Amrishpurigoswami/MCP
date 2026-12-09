"""Centralized MCP server configuration models and builder."""

from dataclasses import dataclass, field
from typing import Literal

from app.config.settings import Settings


@dataclass(slots=True)
class MCPServerConfig:
    """Runtime configuration for a single MCP server connection."""

    name: str
    display_name: str
    enabled: bool
    transport: Literal["stdio", "streamable_http"]
    read_only: bool = True

    # stdio configuration
    command: str | None = None
    args: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)

    # streamable_http configuration
    url: str | None = None
    headers: dict[str, str] = field(default_factory=dict)

    # Readiness validation result (e.g. missing token or OAuth file)
    configuration_error: str | None = None
    setup_hint: str = ""


def build_server_configs(settings: Settings) -> dict[str, MCPServerConfig]:
    """Build configurations for GitHub, Gmail, and Google Calendar MCP servers."""
    from app.mcp.calendar_client import build_calendar_server_config
    from app.mcp.github_client import build_github_server_config
    from app.mcp.gmail_client import build_gmail_server_config

    return {
        "github": build_github_server_config(settings),
        "gmail": build_gmail_server_config(settings),
        "calendar": build_calendar_server_config(settings),
    }

"""Application settings loaded from environment variables and backend/.env."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
ENV_FILE_PATH = BACKEND_DIR / ".env"

TransportType = Literal["stdio", "streamable_http"]


class Settings(BaseSettings):
    """Centralized configuration for the Multi-MCP AI Assistant backend."""

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE_PATH),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application settings
    app_name: str = "Multi-MCP AI Assistant"
    app_env: str = "development"
    log_level: str = "INFO"
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )

    # Gemini API configuration (never exposed to frontend or logged)
    gemini_api_key: str = Field(default="", repr=False)
    gemini_model: str = "gemini-3.5-flash-lite"

    # Agent & security controls
    agent_max_tool_calls: int = Field(default=8, ge=1, le=25)
    mcp_request_timeout_seconds: float = Field(default=30.0, gt=0)
    mcp_connect_timeout_seconds: float = Field(default=20.0, gt=0)
    require_write_confirmation: bool = True
    read_only_mode: bool = True

    # GitHub MCP Server (github/github-mcp-server)
    github_mcp_enabled: bool = True
    github_mcp_transport: TransportType = "streamable_http"
    github_mcp_url: str = "https://api.githubcopilot.com/mcp/readonly"
    github_mcp_command: str = "github-mcp-server"
    github_mcp_args: list[str] = Field(default_factory=lambda: ["stdio", "--read-only"])
    github_personal_access_token: str = Field(default="", repr=False)
    github_read_only: bool = True

    # Gmail MCP Server (@gongrzhe/server-gmail-autoauth-mcp)
    gmail_mcp_enabled: bool = True
    gmail_mcp_transport: TransportType = "stdio"
    gmail_mcp_command: str = "npx"
    gmail_mcp_args: list[str] = Field(
        default_factory=lambda: ["-y", "@gongrzhe/server-gmail-autoauth-mcp"]
    )
    gmail_mcp_url: str = ""
    gmail_mcp_bearer_token: str = Field(default="", repr=False)
    gmail_oauth_path: str = ""
    gmail_credentials_path: str = ""
    gmail_read_only: bool = True

    # Google Calendar MCP Server (@cocal/google-calendar-mcp)
    calendar_mcp_enabled: bool = True
    calendar_mcp_transport: TransportType = "stdio"
    calendar_mcp_command: str = "npx"
    calendar_mcp_args: list[str] = Field(
        default_factory=lambda: ["-y", "@cocal/google-calendar-mcp"]
    )
    calendar_mcp_url: str = ""
    calendar_mcp_bearer_token: str = Field(default="", repr=False)
    google_oauth_credentials: str = ""
    calendar_read_only: bool = True

    def get_configured_secrets(self) -> list[str]:
        """Return non-empty secret values for log redaction."""
        candidates = [
            self.gemini_api_key,
            self.github_personal_access_token,
            self.gmail_mcp_bearer_token,
            self.calendar_mcp_bearer_token,
        ]
        return [value for value in candidates if value and len(value) >= 6]


@lru_cache
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()

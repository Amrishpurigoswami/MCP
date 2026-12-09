"""Gmail MCP server integration helper (@gongrzhe/server-gmail-autoauth-mcp).

Supports:
- stdio transport via `npx -y @gongrzhe/server-gmail-autoauth-mcp` with Google OAuth credentials
- streamable_http transport if an HTTP Gmail MCP endpoint is configured
"""

from pathlib import Path

from app.config.settings import Settings
from app.mcp.server_config import MCPServerConfig

GMAIL_WRITE_TOOLS = frozenset(
    {
        "send_email",
        "send_message",
        "draft_email",
        "create_draft",
        "delete_email",
        "delete_message",
        "modify_email",
        "batch_modify_emails",
        "batch_delete_emails",
        "create_label",
        "update_label",
        "delete_label",
    }
)


def _default_gmail_oauth_paths() -> tuple[Path, Path]:
    base_dir = Path.home() / ".gmail-mcp"
    return base_dir / "gcp-oauth.keys.json", base_dir / "credentials.json"


def build_gmail_server_config(settings: Settings) -> MCPServerConfig:
    """Construct validated MCPServerConfig for the Gmail MCP server."""
    read_only = settings.read_only_mode or settings.gmail_read_only

    if not settings.gmail_mcp_enabled:
        return MCPServerConfig(
            name="gmail",
            display_name="Gmail MCP",
            enabled=False,
            transport=settings.gmail_mcp_transport,
            read_only=read_only,
        )

    if settings.gmail_mcp_transport == "streamable_http":
        url = settings.gmail_mcp_url.strip()
        if not url:
            return MCPServerConfig(
                name="gmail",
                display_name="Gmail MCP",
                enabled=True,
                transport="streamable_http",
                read_only=read_only,
                configuration_error="GMAIL_MCP_URL is not configured for streamable_http transport.",
                setup_hint="Set GMAIL_MCP_URL or switch GMAIL_MCP_TRANSPORT=stdio.",
            )
        headers: dict[str, str] = {}
        token = settings.gmail_mcp_bearer_token.strip()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return MCPServerConfig(
            name="gmail",
            display_name="Gmail MCP",
            enabled=True,
            transport="streamable_http",
            url=url,
            headers=headers,
            read_only=read_only,
        )

    # stdio transport (@gongrzhe/server-gmail-autoauth-mcp)
    default_oauth, default_creds = _default_gmail_oauth_paths()
    oauth_path = Path(settings.gmail_oauth_path).expanduser() if settings.gmail_oauth_path.strip() else default_oauth
    creds_path = (
        Path(settings.gmail_credentials_path).expanduser()
        if settings.gmail_credentials_path.strip()
        else default_creds
    )

    if not oauth_path.exists():
        return MCPServerConfig(
            name="gmail",
            display_name="Gmail MCP",
            enabled=True,
            transport="stdio",
            command=settings.gmail_mcp_command,
            args=list(settings.gmail_mcp_args),
            read_only=read_only,
            configuration_error=f"Gmail OAuth client file not found at '{oauth_path}'.",
            setup_hint=(
                "Download Google Cloud OAuth Desktop credentials as gcp-oauth.keys.json, "
                "set GMAIL_OAUTH_PATH, and run `npx @gongrzhe/server-gmail-autoauth-mcp auth`."
            ),
        )

    if not creds_path.exists():
        return MCPServerConfig(
            name="gmail",
            display_name="Gmail MCP",
            enabled=True,
            transport="stdio",
            command=settings.gmail_mcp_command,
            args=list(settings.gmail_mcp_args),
            read_only=read_only,
            configuration_error=f"Gmail authorized token file not found at '{creds_path}'.",
            setup_hint="Run `npx @gongrzhe/server-gmail-autoauth-mcp auth` to complete Google OAuth authorization.",
        )

    env: dict[str, str] = {
        "GMAIL_OAUTH_PATH": str(oauth_path),
        "GMAIL_CREDENTIALS_PATH": str(creds_path),
    }

    return MCPServerConfig(
        name="gmail",
        display_name="Gmail MCP",
        enabled=True,
        transport="stdio",
        command=settings.gmail_mcp_command,
        args=list(settings.gmail_mcp_args),
        env=env,
        read_only=read_only,
    )

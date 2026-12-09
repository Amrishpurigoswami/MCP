"""Google Calendar MCP server integration helper (@cocal/google-calendar-mcp).

Supports:
- stdio transport via `npx -y @cocal/google-calendar-mcp` with GOOGLE_OAUTH_CREDENTIALS
- streamable_http transport if an HTTP Calendar MCP endpoint is configured
"""

from pathlib import Path

from app.config.settings import Settings
from app.mcp.server_config import MCPServerConfig

CALENDAR_WRITE_TOOLS = frozenset(
    {
        "create-event",
        "create_event",
        "update-event",
        "update_event",
        "delete-event",
        "delete_event",
        "respond-to-event",
        "respond_to_event",
    }
)


def build_calendar_server_config(settings: Settings) -> MCPServerConfig:
    """Construct validated MCPServerConfig for the Google Calendar MCP server."""
    read_only = settings.read_only_mode or settings.calendar_read_only

    if not settings.calendar_mcp_enabled:
        return MCPServerConfig(
            name="calendar",
            display_name="Google Calendar MCP",
            enabled=False,
            transport=settings.calendar_mcp_transport,
            read_only=read_only,
        )

    if settings.calendar_mcp_transport == "streamable_http":
        url = settings.calendar_mcp_url.strip()
        if not url:
            return MCPServerConfig(
                name="calendar",
                display_name="Google Calendar MCP",
                enabled=True,
                transport="streamable_http",
                read_only=read_only,
                configuration_error="CALENDAR_MCP_URL is not configured for streamable_http transport.",
                setup_hint="Set CALENDAR_MCP_URL or switch CALENDAR_MCP_TRANSPORT=stdio.",
            )
        headers: dict[str, str] = {}
        token = settings.calendar_mcp_bearer_token.strip()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return MCPServerConfig(
            name="calendar",
            display_name="Google Calendar MCP",
            enabled=True,
            transport="streamable_http",
            url=url,
            headers=headers,
            read_only=read_only,
        )

    # stdio transport (@cocal/google-calendar-mcp)
    raw_oauth = settings.google_oauth_credentials.strip()
    if not raw_oauth:
        return MCPServerConfig(
            name="calendar",
            display_name="Google Calendar MCP",
            enabled=True,
            transport="stdio",
            command=settings.calendar_mcp_command,
            args=list(settings.calendar_mcp_args),
            read_only=read_only,
            configuration_error="GOOGLE_OAUTH_CREDENTIALS is not set in backend/.env.",
            setup_hint=(
                "Download Google Cloud Desktop App OAuth credentials JSON and set "
                "GOOGLE_OAUTH_CREDENTIALS to its absolute path in backend/.env."
            ),
        )

    oauth_path = Path(raw_oauth).expanduser()
    if not oauth_path.exists():
        return MCPServerConfig(
            name="calendar",
            display_name="Google Calendar MCP",
            enabled=True,
            transport="stdio",
            command=settings.calendar_mcp_command,
            args=list(settings.calendar_mcp_args),
            read_only=read_only,
            configuration_error=f"Google Calendar OAuth credentials file not found at '{oauth_path}'.",
            setup_hint="Verify GOOGLE_OAUTH_CREDENTIALS points to an existing gcp-oauth.keys.json file.",
        )

    args = list(settings.calendar_mcp_args)
    if read_only and "--enable-tools" not in args:
        # Restrict exposed tools to read-only operations when using @cocal/google-calendar-mcp
        args.extend(
            [
                "--enable-tools",
                "list-calendars,list-events,search-events,get-event,get-freebusy,get-current-time",
            ]
        )

    return MCPServerConfig(
        name="calendar",
        display_name="Google Calendar MCP",
        enabled=True,
        transport="stdio",
        command=settings.calendar_mcp_command,
        args=args,
        env={"GOOGLE_OAUTH_CREDENTIALS": str(oauth_path)},
        read_only=read_only,
    )

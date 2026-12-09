"""GitHub MCP server integration helper (github/github-mcp-server).

Supports:
- Streamable HTTP transport (e.g. https://api.githubcopilot.com/mcp/readonly or self-hosted HTTP)
- stdio transport (local `github-mcp-server` binary or Docker container)
"""

from app.config.settings import Settings
from app.mcp.server_config import MCPServerConfig

GITHUB_WRITE_TOOLS = frozenset(
    {
        "create_issue",
        "update_issue",
        "add_issue_comment",
        "create_pull_request",
        "merge_pull_request",
        "update_pull_request",
        "create_branch",
        "create_or_update_file",
        "delete_file",
        "push_files",
        "create_repository",
        "fork_repository",
    }
)


def build_github_server_config(settings: Settings) -> MCPServerConfig:
    """Construct validated MCPServerConfig for the official GitHub MCP server."""
    read_only = settings.read_only_mode or settings.github_read_only
    token = settings.github_personal_access_token.strip()

    if not settings.github_mcp_enabled:
        return MCPServerConfig(
            name="github",
            display_name="GitHub MCP",
            enabled=False,
            transport=settings.github_mcp_transport,
            read_only=read_only,
        )

    if settings.github_mcp_transport == "streamable_http":
        url = settings.github_mcp_url.strip()
        if not url:
            return MCPServerConfig(
                name="github",
                display_name="GitHub MCP",
                enabled=True,
                transport="streamable_http",
                read_only=read_only,
                configuration_error="GITHUB_MCP_URL is not configured.",
                setup_hint="Set GITHUB_MCP_URL (e.g. https://api.githubcopilot.com/mcp/readonly).",
            )
        if not token:
            return MCPServerConfig(
                name="github",
                display_name="GitHub MCP",
                enabled=True,
                transport="streamable_http",
                url=url,
                read_only=read_only,
                configuration_error="GITHUB_PERSONAL_ACCESS_TOKEN is not set in backend/.env.",
                setup_hint="Create a read-only GitHub PAT and set GITHUB_PERSONAL_ACCESS_TOKEN in backend/.env.",
            )

        headers: dict[str, str] = {"Authorization": f"Bearer {token}"}
        if read_only:
            headers["X-MCP-Readonly"] = "true"

        return MCPServerConfig(
            name="github",
            display_name="GitHub MCP",
            enabled=True,
            transport="streamable_http",
            url=url,
            headers=headers,
            read_only=read_only,
        )

    # stdio transport
    if not token:
        return MCPServerConfig(
            name="github",
            display_name="GitHub MCP",
            enabled=True,
            transport="stdio",
            command=settings.github_mcp_command,
            args=list(settings.github_mcp_args),
            read_only=read_only,
            configuration_error="GITHUB_PERSONAL_ACCESS_TOKEN is not set in backend/.env.",
            setup_hint="Set GITHUB_PERSONAL_ACCESS_TOKEN in backend/.env for stdio github-mcp-server.",
        )

    args = list(settings.github_mcp_args)
    if read_only and "--read-only" not in args and "github-mcp-server" in settings.github_mcp_command:
        args.append("--read-only")

    env = {"GITHUB_PERSONAL_ACCESS_TOKEN": token}
    if read_only:
        env["GITHUB_READ_ONLY"] = "1"

    return MCPServerConfig(
        name="github",
        display_name="GitHub MCP",
        enabled=True,
        transport="stdio",
        command=settings.github_mcp_command,
        args=args,
        env=env,
        read_only=read_only,
    )

"""Tests for MCPClientManager tool discovery, routing, and resilient failure handling."""

from contextlib import AsyncExitStack
from types import SimpleNamespace

import mcp.types as mcp_types
import pytest
from mcp import Tool as MCPTool

from app.config.settings import Settings
from app.core.tool_registry import ToolRegistry
from app.mcp.client_manager import MCPClientManager
from app.mcp.server_config import MCPServerConfig
from app.schemas.tools import ServerStatusEnum


def _fake_session_factory(server_tools: dict[str, list[MCPTool]], failing_servers: set[str] | None = None):
    failing = failing_servers or set()

    async def _factory(config: MCPServerConfig, _stack: AsyncExitStack):
        if config.name in failing:
            raise ConnectionError(f"Simulated connection failure for {config.name}")

        class _FakeSession:
            async def initialize(self):
                return SimpleNamespace()

            async def list_tools(self):
                return SimpleNamespace(tools=server_tools.get(config.name, []))

            async def call_tool(self, name: str, arguments: dict | None = None, **_kwargs):
                return mcp_types.CallToolResult(
                    content=[
                        mcp_types.TextContent(
                            type="text",
                            text=f"[{config.name}] executed {name} with {arguments}",
                        )
                    ],
                    is_error=False,
                )

        return _FakeSession()

    return _factory


def _build_test_configs() -> dict[str, MCPServerConfig]:
    return {
        "github": MCPServerConfig(
            name="github",
            display_name="GitHub MCP",
            enabled=True,
            transport="streamable_http",
            url="https://api.githubcopilot.com/mcp/readonly",
            headers={"Authorization": "Bearer test"},
        ),
        "gmail": MCPServerConfig(
            name="gmail",
            display_name="Gmail MCP",
            enabled=True,
            transport="stdio",
            command="npx",
            args=["-y", "@gongrzhe/server-gmail-autoauth-mcp"],
        ),
        "calendar": MCPServerConfig(
            name="calendar",
            display_name="Google Calendar MCP",
            enabled=True,
            transport="stdio",
            command="npx",
            args=["-y", "@cocal/google-calendar-mcp"],
        ),
    }


@pytest.mark.asyncio
async def test_mcp_manager_discovers_tools_for_github_gmail_calendar() -> None:
    """Requirements 2, 3, 4, 7: GitHub, Gmail, and Calendar tool discovery and routing work."""
    settings = Settings(_env_file=None)
    registry = ToolRegistry(read_only_mode=True)
    server_tools = {
        "github": [MCPTool(name="list_repositories", description="List repos", input_schema={"type": "object"})],
        "gmail": [MCPTool(name="search_emails", description="Search emails", input_schema={"type": "object"})],
        "calendar": [MCPTool(name="list-events", description="List events", input_schema={"type": "object"})],
    }

    manager = MCPClientManager(
        settings=settings,
        tool_registry=registry,
        configs=_build_test_configs(),
        session_factory=_fake_session_factory(server_tools),
    )

    try:
        await manager.initialize_all()

        statuses = {s.name: s for s in manager.get_statuses()}
        assert statuses["github"].status == ServerStatusEnum.CONNECTED
        assert statuses["gmail"].status == ServerStatusEnum.CONNECTED
        assert statuses["calendar"].status == ServerStatusEnum.CONNECTED
        assert registry.total_tools() == 3

        gh_res = await manager.call_tool("github", "list_repositories", {"per_page": 5})
        gm_res = await manager.call_tool("gmail", "search_emails", {"q": "internship"})
        cal_res = await manager.call_tool("calendar", "list-events", {"maxResults": 10})

        assert "[github] executed list_repositories" in gh_res["output"]
        assert "[gmail] executed search_emails" in gm_res["output"]
        assert "[calendar] executed list-events" in cal_res["output"]
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_unavailable_mcp_server_does_not_crash_others() -> None:
    """Requirement 10: One unavailable MCP server does not crash the app or block other servers."""
    settings = Settings(_env_file=None)
    registry = ToolRegistry(read_only_mode=True)
    server_tools = {
        "github": [MCPTool(name="list_repositories", description="List repos", input_schema={"type": "object"})],
        "calendar": [MCPTool(name="list-events", description="List events", input_schema={"type": "object"})],
    }

    manager = MCPClientManager(
        settings=settings,
        tool_registry=registry,
        configs=_build_test_configs(),
        session_factory=_fake_session_factory(server_tools, failing_servers={"gmail"}),
    )

    try:
        await manager.initialize_all()
        statuses = {s.name: s for s in manager.get_statuses()}

        assert statuses["github"].status == ServerStatusEnum.CONNECTED
        assert statuses["gmail"].status == ServerStatusEnum.ERROR
        assert "Simulated connection failure" in (statuses["gmail"].last_error or "")
        assert statuses["calendar"].status == ServerStatusEnum.CONNECTED
        assert registry.total_tools() == 2
    finally:
        await manager.shutdown()

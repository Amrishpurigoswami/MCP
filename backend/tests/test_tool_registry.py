"""Tests for ToolRegistry dynamic discovery, server mapping, conflicts, and Gemini schemas."""

from mcp import Tool as MCPTool
from mcp.types import ToolAnnotations

from app.core.tool_registry import ToolRegistry


def _make_mcp_tool(
    name: str,
    description: str,
    properties: dict | None = None,
    required: list[str] | None = None,
    read_only_hint: bool | None = None,
    destructive_hint: bool | None = None,
) -> MCPTool:
    annotations = None
    if read_only_hint is not None or destructive_hint is not None:
        annotations = ToolAnnotations(
            read_only_hint=read_only_hint,
            destructive_hint=destructive_hint,
        )
    return MCPTool(
        name=name,
        description=description,
        input_schema={
            "$schema": "http://json-schema.org/draft-07/schema#",
            "type": "object",
            "properties": properties or {},
            "required": required or [],
            "additionalProperties": False,
        },
        annotations=annotations,
    )


def test_tool_registry_maps_servers_and_resolves_naming_conflicts() -> None:
    """Requirement 5: Tools map accurately to source servers and handle name collisions safely."""
    registry = ToolRegistry(read_only_mode=True, require_write_confirmation=True)

    registry.set_server_tools(
        "github",
        "GitHub MCP",
        [
            _make_mcp_tool("list_repositories", "List GitHub repositories"),
            _make_mcp_tool("search", "Search GitHub code", {"query": {"type": "string"}}, ["query"]),
            _make_mcp_tool("create_issue", "Create GitHub issue", {"title": {"type": "string"}}, ["title"]),
        ],
    )
    registry.set_server_tools(
        "gmail",
        "Gmail MCP",
        [
            _make_mcp_tool("search", "Search Gmail emails", {"q": {"type": "string"}}, ["q"]),
            _make_mcp_tool("send_email", "Send an email", {"to": {"type": "string"}}, ["to"]),
        ],
    )
    registry.set_server_tools(
        "calendar",
        "Google Calendar MCP",
        [
            _make_mcp_tool("list-events", "List calendar events"),
        ],
    )

    # Read-only mode filters out create_issue and send_email
    assert registry.total_tools() == 4
    assert registry.resolve("create_issue") is None
    assert registry.resolve("send_email") is None

    # Colliding "search" tools are disambiguated by server prefix
    gh_search = registry.resolve("github__search")
    gm_search = registry.resolve("gmail__search")
    assert gh_search is not None and gh_search.server_name == "github" and gh_search.original_name == "search"
    assert gm_search is not None and gm_search.server_name == "gmail" and gm_search.original_name == "search"

    # Unique tools keep their original name
    cal_tool = registry.resolve("list-events")
    assert cal_tool is not None and cal_tool.server_name == "calendar"

    # Gemini declarations clean unsupported schema keywords like $schema and additionalProperties
    gemini_tools = registry.get_gemini_tools()
    assert len(gemini_tools) == 1
    decls = gemini_tools[0].function_declarations
    assert len(decls) == 4
    for decl in decls:
        assert "$schema" not in (decl.parameters_json_schema or {})
        assert "additionalProperties" not in (decl.parameters_json_schema or {})


def test_tool_registry_marks_write_tools_when_read_only_disabled() -> None:
    """Write tools require confirmation when READ_ONLY_MODE=false and REQUIRE_WRITE_CONFIRMATION=true."""
    registry = ToolRegistry(read_only_mode=False, require_write_confirmation=True)
    registry.set_server_tools(
        "gmail",
        "Gmail MCP",
        [
            _make_mcp_tool("search_emails", "Search emails"),
            _make_mcp_tool("send_email", "Send an email", {"to": {"type": "string"}}, ["to"]),
        ],
    )
    search_tool = registry.resolve("search_emails")
    send_tool = registry.resolve("send_email")

    assert search_tool is not None and search_tool.is_write_operation is False
    assert search_tool.requires_confirmation is False
    assert send_tool is not None and send_tool.is_write_operation is True
    assert send_tool.requires_confirmation is True


def test_tool_registry_validates_required_arguments() -> None:
    """Requirement 11: Missing required arguments raise ValueError during validation."""
    registry = ToolRegistry(read_only_mode=True)
    registry.set_server_tools(
        "github",
        "GitHub MCP",
        [_make_mcp_tool("get_issue", "Get issue", {"issue_number": {"type": "integer"}}, ["issue_number"])],
    )
    tool = registry.resolve("get_issue")
    assert tool is not None

    import pytest

    with pytest.raises(ValueError, match="issue_number"):
        registry.validate_arguments(tool, {})

    validated = registry.validate_arguments(tool, {"issue_number": 42})
    assert validated == {"issue_number": 42}

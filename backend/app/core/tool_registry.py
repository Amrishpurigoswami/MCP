"""Unified dynamic MCP tool registry and Gemini FunctionDeclaration converter."""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from typing import Any

from google.genai import types
from mcp import Tool as MCPTool

from app.mcp.calendar_client import CALENDAR_WRITE_TOOLS
from app.mcp.github_client import GITHUB_WRITE_TOOLS
from app.mcp.gmail_client import GMAIL_WRITE_TOOLS
from app.schemas.tools import ToolMetadata
from app.utils.logging import get_logger

logger = get_logger(__name__)

_SAFE_READ_PREFIXES = (
    "list_",
    "list-",
    "get_",
    "get-",
    "search_",
    "search-",
    "read_",
    "read-",
    "fetch_",
    "find_",
    "show_",
    "view_",
    "check_",
)

_WRITE_PREFIXES = (
    "send_",
    "send-",
    "delete_",
    "delete-",
    "remove_",
    "remove-",
    "create_",
    "create-",
    "update_",
    "update-",
    "modify_",
    "modify-",
    "merge_",
    "close_",
    "push_",
    "edit_",
    "patch_",
    "post_",
    "reply_",
    "forward_",
    "trash_",
    "archive_",
    "draft_",
    "fork_",
    "respond_",
    "respond-",
    "batch_modify",
    "batch_delete",
    "add_issue_comment",
    "apply_",
)

_ALL_KNOWN_WRITE_TOOLS = GITHUB_WRITE_TOOLS | GMAIL_WRITE_TOOLS | CALENDAR_WRITE_TOOLS


@dataclass(slots=True)
class RegisteredTool:
    """Internal representation of a discovered MCP tool."""

    gemini_name: str
    original_name: str
    server_name: str
    server_display_name: str
    description: str
    input_schema: dict[str, Any] = field(default_factory=dict)
    is_write_operation: bool = False
    requires_confirmation: bool = False

    def to_metadata(self) -> ToolMetadata:
        """Convert to public API ToolMetadata schema."""
        return ToolMetadata(
            gemini_name=self.gemini_name,
            original_name=self.original_name,
            server_name=self.server_name,
            server_display_name=self.server_display_name,
            description=self.description,
            input_schema=self.input_schema,
            is_write_operation=self.is_write_operation,
            requires_confirmation=self.requires_confirmation,
        )


def _sanitize_gemini_name(name: str) -> str:
    """Normalize a tool name to match Gemini's function name constraints."""
    cleaned = re.sub(r"[^a-zA-Z0-9_.-]", "_", name)
    if not cleaned or not re.match(r"^[a-zA-Z_]", cleaned):
        cleaned = f"t_{cleaned}"
    return cleaned[:64]


def _clean_json_schema(schema: dict[str, Any] | None) -> dict[str, Any]:
    """Sanitize an MCP JSON Schema for Gemini FunctionDeclaration compatibility."""
    if not schema:
        return {"type": "object", "properties": {}}

    cleaned = copy.deepcopy(schema)
    for key in ("$schema", "$id", "additionalProperties"):
        cleaned.pop(key, None)

    if "type" not in cleaned:
        cleaned["type"] = "object"
    if cleaned.get("type") == "object" and "properties" not in cleaned:
        cleaned["properties"] = {}

    def _walk(node: Any) -> None:
        if isinstance(node, dict):
            node.pop("$schema", None)
            node.pop("$id", None)
            node.pop("additionalProperties", None)
            for value in node.values():
                _walk(value)
        elif isinstance(node, list):
            for item in node:
                _walk(item)

    _walk(cleaned)
    return cleaned


def classify_write_operation(tool: MCPTool) -> bool:
    """Determine conservatively whether an MCP tool mutates external state."""
    annotations = getattr(tool, "annotations", None)
    if annotations is not None:
        if getattr(annotations, "destructive_hint", None) is True:
            return True
        if getattr(annotations, "read_only_hint", None) is True:
            return False

    lowered = tool.name.lower()
    if lowered in _ALL_KNOWN_WRITE_TOOLS:
        return True
    if lowered.startswith(_SAFE_READ_PREFIXES):
        return False
    if lowered.startswith(_WRITE_PREFIXES):
        return True
    return False


class ToolRegistry:
    """Maintains discovered MCP tools, server ownership, and Gemini declarations."""

    def __init__(
        self,
        *,
        read_only_mode: bool = True,
        require_write_confirmation: bool = True,
    ) -> None:
        self.read_only_mode = read_only_mode
        self.require_write_confirmation = require_write_confirmation
        self._raw_server_tools: dict[str, tuple[str, list[MCPTool]]] = {}
        self._by_gemini_name: dict[str, RegisteredTool] = {}
        self._by_server: dict[str, list[RegisteredTool]] = {}

    def set_server_tools(
        self,
        server_name: str,
        server_display_name: str,
        tools: list[MCPTool],
    ) -> None:
        """Replace discovered tools for a given MCP server and rebuild mappings."""
        self._raw_server_tools[server_name] = (server_display_name, list(tools))
        self._rebuild()

    def clear_server_tools(self, server_name: str) -> None:
        """Remove all tools belonging to a disconnected or failed server."""
        if server_name in self._raw_server_tools:
            del self._raw_server_tools[server_name]
            self._rebuild()

    def _rebuild(self) -> None:
        """Rebuild collision-safe Gemini <-> MCP tool mappings."""
        self._by_gemini_name.clear()
        self._by_server.clear()

        # First pass: detect sanitized name collisions across servers
        sanitized_counts: dict[str, int] = {}
        for server_name, (_display, tools) in self._raw_server_tools.items():
            for tool in tools:
                is_write = classify_write_operation(tool)
                if self.read_only_mode and is_write:
                    continue
                base = _sanitize_gemini_name(tool.name)
                sanitized_counts[base] = sanitized_counts.get(base, 0) + 1

        # Second pass: assign unique Gemini names and store metadata
        for server_name, (display_name, tools) in self._raw_server_tools.items():
            server_list: list[RegisteredTool] = []
            for tool in tools:
                is_write = classify_write_operation(tool)
                if self.read_only_mode and is_write:
                    logger.debug(
                        "Filtering write-capable tool '%s' from server '%s' (READ_ONLY_MODE=true)",
                        tool.name,
                        server_name,
                    )
                    continue

                base = _sanitize_gemini_name(tool.name)
                if sanitized_counts.get(base, 0) > 1:
                    gemini_name = _sanitize_gemini_name(f"{server_name}__{tool.name}")
                else:
                    gemini_name = base

                # Guard against rare secondary collisions after truncation
                suffix = 1
                candidate = gemini_name
                while candidate in self._by_gemini_name:
                    suffix += 1
                    candidate = _sanitize_gemini_name(f"{gemini_name[:58]}_{suffix}")
                gemini_name = candidate

                schema = tool.input_schema if isinstance(tool.input_schema, dict) else {}
                registered = RegisteredTool(
                    gemini_name=gemini_name,
                    original_name=tool.name,
                    server_name=server_name,
                    server_display_name=display_name,
                    description=(tool.description or f"MCP tool '{tool.name}' from {display_name}").strip(),
                    input_schema=schema,
                    is_write_operation=is_write,
                    requires_confirmation=is_write and self.require_write_confirmation,
                )
                self._by_gemini_name[gemini_name] = registered
                server_list.append(registered)

            self._by_server[server_name] = server_list

    def resolve(self, gemini_name: str) -> RegisteredTool | None:
        """Resolve a Gemini function call name to its registered MCP tool."""
        return self._by_gemini_name.get(gemini_name)

    def get_server_tool_count(self, server_name: str) -> int:
        """Return number of active registered tools for a server."""
        return len(self._by_server.get(server_name, []))

    def total_tools(self) -> int:
        """Return total number of registered tools across all servers."""
        return len(self._by_gemini_name)

    def get_tools_grouped_by_server(self) -> dict[str, list[ToolMetadata]]:
        """Return registered tools grouped by server name."""
        return {
            server_name: [t.to_metadata() for t in tools]
            for server_name, tools in self._by_server.items()
        }

    def get_gemini_tools(self) -> list[types.Tool]:
        """Build Gemini Tool object(s) containing FunctionDeclarations for all active tools."""
        if not self._by_gemini_name:
            return []

        declarations: list[types.FunctionDeclaration] = []
        for tool in self._by_gemini_name.values():
            declarations.append(
                types.FunctionDeclaration(
                    name=tool.gemini_name,
                    description=f"[{tool.server_display_name}] {tool.description}",
                    parameters_json_schema=_clean_json_schema(tool.input_schema),
                )
            )
        return [types.Tool(function_declarations=declarations)]

    def validate_arguments(self, tool: RegisteredTool, arguments: dict[str, Any] | None) -> dict[str, Any]:
        """Validate tool arguments against required JSON schema fields and types."""
        if arguments is None:
            args: dict[str, Any] = {}
        elif isinstance(arguments, dict):
            args = dict(arguments)
        else:
            raise ValueError(f"Tool '{tool.gemini_name}' arguments must be a JSON object.")

        schema = tool.input_schema or {}
        required = schema.get("required", [])
        if isinstance(required, list):
            missing = [field_name for field_name in required if field_name not in args]
            if missing:
                raise ValueError(
                    f"Missing required argument(s) for '{tool.gemini_name}': {', '.join(missing)}"
                )
        return args

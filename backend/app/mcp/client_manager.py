"""MCP Client Manager: manages independent MCP server sessions, discovery, routing, and lifecycle."""

from __future__ import annotations

import asyncio
import os
import shutil
import time
from contextlib import AsyncExitStack
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

import mcp.types as mcp_types
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

from app.config.settings import Settings
from app.core.tool_registry import ToolRegistry
from app.mcp.server_config import MCPServerConfig, build_server_configs
from app.schemas.tools import MCPServerStatus, MCPTransportType, ServerStatusEnum
from app.utils.error_handler import MCPConnectionError, MCPToolExecutionError
from app.utils.logging import get_logger

logger = get_logger(__name__)


@dataclass
class _ManagedServerState:
    """Tracks live session, runner task, and health state for one MCP server."""

    config: MCPServerConfig
    status: ServerStatusEnum = ServerStatusEnum.DISCONNECTED
    session: ClientSession | None = None
    last_error: str | None = None
    last_connected_at: datetime | None = None
    runner_task: asyncio.Task[None] | None = None
    stop_event: asyncio.Event | None = None
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


def _extract_result_text(result: mcp_types.CallToolResult) -> str:
    """Convert an MCP CallToolResult into a readable text/JSON payload."""
    parts: list[str] = []
    if getattr(result, "structured_content", None) is not None:
        import json

        try:
            return json.dumps(result.structured_content, ensure_ascii=False, default=str)
        except TypeError:
            parts.append(str(result.structured_content))

    for block in getattr(result, "content", []) or []:
        text = getattr(block, "text", None)
        if text is not None:
            parts.append(text)
        elif hasattr(block, "model_dump"):
            import json

            parts.append(json.dumps(block.model_dump(), ensure_ascii=False, default=str))
        else:
            parts.append(str(block))

    return "\n".join(parts).strip()


class MCPClientManager:
    """Coordinates independent connections to GitHub, Gmail, and Google Calendar MCP servers."""

    def __init__(
        self,
        settings: Settings,
        tool_registry: ToolRegistry,
        configs: dict[str, MCPServerConfig] | None = None,
        session_factory: Callable[[MCPServerConfig, AsyncExitStack], Any] | None = None,
    ) -> None:
        self.settings = settings
        self.tool_registry = tool_registry
        self._configs = configs if configs is not None else build_server_configs(settings)
        self._session_factory = session_factory
        self._servers: dict[str, _ManagedServerState] = {
            name: _ManagedServerState(
                config=cfg,
                status=ServerStatusEnum.DISABLED if not cfg.enabled else ServerStatusEnum.DISCONNECTED,
            )
            for name, cfg in self._configs.items()
        }

    async def initialize_all(self) -> None:
        """Connect to all enabled MCP servers concurrently; isolate individual failures."""
        tasks = [
            self.connect_server(name)
            for name, state in self._servers.items()
            if state.config.enabled
        ]
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def connect_server(self, server_name: str) -> bool:
        """Establish an independent MCP ClientSession and discover tools for one server."""
        state = self._servers.get(server_name)
        if state is None:
            raise MCPConnectionError(server_name, "Unknown MCP server.")

        async with state.lock:
            if not state.config.enabled:
                state.status = ServerStatusEnum.DISABLED
                state.last_error = None
                self.tool_registry.clear_server_tools(server_name)
                return False

            if state.config.configuration_error:
                state.status = ServerStatusEnum.ERROR
                state.last_error = state.config.configuration_error
                self.tool_registry.clear_server_tools(server_name)
                logger.warning(
                    "Skipping MCP connection for '%s': %s",
                    server_name,
                    state.config.configuration_error,
                )
                return False

            await self._disconnect_unlocked(state)

            state.status = ServerStatusEnum.CONNECTING
            state.last_error = None
            ready_event = asyncio.Event()
            stop_event = asyncio.Event()
            connect_error: list[BaseException] = []

            async def _runner() -> None:
                # Keep AsyncExitStack enter/exit inside the same asyncio task for anyio compatibility
                try:
                    async with AsyncExitStack() as stack:
                        session = await self._open_session(state.config, stack)
                        await asyncio.wait_for(
                            session.initialize(),
                            timeout=self.settings.mcp_connect_timeout_seconds,
                        )
                        tools_result = await asyncio.wait_for(
                            session.list_tools(),
                            timeout=self.settings.mcp_connect_timeout_seconds,
                        )
                        state.session = session
                        state.status = ServerStatusEnum.CONNECTED
                        state.last_connected_at = datetime.now(timezone.utc)
                        state.last_error = None
                        self.tool_registry.set_server_tools(
                            server_name=state.config.name,
                            server_display_name=state.config.display_name,
                            tools=list(tools_result.tools),
                        )
                        logger.info(
                            "Connected to %s (%s) with %d active tools",
                            state.config.display_name,
                            state.config.transport,
                            self.tool_registry.get_server_tool_count(server_name),
                        )
                        ready_event.set()
                        await stop_event.wait()
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    connect_error.append(exc)
                    state.session = None
                    state.status = ServerStatusEnum.ERROR
                    state.last_error = str(exc) or type(exc).__name__
                    self.tool_registry.clear_server_tools(server_name)
                    logger.warning(
                        "Failed to connect to %s (%s): %s",
                        state.config.display_name,
                        state.config.transport,
                        state.last_error,
                    )
                    ready_event.set()
                finally:
                    state.session = None

            state.stop_event = stop_event
            state.runner_task = asyncio.create_task(_runner(), name=f"mcp-{server_name}")

            try:
                await asyncio.wait_for(
                    ready_event.wait(),
                    timeout=self.settings.mcp_connect_timeout_seconds + 2.0,
                )
            except asyncio.TimeoutError:
                state.status = ServerStatusEnum.ERROR
                state.last_error = (
                    f"Timed out after {self.settings.mcp_connect_timeout_seconds}s connecting to {server_name}."
                )
                await self._disconnect_unlocked(state)
                return False

            return state.status == ServerStatusEnum.CONNECTED and not connect_error

    async def _open_session(self, config: MCPServerConfig, stack: AsyncExitStack) -> ClientSession:
        """Open transport and ClientSession for either stdio or streamable_http."""
        if self._session_factory is not None:
            return await self._session_factory(config, stack)

        if config.transport == "stdio":
            if not config.command:
                raise MCPConnectionError(config.name, "Missing stdio command.")
            resolved_command = shutil.which(config.command) or config.command
            merged_env = {**os.environ, **config.env}
            params = StdioServerParameters(
                command=resolved_command,
                args=config.args,
                env=merged_env,
            )
            read_stream, write_stream = await stack.enter_async_context(stdio_client(params))
            return await stack.enter_async_context(ClientSession(read_stream, write_stream))

        if config.transport == "streamable_http":
            if not config.url:
                raise MCPConnectionError(config.name, "Missing Streamable HTTP URL.")
            http_client = create_mcp_http_client(headers=config.headers or None)
            await stack.enter_async_context(http_client)
            read_stream, write_stream = await stack.enter_async_context(
                streamable_http_client(config.url, http_client=http_client)
            )
            return await stack.enter_async_context(ClientSession(read_stream, write_stream))

        raise MCPConnectionError(config.name, f"Unsupported transport '{config.transport}'.")

    async def _disconnect_unlocked(self, state: _ManagedServerState) -> None:
        """Gracefully close an existing runner task and session."""
        if state.stop_event is not None:
            state.stop_event.set()
        if state.runner_task is not None:
            try:
                await asyncio.wait_for(state.runner_task, timeout=5.0)
            except asyncio.TimeoutError:
                state.runner_task.cancel()
                try:
                    await state.runner_task
                except asyncio.CancelledError:
                    pass
            except Exception:
                pass
        state.runner_task = None
        state.stop_event = None
        state.session = None

    async def reconnect_server(self, server_name: str) -> bool:
        """Refresh configuration and reconnect a specific MCP server."""
        if server_name not in self._servers:
            raise MCPConnectionError(server_name, "Unknown MCP server.")
        refreshed = build_server_configs(self.settings)
        if server_name in refreshed:
            self._servers[server_name].config = refreshed[server_name]
        return await self.connect_server(server_name)

    async def call_tool(
        self,
        server_name: str,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Route a tool execution call to the owning MCP server session."""
        state = self._servers.get(server_name)
        if state is None:
            raise MCPToolExecutionError(server_name, tool_name, "Unknown MCP server.")

        if state.session is None or state.status != ServerStatusEnum.CONNECTED:
            logger.info("Server '%s' unavailable; attempting reconnect before calling '%s'", server_name, tool_name)
            reconnected = await self.connect_server(server_name)
            if not reconnected or state.session is None:
                raise MCPToolExecutionError(
                    server_name,
                    tool_name,
                    state.last_error or "MCP server is disconnected.",
                )

        started = time.perf_counter()
        try:
            result = await asyncio.wait_for(
                state.session.call_tool(
                    name=tool_name,
                    arguments=arguments or {},
                    read_timeout_seconds=self.settings.mcp_request_timeout_seconds,
                ),
                timeout=self.settings.mcp_request_timeout_seconds + 2.0,
            )
        except asyncio.TimeoutError as exc:
            raise MCPToolExecutionError(
                server_name,
                tool_name,
                f"Tool execution timed out after {self.settings.mcp_request_timeout_seconds}s.",
            ) from exc
        except Exception as exc:
            # Attempt a single reconnect on transport drop
            logger.warning(
                "Tool '%s' on '%s' raised %s; attempting reconnect and retry.",
                tool_name,
                server_name,
                type(exc).__name__,
            )
            reconnected = await self.connect_server(server_name)
            if not reconnected or state.session is None:
                state.status = ServerStatusEnum.ERROR
                state.last_error = str(exc) or type(exc).__name__
                raise MCPToolExecutionError(server_name, tool_name, state.last_error) from exc
            try:
                result = await asyncio.wait_for(
                    state.session.call_tool(
                        name=tool_name,
                        arguments=arguments or {},
                        read_timeout_seconds=self.settings.mcp_request_timeout_seconds,
                    ),
                    timeout=self.settings.mcp_request_timeout_seconds + 2.0,
                )
            except Exception as retry_exc:
                raise MCPToolExecutionError(
                    server_name,
                    tool_name,
                    str(retry_exc) or type(retry_exc).__name__,
                ) from retry_exc

        duration_ms = int((time.perf_counter() - started) * 1000)
        text_output = _extract_result_text(result)
        is_error = bool(getattr(result, "is_error", False))
        if is_error:
            raise MCPToolExecutionError(server_name, tool_name, text_output or "MCP tool returned an error.")

        return {
            "output": text_output or "Tool executed successfully with empty output.",
            "duration_ms": duration_ms,
        }

    def get_statuses(self) -> list[MCPServerStatus]:
        """Return safe status summaries for all configured MCP servers."""
        statuses: list[MCPServerStatus] = []
        for name, state in self._servers.items():
            statuses.append(
                MCPServerStatus(
                    name=name,
                    display_name=state.config.display_name,
                    enabled=state.config.enabled,
                    transport=MCPTransportType(state.config.transport),
                    status=state.status,
                    read_only=state.config.read_only,
                    tool_count=self.tool_registry.get_server_tool_count(name),
                    last_error=state.last_error,
                    last_connected_at=state.last_connected_at,
                )
            )
        return statuses

    async def shutdown(self) -> None:
        """Gracefully close all active MCP client sessions."""
        for state in self._servers.values():
            async with state.lock:
                await self._disconnect_unlocked(state)
                if state.config.enabled and state.status == ServerStatusEnum.CONNECTED:
                    state.status = ServerStatusEnum.DISCONNECTED

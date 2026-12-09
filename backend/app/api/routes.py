"""FastAPI REST API routes for chat, health, MCP status, and tool discovery."""

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.config.settings import Settings
from app.core.gemini_client import GeminiClient
from app.core.tool_registry import ToolRegistry
from app.mcp.client_manager import MCPClientManager
from app.schemas.chat import ChatRequest, ChatResponse, HealthResponse
from app.schemas.tools import MCPServerStatus, MCPStatusResponse, MCPToolsResponse, ServerStatusEnum
from app.services.chat_service import ChatService
from app.utils.error_handler import MCPConnectionError

router = APIRouter(prefix="/api", tags=["api"])


def _get_settings(request: Request) -> Settings:
    return request.app.state.settings


def _get_gemini_client(request: Request) -> GeminiClient:
    return request.app.state.gemini_client


def _get_mcp_manager(request: Request) -> MCPClientManager:
    return request.app.state.mcp_manager


def _get_tool_registry(request: Request) -> ToolRegistry:
    return request.app.state.tool_registry


def _get_chat_service(request: Request) -> ChatService:
    return request.app.state.chat_service


@router.get("/health", response_model=HealthResponse)
async def health_check(
    settings: Settings = Depends(_get_settings),
    gemini_client: GeminiClient = Depends(_get_gemini_client),
    mcp_manager: MCPClientManager = Depends(_get_mcp_manager),
    tool_registry: ToolRegistry = Depends(_get_tool_registry),
) -> HealthResponse:
    """Return backend health status without exposing credentials."""
    statuses = mcp_manager.get_statuses()
    connected_count = sum(1 for s in statuses if s.status == ServerStatusEnum.CONNECTED)
    overall = "ok" if gemini_client.is_configured else "degraded"
    return HealthResponse(
        status=overall,
        app_name=settings.app_name,
        gemini_configured=gemini_client.is_configured,
        connected_servers=connected_count,
        total_servers=len(statuses),
        total_tools=tool_registry.total_tools(),
    )


@router.get("/mcp/status", response_model=MCPStatusResponse)
async def get_mcp_status(
    mcp_manager: MCPClientManager = Depends(_get_mcp_manager),
    tool_registry: ToolRegistry = Depends(_get_tool_registry),
) -> MCPStatusResponse:
    """Return connection status for each configured MCP server."""
    servers = mcp_manager.get_statuses()
    connected_count = sum(1 for s in servers if s.status == ServerStatusEnum.CONNECTED)
    return MCPStatusResponse(
        servers=servers,
        connected_count=connected_count,
        total_tools=tool_registry.total_tools(),
    )


@router.get("/mcp/tools", response_model=MCPToolsResponse)
async def get_mcp_tools(
    tool_registry: ToolRegistry = Depends(_get_tool_registry),
) -> MCPToolsResponse:
    """Return dynamically discovered MCP tools grouped by server."""
    grouped = tool_registry.get_tools_grouped_by_server()
    return MCPToolsResponse(
        tools_by_server=grouped,
        total_tools=tool_registry.total_tools(),
    )


@router.post("/mcp/reconnect/{server_name}", response_model=MCPServerStatus)
async def reconnect_mcp_server(
    server_name: str,
    mcp_manager: MCPClientManager = Depends(_get_mcp_manager),
) -> MCPServerStatus:
    """Attempt to reconnect a specific MCP server and refresh its tools."""
    try:
        await mcp_manager.reconnect_server(server_name)
    except MCPConnectionError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=exc.message) from exc

    for item in mcp_manager.get_statuses():
        if item.name == server_name:
            return item
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Unknown server '{server_name}'.")


@router.post("/chat", response_model=ChatResponse)
async def chat(
    payload: ChatRequest,
    chat_service: ChatService = Depends(_get_chat_service),
) -> ChatResponse:
    """Handle a user chat message (or confirmation decision) via Gemini + MCP."""
    if not payload.message.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Message must not be empty.",
        )
    return await chat_service.process_message(payload)

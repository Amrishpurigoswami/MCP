"""FastAPI application entry point acting as the Multi-MCP Host."""

from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router as api_router
from app.config.settings import Settings, get_settings
from app.core.agent import MultiMCPAgent
from app.core.gemini_client import GeminiClient
from app.core.tool_registry import ToolRegistry
from app.mcp.client_manager import MCPClientManager
from app.services.chat_service import ChatService
from app.services.conversation_service import ConversationService
from app.utils.error_handler import register_exception_handlers
from app.utils.logging import get_logger, setup_logging

logger = get_logger(__name__)


def create_app(
    settings_override: Settings | None = None,
    connect_mcp_on_startup: bool = True,
) -> FastAPI:
    """Create and configure the FastAPI MCP Host application."""
    settings = settings_override or get_settings()
    setup_logging(level=settings.log_level, secrets=settings.get_configured_secrets())

    tool_registry = ToolRegistry(
        read_only_mode=settings.read_only_mode,
        require_write_confirmation=settings.require_write_confirmation,
    )
    gemini_client = GeminiClient(settings=settings)
    mcp_manager = MCPClientManager(settings=settings, tool_registry=tool_registry)
    conversation_service = ConversationService()
    agent = MultiMCPAgent(
        settings=settings,
        gemini_client=gemini_client,
        mcp_manager=mcp_manager,
        tool_registry=tool_registry,
    )
    chat_service = ChatService(agent=agent, conversation_service=conversation_service)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
        logger.info("Starting %s (%s)", settings.app_name, settings.app_env)
        if connect_mcp_on_startup:
            await mcp_manager.initialize_all()
        try:
            yield
        finally:
            logger.info("Shutting down MCP client sessions...")
            await mcp_manager.shutdown()

    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description="Traditional Multi-MCP AI Assistant powered by Gemini API and FastAPI",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.state.settings = settings
    app.state.tool_registry = tool_registry
    app.state.gemini_client = gemini_client
    app.state.mcp_manager = mcp_manager
    app.state.conversation_service = conversation_service
    app.state.agent = agent
    app.state.chat_service = chat_service

    register_exception_handlers(app)
    app.include_router(api_router)
    return app


app = create_app()

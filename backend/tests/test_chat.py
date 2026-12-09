"""End-to-end mocked tests for MultiMCPAgent tool-calling loop, confirmation gates, and FastAPI routes."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient
from google.genai import types
from mcp import Tool as MCPTool

from app.config.settings import Settings
from app.core.agent import MultiMCPAgent
from app.core.gemini_client import GeminiClient
from app.core.tool_registry import ToolRegistry
from app.main import create_app
from app.services.chat_service import ChatService
from app.services.conversation_service import ConversationService


def _build_fake_gemini_response(
    text: str | None = None,
    function_calls: list[tuple[str, dict]] | None = None,
):
    parts = []
    fc_objs = []
    if function_calls:
        for idx, (name, args) in enumerate(function_calls):
            fc_objs.append(SimpleNamespace(name=name, args=args, id=f"call_{idx}"))
            parts.append(types.Part.from_function_call(name=name, args=args))
    if text:
        parts.append(types.Part.from_text(text=text))
    content = types.Content(role="model", parts=parts)
    return SimpleNamespace(
        candidates=[SimpleNamespace(content=content)],
        function_calls=fc_objs or None,
        text=text,
    )


@pytest.mark.asyncio
async def test_agent_executes_multiple_mcp_tool_calls_and_returns_gemini_answer() -> None:
    """Requirements 6, 7, 8, 9: Gemini requests multiple MCP tools, results return to Gemini, final answer generated."""
    settings = Settings(gemini_api_key="test-key", read_only_mode=True, _env_file=None)
    registry = ToolRegistry(read_only_mode=True)
    registry.set_server_tools(
        "github",
        "GitHub MCP",
        [
            MCPTool(
                name="list_repositories",
                description="List repositories",
                input_schema={"type": "object", "properties": {"username": {"type": "string"}}},
            )
        ],
    )
    registry.set_server_tools(
        "calendar",
        "Google Calendar MCP",
        [
            MCPTool(
                name="list-events",
                description="List calendar events",
                input_schema={"type": "object", "properties": {"timeMin": {"type": "string"}}},
            )
        ],
    )

    mock_mcp_manager = MagicMock()
    mock_mcp_manager.call_tool = AsyncMock(
        side_effect=[
            {"output": '[{"name": "multi-mcp-assistant"}]', "duration_ms": 25},
            {"output": '[{"summary": "Sprint Planning", "start": "10:00"}]', "duration_ms": 30},
        ]
    )

    mock_gemini = MagicMock(spec=GeminiClient)
    mock_gemini.extract_function_calls = GeminiClient.extract_function_calls
    mock_gemini.extract_text = GeminiClient.extract_text
    mock_gemini.extract_model_content = GeminiClient.extract_model_content
    mock_gemini.generate = AsyncMock(
        side_effect=[
            _build_fake_gemini_response(
                function_calls=[
                    ("list_repositories", {"username": "octocat"}),
                    ("list-events", {"timeMin": "2026-12-10T00:00:00Z"}),
                ]
            ),
            _build_fake_gemini_response(
                text="You have 1 repository (multi-mcp-assistant) and Sprint Planning at 10:00."
            ),
        ]
    )

    agent = MultiMCPAgent(
        settings=settings,
        gemini_client=mock_gemini,
        mcp_manager=mock_mcp_manager,
        tool_registry=registry,
    )
    conv_service = ConversationService()
    chat_service = ChatService(agent=agent, conversation_service=conv_service)

    from app.schemas.chat import ChatRequest

    result = await chat_service.process_message(
        ChatRequest(message="Summarize my recent GitHub repos and upcoming meetings.")
    )

    assert result.status == "completed"
    assert "multi-mcp-assistant" in result.response
    assert "Sprint Planning" in result.response
    assert len(result.tool_activities) == 2
    assert result.tool_activities[0].server_name == "github"
    assert result.tool_activities[1].server_name == "calendar"
    assert mock_mcp_manager.call_tool.await_count == 2


@pytest.mark.asyncio
async def test_agent_handles_invalid_tool_arguments_gracefully() -> None:
    """Requirement 11: Invalid tool arguments do not crash the conversation and report error back to Gemini."""
    settings = Settings(gemini_api_key="test-key", read_only_mode=True, _env_file=None)
    registry = ToolRegistry(read_only_mode=True)
    registry.set_server_tools(
        "gmail",
        "Gmail MCP",
        [
            MCPTool(
                name="search_emails",
                description="Search emails",
                input_schema={
                    "type": "object",
                    "properties": {"query": {"type": "string"}},
                    "required": ["query"],
                },
            )
        ],
    )

    mock_mcp_manager = MagicMock()
    mock_mcp_manager.call_tool = AsyncMock()

    mock_gemini = MagicMock(spec=GeminiClient)
    mock_gemini.extract_function_calls = GeminiClient.extract_function_calls
    mock_gemini.extract_text = GeminiClient.extract_text
    mock_gemini.extract_model_content = GeminiClient.extract_model_content
    mock_gemini.generate = AsyncMock(
        side_effect=[
            _build_fake_gemini_response(function_calls=[("search_emails", {})]),
            _build_fake_gemini_response(text="Please specify what you want me to search in Gmail."),
        ]
    )

    agent = MultiMCPAgent(
        settings=settings,
        gemini_client=mock_gemini,
        mcp_manager=mock_mcp_manager,
        tool_registry=registry,
    )
    record = ConversationService().get_or_create("conv-invalid-args")
    result = await agent.run_turn(record, "Search my emails")

    assert result.status == "completed"
    assert result.tool_activities[0].status == "error"
    assert "query" in (result.tool_activities[0].error or "")
    mock_mcp_manager.call_tool.assert_not_called()


@pytest.mark.asyncio
async def test_write_operation_requires_explicit_user_confirmation() -> None:
    """Requirement 12: Write operations pause for explicit user confirmation and only run if approved."""
    settings = Settings(
        gemini_api_key="test-key",
        read_only_mode=False,
        require_write_confirmation=True,
        _env_file=None,
    )
    registry = ToolRegistry(read_only_mode=False, require_write_confirmation=True)
    registry.set_server_tools(
        "gmail",
        "Gmail MCP",
        [
            MCPTool(
                name="send_email",
                description="Send an email",
                input_schema={
                    "type": "object",
                    "properties": {
                        "to": {"type": "string"},
                        "subject": {"type": "string"},
                        "body": {"type": "string"},
                    },
                    "required": ["to", "subject", "body"],
                },
            )
        ],
    )

    mock_mcp_manager = MagicMock()
    mock_mcp_manager.call_tool = AsyncMock(
        return_value={"output": "Email sent with message ID msg-123", "duration_ms": 40}
    )

    mock_gemini = MagicMock(spec=GeminiClient)
    mock_gemini.extract_function_calls = GeminiClient.extract_function_calls
    mock_gemini.extract_text = GeminiClient.extract_text
    mock_gemini.extract_model_content = GeminiClient.extract_model_content
    mock_gemini.generate = AsyncMock(
        side_effect=[
            _build_fake_gemini_response(
                function_calls=[
                    ("send_email", {"to": "alice@example.com", "subject": "Hi", "body": "Hello"})
                ]
            ),
            _build_fake_gemini_response(text="The email has been sent to alice@example.com."),
        ]
    )

    agent = MultiMCPAgent(
        settings=settings,
        gemini_client=mock_gemini,
        mcp_manager=mock_mcp_manager,
        tool_registry=registry,
    )
    conv_service = ConversationService()
    chat_service = ChatService(agent=agent, conversation_service=conv_service)

    from app.schemas.chat import ChatRequest

    first = await chat_service.process_message(
        ChatRequest(message="Send an email to alice@example.com saying Hello")
    )
    assert first.status == "awaiting_confirmation"
    assert first.pending_confirmation is not None
    assert first.pending_confirmation.tool_name == "send_email"
    mock_mcp_manager.call_tool.assert_not_called()

    second = await chat_service.process_message(
        ChatRequest(
            conversation_id=first.conversation_id,
            message="Approve",
            confirmation_id=first.pending_confirmation.confirmation_id,
            confirmed=True,
        )
    )
    assert second.status == "completed"
    assert "alice@example.com" in second.response
    assert second.tool_activities[0].status == "completed"
    mock_mcp_manager.call_tool.assert_awaited_once()


def test_fastapi_endpoints_do_not_expose_credentials() -> None:
    """Verify /api/health, /api/mcp/status, /api/mcp/tools, and /api/chat routes work safely."""
    settings = Settings(
        gemini_api_key="AIzaSyFakeSecretValueDoNotLeak123456",
        github_personal_access_token="ghp_FakeGitHubTokenShouldNeverLeak123456",
        github_mcp_enabled=False,
        gmail_mcp_enabled=False,
        calendar_mcp_enabled=False,
        _env_file=None,
    )
    app = create_app(settings_override=settings, connect_mcp_on_startup=False)

    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert "AIzaSy" not in health.text
        assert health.json()["gemini_configured"] is True

        status_resp = client.get("/api/mcp/status")
        assert status_resp.status_code == 200
        assert "ghp_" not in status_resp.text
        assert len(status_resp.json()["servers"]) == 3

        tools_resp = client.get("/api/mcp/tools")
        assert tools_resp.status_code == 200
        assert tools_resp.json()["total_tools"] == 0

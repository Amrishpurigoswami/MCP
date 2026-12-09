"""Tests for GeminiClient integration and direct conversational responses."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from google.genai import types

from app.config.settings import Settings
from app.core.gemini_client import GeminiClient
from app.utils.error_handler import GeminiClientError


def test_gemini_client_unconfigured_raises_clean_error() -> None:
    """Calling generate without GEMINI_API_KEY raises GeminiClientError without crashing."""
    settings = Settings(gemini_api_key="", _env_file=None)
    client = GeminiClient(settings=settings)
    assert client.is_configured is False

    import asyncio

    with pytest.raises(GeminiClientError, match="GEMINI_API_KEY"):
        asyncio.run(
            client.generate(
                contents=[types.Content(role="user", parts=[types.Part.from_text(text="Hello")])]
            )
        )


@pytest.mark.asyncio
async def test_gemini_responds_to_normal_question_without_tools() -> None:
    """Requirement 1: Gemini answers normal questions directly without calling MCP tools."""
    mock_sdk_client = MagicMock()
    expected_part = types.Part.from_text(text="Model Context Protocol connects AI models to external tools.")
    expected_content = types.Content(role="model", parts=[expected_part])
    fake_response = SimpleNamespace(
        candidates=[SimpleNamespace(content=expected_content)],
        function_calls=None,
        text="Model Context Protocol connects AI models to external tools.",
    )
    mock_sdk_client.aio.models.generate_content = AsyncMock(return_value=fake_response)

    settings = Settings(gemini_api_key="test-key-value", _env_file=None)
    client = GeminiClient(settings=settings, client=mock_sdk_client)
    assert client.is_configured is True

    response = await client.generate(
        contents=[types.Content(role="user", parts=[types.Part.from_text(text="What is MCP?")])],
        tools=[],
    )

    assert GeminiClient.extract_function_calls(response) == []
    assert "Model Context Protocol" in GeminiClient.extract_text(response)
    mock_sdk_client.aio.models.generate_content.assert_awaited_once()

"""Dedicated Google Gemini API client using the official google-genai SDK."""

from __future__ import annotations

from typing import Any

from google import genai
from google.genai import types

from app.config.settings import Settings
from app.utils.error_handler import GeminiClientError
from app.utils.logging import get_logger

logger = get_logger(__name__)

DEFAULT_SYSTEM_INSTRUCTION = """You are a helpful, accurate Multi-MCP AI Assistant powered by Gemini.
You have access to external tools provided dynamically through independent MCP servers:
- GitHub MCP (repositories, issues, pull requests, commits, files)
- Gmail MCP (emails, threads, messages, labels)
- Google Calendar MCP (calendars, upcoming events, meetings, availability)

Guidelines:
1. Only use tools when external or user-specific data from GitHub, Gmail, or Google Calendar is needed.
2. Answer general knowledge, programming, or conversational questions directly without calling tools.
3. Never invent tool names, tool outputs, email contents, events, or repository data.
4. When multiple platforms are involved (e.g., Calendar + Gmail or GitHub + Gmail), call the relevant tools and synthesize a clear, accurate response.
5. If a tool returns an error or a server is disconnected, explain the issue transparently to the user based on the actual error.
6. Respect read-only boundaries and confirmation requirements for any write operations."""


class GeminiClient:
    """Async wrapper around the official google-genai SDK."""

    def __init__(self, settings: Settings, client: genai.Client | None = None) -> None:
        self.settings = settings
        self.model = settings.gemini_model
        self._client = client
        if self._client is None and settings.gemini_api_key.strip():
            self._client = genai.Client(api_key=settings.gemini_api_key.strip())

    @property
    def is_configured(self) -> bool:
        """Return True when a Gemini client is initialized with an API key."""
        return self._client is not None

    def _ensure_client(self) -> genai.Client:
        if self._client is None:
            raise GeminiClientError(
                "GEMINI_API_KEY is not configured. Please set it in backend/.env.",
                status_code=503,
            )
        return self._client

    async def generate(
        self,
        contents: list[types.Content],
        tools: list[types.Tool] | None = None,
        system_instruction: str = DEFAULT_SYSTEM_INSTRUCTION,
    ) -> Any:
        """Send conversation contents and optional tool declarations to Gemini asynchronously."""
        client = self._ensure_client()

        config_kwargs: dict[str, Any] = {
            "system_instruction": system_instruction,
            "temperature": 0.2,
            "automatic_function_calling": types.AutomaticFunctionCallingConfig(disable=True),
        }
        if tools:
            config_kwargs["tools"] = tools

        config = types.GenerateContentConfig(**config_kwargs)

        try:
            return await client.aio.models.generate_content(
                model=self.model,
                contents=contents,
                config=config,
            )
        except Exception as exc:
            logger.error("Gemini API call failed: %s", type(exc).__name__)
            raise GeminiClientError(f"Gemini API request failed: {exc}") from exc

    @staticmethod
    def extract_function_calls(response: Any) -> list[Any]:
        """Extract requested function calls from a Gemini response."""
        calls = getattr(response, "function_calls", None)
        return list(calls) if calls else []

    @staticmethod
    def extract_text(response: Any) -> str:
        """Safely extract text parts from a Gemini response without triggering non-text warnings."""
        candidates = getattr(response, "candidates", None) or []
        if candidates:
            content = getattr(candidates[0], "content", None)
            parts = getattr(content, "parts", None) or []
            texts = [part.text for part in parts if getattr(part, "text", None)]
            if texts:
                return "\n".join(texts).strip()
        text = getattr(response, "text", None)
        return text.strip() if isinstance(text, str) else ""

    @staticmethod
    def extract_model_content(response: Any) -> types.Content | None:
        """Extract the model's Content turn from the first candidate."""
        candidates = getattr(response, "candidates", None) or []
        if candidates and getattr(candidates[0], "content", None) is not None:
            return candidates[0].content
        return None

"""Conversation state management with extensible storage abstraction."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Protocol

from google.genai import types

from app.schemas.tools import PendingConfirmation, ToolActivityItem


@dataclass
class PendingToolCallState:
    """State preserved while awaiting explicit user confirmation for a write tool."""

    confirmation: PendingConfirmation
    contents: list[types.Content]
    pending_calls: list[dict[str, Any]]
    current_index: int
    collected_response_parts: list[types.Part]
    tool_activities: list[ToolActivityItem]
    step_counter: int


@dataclass
class ConversationRecord:
    """Stores conversation history and any pending confirmation state."""

    conversation_id: str
    contents: list[types.Content] = field(default_factory=list)
    pending_confirmation: PendingToolCallState | None = None
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class ConversationStore(Protocol):
    """Abstract interface allowing future replacement with database-backed storage."""

    def get_or_create(self, conversation_id: str | None = None) -> ConversationRecord: ...
    def save(self, record: ConversationRecord) -> None: ...
    def get(self, conversation_id: str) -> ConversationRecord | None: ...


class InMemoryConversationStore:
    """In-memory conversation storage suitable for single-instance v1 deployments."""

    def __init__(self, max_history_turns: int = 24) -> None:
        self._records: dict[str, ConversationRecord] = {}
        self._max_history_turns = max_history_turns

    def get(self, conversation_id: str) -> ConversationRecord | None:
        return self._records.get(conversation_id)

    def get_or_create(self, conversation_id: str | None = None) -> ConversationRecord:
        cid = (conversation_id or "").strip() or str(uuid.uuid4())
        record = self._records.get(cid)
        if record is None:
            record = ConversationRecord(conversation_id=cid)
            self._records[cid] = record
        return record

    def save(self, record: ConversationRecord) -> None:
        record.updated_at = datetime.now(timezone.utc)
        # Keep only the most recent conversational turns (starting cleanly at a user turn)
        if len(record.contents) > self._max_history_turns:
            trimmed = record.contents[-self._max_history_turns :]
            while trimmed and getattr(trimmed[0], "role", None) != "user":
                trimmed.pop(0)
            record.contents = trimmed
        self._records[record.conversation_id] = record


class ConversationService:
    """High-level conversation service wrapping a pluggable ConversationStore."""

    def __init__(self, store: ConversationStore | None = None) -> None:
        self._store: ConversationStore = store or InMemoryConversationStore()

    def get_or_create(self, conversation_id: str | None = None) -> ConversationRecord:
        return self._store.get_or_create(conversation_id)

    def get(self, conversation_id: str) -> ConversationRecord | None:
        return self._store.get(conversation_id)

    def save(self, record: ConversationRecord) -> None:
        self._store.save(record)

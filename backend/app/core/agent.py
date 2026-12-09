"""AI Agent orchestrating Gemini function calling and multi-server MCP tool execution."""

from __future__ import annotations

import uuid
from typing import Any

from google.genai import types

from app.config.settings import Settings
from app.core.gemini_client import GeminiClient
from app.core.tool_registry import RegisteredTool, ToolRegistry
from app.mcp.client_manager import MCPClientManager
from app.schemas.chat import ChatResponse
from app.schemas.tools import PendingConfirmation, ToolActivityItem
from app.services.conversation_service import ConversationRecord, PendingToolCallState
from app.utils.error_handler import MCPToolExecutionError
from app.utils.logging import get_logger

logger = get_logger(__name__)


def _serialize_call(call: Any) -> dict[str, Any]:
    """Convert a Gemini FunctionCall object into a plain dict."""
    args = getattr(call, "args", None)
    return {
        "name": getattr(call, "name", ""),
        "args": dict(args) if isinstance(args, dict) else {},
        "id": getattr(call, "id", None),
    }


def _summarize_output(text: str, max_len: int = 160) -> str:
    """Produce a concise single-line preview of tool output for UI activity status."""
    cleaned = " ".join(text.split())
    if len(cleaned) <= max_len:
        return cleaned
    return f"{cleaned[: max_len - 3]}..."


class MultiMCPAgent:
    """Coordinates Gemini reasoning with dynamically discovered MCP tools."""

    def __init__(
        self,
        settings: Settings,
        gemini_client: GeminiClient,
        mcp_manager: MCPClientManager,
        tool_registry: ToolRegistry,
    ) -> None:
        self.settings = settings
        self.gemini_client = gemini_client
        self.mcp_manager = mcp_manager
        self.tool_registry = tool_registry

    async def run_turn(
        self,
        record: ConversationRecord,
        user_message: str,
        confirmation_id: str | None = None,
        confirmed: bool | None = None,
    ) -> ChatResponse:
        """Execute a complete conversation turn or resume a confirmed write tool."""
        if confirmation_id and record.pending_confirmation is not None:
            return await self._resume_confirmation(
                record=record,
                confirmation_id=confirmation_id,
                confirmed=bool(confirmed),
            )

        # Clear stale pending confirmation if user sends a fresh query
        record.pending_confirmation = None
        working_contents = list(record.contents)
        working_contents.append(
            types.Content(role="user", parts=[types.Part.from_text(text=user_message)])
        )

        return await self._execute_reasoning_loop(
            record=record,
            working_contents=working_contents,
            tool_activities=[],
            step_counter=0,
        )

    async def _resume_confirmation(
        self,
        record: ConversationRecord,
        confirmation_id: str,
        confirmed: bool,
    ) -> ChatResponse:
        """Resume or cancel a paused write operation after explicit user approval."""
        pending = record.pending_confirmation
        if pending is None or pending.confirmation.confirmation_id != confirmation_id:
            return ChatResponse(
                conversation_id=record.conversation_id,
                response="No matching pending confirmation was found. Please repeat your request.",
                tool_activities=[],
                status="error",
            )

        record.pending_confirmation = None
        working_contents = list(pending.contents)
        response_parts = list(pending.collected_response_parts)
        activities = list(pending.tool_activities)
        step_counter = pending.step_counter

        current_call = pending.pending_calls[pending.current_index]
        call_name = current_call["name"]
        call_args = current_call["args"]
        call_id = current_call.get("id")
        tool = self.tool_registry.resolve(call_name)

        if confirmed and tool is not None:
            part, activity = await self._invoke_registered_tool(
                tool=tool,
                raw_args=call_args,
                call_id=call_id,
                step=step_counter + 1,
                bypass_confirmation=True,
            )
            step_counter += 1
            response_parts.append(part)
            if activities and activities[-1].status == "awaiting_confirmation":
                activities[-1] = activity
            else:
                activities.append(activity)
        else:
            step_counter += 1
            cancelled_activity = ToolActivityItem(
                step=step_counter,
                server_name=pending.confirmation.server_name,
                server_display_name=pending.confirmation.server_display_name,
                tool_name=pending.confirmation.tool_name,
                arguments=pending.confirmation.arguments,
                status="cancelled",
                summary="Write operation cancelled by user.",
            )
            if activities and activities[-1].status == "awaiting_confirmation":
                activities[-1] = cancelled_activity
            else:
                activities.append(cancelled_activity)
            response_parts.append(
                types.Part.from_function_response(
                    name=call_name,
                    id=call_id,
                    response={"error": "User declined to execute this write operation."},
                )
            )

        # Process any remaining calls in the batch
        remaining_index = pending.current_index + 1
        pause_response = await self._process_call_batch(
            record=record,
            working_contents=working_contents,
            calls=pending.pending_calls,
            start_index=remaining_index,
            response_parts=response_parts,
            activities=activities,
            step_counter=step_counter,
        )
        if pause_response is not None:
            return pause_response

        working_contents.append(types.Content(role="user", parts=response_parts))
        return await self._execute_reasoning_loop(
            record=record,
            working_contents=working_contents,
            tool_activities=activities,
            step_counter=activities[-1].step if activities else step_counter,
        )

    async def _execute_reasoning_loop(
        self,
        record: ConversationRecord,
        working_contents: list[types.Content],
        tool_activities: list[ToolActivityItem],
        step_counter: int,
    ) -> ChatResponse:
        """Run Gemini <-> MCP tool-calling iterations up to agent_max_tool_calls."""
        gemini_tools = self.tool_registry.get_gemini_tools()
        max_calls = self.settings.agent_max_tool_calls

        for _iteration in range(max_calls + 1):
            # If tool call limit is reached, ask Gemini to wrap up without further tools
            tools_for_turn = gemini_tools if step_counter < max_calls else None
            response = await self.gemini_client.generate(
                contents=working_contents,
                tools=tools_for_turn,
            )

            model_content = self.gemini_client.extract_model_content(response)
            if model_content is not None:
                working_contents.append(model_content)

            raw_calls = self.gemini_client.extract_function_calls(response)
            if not raw_calls or step_counter >= max_calls:
                final_text = self.gemini_client.extract_text(response)
                if not final_text and step_counter >= max_calls:
                    final_text = (
                        "I reached the maximum number of tool calls for this request. "
                        "Here is what I gathered so far based on the completed tool steps."
                    )
                record.contents = working_contents
                return ChatResponse(
                    conversation_id=record.conversation_id,
                    response=final_text or "I could not generate a response.",
                    tool_activities=tool_activities,
                    status="completed",
                )

            serialized_calls = [_serialize_call(c) for c in raw_calls]
            response_parts: list[types.Part] = []

            pause_response = await self._process_call_batch(
                record=record,
                working_contents=working_contents,
                calls=serialized_calls,
                start_index=0,
                response_parts=response_parts,
                activities=tool_activities,
                step_counter=step_counter,
            )
            if pause_response is not None:
                return pause_response

            step_counter = tool_activities[-1].step if tool_activities else step_counter
            working_contents.append(types.Content(role="user", parts=response_parts))

        record.contents = working_contents
        return ChatResponse(
            conversation_id=record.conversation_id,
            response="Tool execution limit reached before completing the response.",
            tool_activities=tool_activities,
            status="completed",
        )

    async def _process_call_batch(
        self,
        record: ConversationRecord,
        working_contents: list[types.Content],
        calls: list[dict[str, Any]],
        start_index: int,
        response_parts: list[types.Part],
        activities: list[ToolActivityItem],
        step_counter: int,
    ) -> ChatResponse | None:
        """Process a list of tool calls, pausing if write confirmation is required."""
        max_calls = self.settings.agent_max_tool_calls

        for idx in range(start_index, len(calls)):
            if step_counter >= max_calls:
                call = calls[idx]
                response_parts.append(
                    types.Part.from_function_response(
                        name=call["name"],
                        id=call.get("id"),
                        response={"error": "Maximum tool-call limit reached for this turn."},
                    )
                )
                continue

            call = calls[idx]
            call_name = call["name"]
            call_args = call["args"]
            call_id = call.get("id")
            step_counter += 1

            tool = self.tool_registry.resolve(call_name)
            if tool is None:
                activities.append(
                    ToolActivityItem(
                        step=step_counter,
                        server_name="unknown",
                        server_display_name="Unknown MCP",
                        tool_name=call_name,
                        arguments=call_args,
                        status="error",
                        error=f"Unregistered tool '{call_name}'.",
                        summary=f"Tool '{call_name}' is not registered.",
                    )
                )
                response_parts.append(
                    types.Part.from_function_response(
                        name=call_name,
                        id=call_id,
                        response={"error": f"Tool '{call_name}' is not available."},
                    )
                )
                continue

            # Security check: enforce read-only mode
            if self.settings.read_only_mode and tool.is_write_operation:
                activities.append(
                    ToolActivityItem(
                        step=step_counter,
                        server_name=tool.server_name,
                        server_display_name=tool.server_display_name,
                        tool_name=tool.original_name,
                        arguments=call_args,
                        status="blocked",
                        error="Blocked by READ_ONLY_MODE.",
                        summary="Write operation blocked by read-only policy.",
                    )
                )
                response_parts.append(
                    types.Part.from_function_response(
                        name=call_name,
                        id=call_id,
                        response={"error": "This operation is blocked because READ_ONLY_MODE is enabled."},
                    )
                )
                continue

            # Validate arguments before requesting confirmation or executing
            try:
                validated_args = self.tool_registry.validate_arguments(tool, call_args)
            except ValueError as exc:
                activities.append(
                    ToolActivityItem(
                        step=step_counter,
                        server_name=tool.server_name,
                        server_display_name=tool.server_display_name,
                        tool_name=tool.original_name,
                        arguments=call_args,
                        status="error",
                        error=str(exc),
                        summary=str(exc),
                    )
                )
                response_parts.append(
                    types.Part.from_function_response(
                        name=call_name,
                        id=call_id,
                        response={"error": str(exc)},
                    )
                )
                continue

            # Security check: require explicit user confirmation for write tools
            if tool.requires_confirmation:
                confirmation = PendingConfirmation(
                    confirmation_id=str(uuid.uuid4()),
                    server_name=tool.server_name,
                    server_display_name=tool.server_display_name,
                    tool_name=tool.original_name,
                    arguments=validated_args,
                    reason=(
                        f"'{tool.original_name}' on {tool.server_display_name} modifies external data "
                        "and requires your explicit confirmation before execution."
                    ),
                )
                activities.append(
                    ToolActivityItem(
                        step=step_counter,
                        server_name=tool.server_name,
                        server_display_name=tool.server_display_name,
                        tool_name=tool.original_name,
                        arguments=validated_args,
                        status="awaiting_confirmation",
                        summary="Waiting for user confirmation.",
                    )
                )
                record.pending_confirmation = PendingToolCallState(
                    confirmation=confirmation,
                    contents=working_contents,
                    pending_calls=calls,
                    current_index=idx,
                    collected_response_parts=response_parts,
                    tool_activities=activities,
                    step_counter=step_counter - 1,
                )
                return ChatResponse(
                    conversation_id=record.conversation_id,
                    response=(
                        f"Confirmation required before executing **{tool.original_name}** "
                        f"on **{tool.server_display_name}**. Please approve or cancel below."
                    ),
                    tool_activities=activities,
                    pending_confirmation=confirmation,
                    status="awaiting_confirmation",
                )

            part, activity = await self._invoke_registered_tool(
                tool=tool,
                raw_args=validated_args,
                call_id=call_id,
                step=step_counter,
                bypass_confirmation=False,
            )
            response_parts.append(part)
            activities.append(activity)

        return None

    async def _invoke_registered_tool(
        self,
        tool: RegisteredTool,
        raw_args: dict[str, Any],
        call_id: str | None,
        step: int,
        bypass_confirmation: bool,
    ) -> tuple[types.Part, ToolActivityItem]:
        """Validate and execute a single MCP tool via MCPClientManager."""
        if self.settings.read_only_mode and tool.is_write_operation:
            msg = "Write operations are disabled in READ_ONLY_MODE."
            return (
                types.Part.from_function_response(
                    name=tool.gemini_name,
                    id=call_id,
                    response={"error": msg},
                ),
                ToolActivityItem(
                    step=step,
                    server_name=tool.server_name,
                    server_display_name=tool.server_display_name,
                    tool_name=tool.original_name,
                    arguments=raw_args,
                    status="blocked",
                    error=msg,
                    summary=msg,
                ),
            )

        if tool.requires_confirmation and not bypass_confirmation:
            msg = "Explicit user confirmation is required before running write operations."
            return (
                types.Part.from_function_response(
                    name=tool.gemini_name,
                    id=call_id,
                    response={"error": msg},
                ),
                ToolActivityItem(
                    step=step,
                    server_name=tool.server_name,
                    server_display_name=tool.server_display_name,
                    tool_name=tool.original_name,
                    arguments=raw_args,
                    status="blocked",
                    error=msg,
                    summary=msg,
                ),
            )

        try:
            validated_args = self.tool_registry.validate_arguments(tool, raw_args)
            result = await self.mcp_manager.call_tool(
                server_name=tool.server_name,
                tool_name=tool.original_name,
                arguments=validated_args,
            )
            output_text = result["output"]
            return (
                types.Part.from_function_response(
                    name=tool.gemini_name,
                    id=call_id,
                    response={"result": output_text},
                ),
                ToolActivityItem(
                    step=step,
                    server_name=tool.server_name,
                    server_display_name=tool.server_display_name,
                    tool_name=tool.original_name,
                    arguments=validated_args,
                    status="completed",
                    duration_ms=result.get("duration_ms"),
                    summary=_summarize_output(output_text),
                ),
            )
        except (MCPToolExecutionError, ValueError) as exc:
            logger.warning("Tool execution handled gracefully (%s): %s", tool.original_name, exc)
            return (
                types.Part.from_function_response(
                    name=tool.gemini_name,
                    id=call_id,
                    response={"error": str(exc)},
                ),
                ToolActivityItem(
                    step=step,
                    server_name=tool.server_name,
                    server_display_name=tool.server_display_name,
                    tool_name=tool.original_name,
                    arguments=raw_args,
                    status="error",
                    error=str(exc),
                    summary=f"Tool failed: {exc}",
                ),
            )

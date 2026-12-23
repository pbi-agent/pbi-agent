"""OpenAI Responses HTTP provider.

Uses direct synchronous HTTP calls to OpenAI's Responses API. Conversation
history is managed server-side via ``previous_response_id``.
"""

from __future__ import annotations

import http as http
import json
import time
import urllib as urllib
from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING, Any

from pbi_agent import __version__
from pbi_agent.agent.system_prompt import get_system_prompt
from pbi_agent.agent.tool_runtime import execute_tool_calls as _execute_tool_calls
from pbi_agent.auth.models import OAuthSessionAuth as OAuthSessionAuth
from pbi_agent.auth.service import (
    build_runtime_request_auth as build_runtime_request_auth,
)
from pbi_agent.auth.service import (
    refresh_runtime_auth as refresh_runtime_auth,
)
from pbi_agent.config import Settings, effective_compact_threshold
from pbi_agent.display.protocol import DisplayProtocol
from pbi_agent.media import data_url_for_image, redact_inline_images
from pbi_agent.models.messages import (
    CompletedResponse,
    TokenUsage,
    UserTurnInput,
    WebSearchSource,
)
from pbi_agent.models.messages import (
    ToolCall as ToolCall,
)
from pbi_agent.providers import (
    openai_provider_errors as errors,
)
from pbi_agent.providers import (
    openai_provider_output as output,
)
from pbi_agent.providers import (
    retry as provider_retry,
)
from pbi_agent.providers.base import Provider
from pbi_agent.providers.chatgpt_codex_backend import (
    ChatGPTCodexBackend,
    ChatGPTCodexBackendProtocol,
    ResponsesRequestOptions,
)
from pbi_agent.providers.chatgpt_codex_transport import (
    ChatGPTCodexWebSocketError as ChatGPTCodexWebSocketError,
)
from pbi_agent.providers.protocols.base import restored_tool_result
from pbi_agent.providers.protocols.openai_responses import (
    response_history_item_for_input,
    responses_include,
    serialize_function_call_output,
)
from pbi_agent.providers.tool_execution import execute_provider_tool_calls
from pbi_agent.providers.wait_messages import waiting_message_for_input
from pbi_agent.session_store import MessageRecord
from pbi_agent.tools.availability import (
    default_excluded_tool_names,
    effective_excluded_tool_names,
)
from pbi_agent.tools.catalog import ToolCatalog
from pbi_agent.tools.types import ParentContextSnapshot, ToolResult
from pbi_agent.web.uploads import load_uploaded_image

if TYPE_CHECKING:
    from pbi_agent.hooks.runtime import HookRuntime
    from pbi_agent.observability import RunTracer

_REQUEST_TIMEOUT_SECS = 3600.0
_CHATGPT_WEBSOCKET_CONNECT_TIMEOUT_SECS = 15.0
_CHATGPT_WEBSOCKET_IDLE_TIMEOUT_SECS = 300.0
_CHATGPT_WEBSOCKET_REQUEST_TIMEOUT_SECS = _REQUEST_TIMEOUT_SECS
_RATE_LIMIT_MAX_RETRIES = provider_retry.MODEL_RATE_LIMIT_MAX_RETRIES
_CHATGPT_WEBSOCKET_RETRY_BACKOFF_BASE_SECS = 0.5
_CHATGPT_WEBSOCKET_RETRY_BACKOFF_MAX_SECS = 8.0

# Keep the original module-level helpers available to callers and transport hooks.
_HTTP_ERROR_TYPES = errors._HTTP_ERROR_TYPES
_HTTP_ERROR_MESSAGES = errors._HTTP_ERROR_MESSAGES
_RETRYABLE_RESPONSE_ERROR_CODES = errors._RETRYABLE_RESPONSE_ERROR_CODES
_ResponseFailedError = errors._ResponseFailedError
_ResponseIncompleteError = errors._ResponseIncompleteError
_raise_if_response_failed = errors.raise_if_response_failed
_response_error_object = errors._response_error_object
_nested_response_status = errors._nested_response_status
_response_incomplete_reason = errors._response_incomplete_reason
_format_response_failed_message = errors._format_response_failed_message
_read_error_body = errors.read_error_body
_normalize_http_error = errors.normalize_http_error
_request_id_from_headers = errors._request_id_from_headers
_format_error_message = errors.format_error_message
_usage_limit_message = errors.usage_limit_message
_should_retry_rate_limit = errors.should_retry_rate_limit
_should_retry_missing_previous_response = errors.should_retry_missing_previous_response
_extract_retry_after = errors.extract_retry_after
_duration_ms = errors.duration_ms
_sanitize_request_payload_for_observability = redact_inline_images
_trace_provider_call = errors.trace_provider_call
_trace_provider_request_start = errors.trace_provider_request_start
_trace_provider_retry = errors.trace_provider_retry
_extract_reasoning_summary_texts = output._extract_reasoning_summary_texts
_parse_function_call = output._parse_function_call
_parse_custom_tool_call = output._parse_custom_tool_call
_extract_web_search_sources = output._extract_web_search_sources
_extract_web_search_queries = output._extract_web_search_queries
_usage_value = output._usage_value
_response_model_name = output._response_model_name
_build_reasoning_display_items = output._build_reasoning_display_items
_reasoning_body_text = output._reasoning_body_text
_summary_body_text = output._summary_body_text
_normalize_sse_output_item = output.normalize_sse_output_item
_merge_sse_output_item = output.merge_sse_output_item
_merge_sse_indexed_list = output._merge_sse_indexed_list
_append_sse_message_delta = output.append_sse_message_delta
_append_sse_function_arguments_delta = output.append_sse_function_arguments_delta
_append_sse_custom_tool_input_delta = output.append_sse_custom_tool_input_delta
_append_sse_reasoning_summary_delta = output.append_sse_reasoning_summary_delta
_append_sse_reasoning_text_delta = output.append_sse_reasoning_text_delta
_get_or_create_sse_item = output._get_or_create_sse_item


class OpenAIProvider(Provider):
    """Provider backed by OpenAI's synchronous Responses HTTP API."""

    def __init__(
        self,
        settings: Settings,
        *,
        system_prompt: str | None = None,
        excluded_tools: set[str] | None = None,
        tool_catalog: ToolCatalog | None = None,
    ) -> None:
        self._settings = settings
        self._tool_catalog = tool_catalog or ToolCatalog.from_builtin_registry()
        self._excluded_tools = default_excluded_tool_names(excluded_tools)
        self._tools: list[dict[str, Any]] = []
        self._chatgpt_backend: ChatGPTCodexBackendProtocol = ChatGPTCodexBackend(
            responses_url=self._settings.responses_url
        )
        self.refresh_tools()
        self._instructions = system_prompt or get_system_prompt(
            settings=self._settings,
            excluded_tools=self._excluded_tools,
        )
        self._https_fallback = False
        self._previous_response_id: str | None = None
        self._branch_response_id: str | None = None
        self._restored_input_items: list[dict[str, Any]] = []
        self._turn_input_items: list[dict[str, Any]] = []

    @property
    def settings(self) -> Settings:
        return self._settings

    def set_previous_response_id(self, response_id: str | None) -> None:
        self._previous_response_id = response_id
        self._branch_response_id = response_id

    def get_conversation_checkpoint(self) -> str | None:
        return self._branch_response_id

    def connect(self) -> None:
        if self._settings.auth is None:
            raise ValueError(
                "Missing authentication. Configure an API key or ChatGPT account session."
            )

    def close(self) -> None:
        self._chatgpt_backend.close_websocket()

    def reset_conversation(self) -> None:
        self._https_fallback = False
        self._previous_response_id = None
        self._branch_response_id = None
        self._chatgpt_backend.reset()
        self._restored_input_items.clear()
        self._turn_input_items.clear()

    def set_system_prompt(self, system_prompt: str) -> None:
        self._instructions = system_prompt

    def refresh_tools(self) -> None:
        excluded_tools = effective_excluded_tool_names(
            self._settings, self._excluded_tools
        )
        base_tools = self._tool_catalog.get_openai_tool_definitions(
            excluded_names=excluded_tools
        )
        # The Responses API treats an omitted `strict` as strict mode, which
        # forces the model to emit every property, including optional ones.
        self._tools = [
            {**tool, "strict": False} if tool.get("type") == "function" else tool
            for tool in self._chatgpt_backend.serialize_tools(base_tools)
        ]

    def restore_messages(self, messages: list[MessageRecord]) -> None:
        self._restored_input_items = [
            _message_record_to_input_item(message)
            for message in messages
            if _message_record_can_restore(message)
        ]
        self._chatgpt_backend.restore_conversation(self._restored_input_items)

    def restore_history_items(self, items: list[dict[str, Any]]) -> None:
        self._restored_input_items = _history_items_to_input_items(items)
        self._chatgpt_backend.restore_conversation(self._restored_input_items)

    def request_turn(
        self,
        *,
        user_message: str | None = None,
        user_input: UserTurnInput | None = None,
        tool_result_items: list[dict[str, Any]] | None = None,
        steer_user_input: UserTurnInput | None = None,
        instructions: str | None = None,
        session_id: str | None = None,
        display: DisplayProtocol,
        session_usage: TokenUsage,
        turn_usage: TokenUsage,
        tracer: RunTracer | None = None,
    ) -> CompletedResponse:
        if user_input is None and user_message is not None:
            user_input = UserTurnInput(text=user_message)

        is_user_turn = user_input is not None
        if user_input is not None:
            input_items = [_build_user_input_item(user_input)]
            self._previous_response_id = None
            self._turn_input_items = list(input_items)
            self._https_fallback = False
            self._chatgpt_backend.start_turn(input_items)
        elif tool_result_items is not None:
            input_items = tool_result_items
            if steer_user_input is not None:
                input_items = [*input_items, _build_user_input_item(steer_user_input)]
        else:
            raise ValueError("Either user_input or tool_result_items is required")

        result = self._http_request(
            input_items=input_items,
            instructions=instructions or self._instructions,
            session_id=session_id,
            display=display,
            tracer=tracer,
            is_user_turn=is_user_turn,
        )
        self._record_exchange(input_items, result)
        if not result.has_tool_calls:
            # Only completed assistant responses are safe to branch from.
            self._branch_response_id = result.response_id
            self._record_completed_turn(result)
            self._turn_input_items.clear()
            self._chatgpt_backend.finish_turn()
        session_usage.add(result.usage)
        turn_usage.add(result.usage)
        display.session_usage(session_usage)

        reasoning_display_items = result.provider_data.get("reasoning_display_items")
        if isinstance(reasoning_display_items, list) and reasoning_display_items:
            for item in reasoning_display_items:
                if not isinstance(item, dict):
                    continue
                text = item.get("text")
                title = item.get("title")
                display.render_thinking(
                    text if isinstance(text, str) else None,
                    title=title if isinstance(title, str) else None,
                )
        elif result.reasoning_summary or result.reasoning_content:
            display.render_thinking(
                _reasoning_body_text(
                    result.reasoning_content,
                    result.reasoning_summary,
                ),
                title=result.reasoning_summary or None,
            )

        display_items = result.provider_data.get("display_items")
        if isinstance(display_items, list):
            for item in display_items:
                if not isinstance(item, dict):
                    continue
                item_type = item.get("type")
                if item_type == "message":
                    text = item.get("text")
                    if isinstance(text, str) and text:
                        display.render_markdown(text)
                elif item_type == "web_search_call":
                    _display_web_search_result(
                        display,
                        item.get("sources", []),
                        queries=item.get("queries", []),
                    )
        else:
            if result.assistant_messages:
                for message in result.assistant_messages:
                    display.render_markdown(message)
            elif result.text:
                display.render_markdown(result.text)

            if result.had_web_search_call or result.web_search_sources:
                _display_web_search_result(display, result.web_search_sources)

        return result

    def execute_tool_calls(
        self,
        response: CompletedResponse,
        *,
        max_workers: int,
        display: DisplayProtocol,
        session_usage: TokenUsage,
        turn_usage: TokenUsage,
        sub_agent_depth: int = 0,
        parent_context: ParentContextSnapshot | None = None,
        tracer: RunTracer | None = None,
        hook_runtime: HookRuntime | None = None,
    ) -> tuple[list[dict[str, Any]], bool]:
        if not response.function_calls:
            return [], False

        if self._chatgpt_backend.enabled and _has_sub_agent_call(response):
            # The continuation belongs to the socket we release for the child.
            # Preserve the replay buffer so the next request sends the full
            # active-turn transcript instead of trying the now-stale ID first.
            self.set_previous_response_id(None)
            self._chatgpt_backend.clear_live_loop_state()

        return execute_provider_tool_calls(
            response.function_calls,
            max_workers=max_workers,
            settings=self._settings,
            display=display,
            session_usage=session_usage,
            turn_usage=turn_usage,
            tool_catalog=self._tool_catalog,
            excluded_tools=self._excluded_tools,
            serialize_result=lambda result: self._tool_result_items_for_response(
                response,
                [result],
            )[0],
            sub_agent_depth=sub_agent_depth,
            parent_context=parent_context,
            tracer=tracer,
            hook_runtime=hook_runtime,
            tool_availability_overridden=getattr(
                self, "_tool_availability_overridden", False
            ),
            workspace_root=getattr(self, "_workspace_root", None),
            workspace_directory_key=getattr(self, "_workspace_directory_key", None),
            execute_calls=_execute_tool_calls,
        )

    def _http_request(
        self,
        *,
        input_items: list[dict[str, Any]],
        instructions: str,
        session_id: str | None,
        display: DisplayProtocol,
        tracer: RunTracer | None = None,
        is_user_turn: bool = False,
    ) -> CompletedResponse:
        display.wait_start(waiting_message_for_input(input_items))
        include_previous_response_id = not is_user_turn

        request_body = self._build_request_body(
            input_items=input_items,
            instructions=instructions,
            session_id=session_id,
            include_previous_response_id=include_previous_response_id,
        )
        if self._chatgpt_backend.enabled and not self._https_fallback:
            result = self._websocket_request(
                input_items=input_items,
                instructions=instructions,
                session_id=session_id,
                display=display,
                tracer=tracer,
                is_user_turn=is_user_turn,
                request_body=request_body,
            )
            if result is not None:
                return result
            self._https_fallback = True
            display.wait_start("WebSocket unavailable. Using HTTPS for this turn...")
            request_body = (
                self._rebuild_chatgpt_websocket_request_without_previous_response(
                    input_items=input_items,
                    instructions=instructions,
                    session_id=session_id,
                )
            )

        from pbi_agent.providers.openai_provider_transport import send_http

        return send_http(
            self,
            input_items=input_items,
            instructions=instructions,
            session_id=session_id,
            display=display,
            tracer=tracer,
            is_user_turn=is_user_turn,
            request_body=request_body,
        )

    def _rebuild_chatgpt_websocket_request_without_previous_response(
        self,
        *,
        input_items: list[dict[str, Any]],
        instructions: str,
        session_id: str | None,
    ) -> dict[str, Any]:
        self._previous_response_id = None
        self._branch_response_id = None
        self._chatgpt_backend.clear_live_loop_state()
        return self._build_request_body(
            input_items=input_items,
            instructions=instructions,
            session_id=session_id,
            include_previous_response_id=False,
        )

    def _websocket_request(
        self,
        *,
        input_items: list[dict[str, Any]],
        instructions: str,
        session_id: str | None,
        display: DisplayProtocol,
        tracer: RunTracer | None = None,
        is_user_turn: bool = False,
        request_body: dict[str, Any] | None = None,
    ) -> CompletedResponse | None:
        include_previous_response_id = not is_user_turn
        request_body = request_body or self._build_request_body(
            input_items=input_items,
            instructions=instructions,
            session_id=session_id,
            include_previous_response_id=include_previous_response_id,
        )

        from pbi_agent.providers.openai_provider_transport import send_websocket

        return send_websocket(
            self,
            sleep_backoff=_sleep_websocket_retry_backoff,
            input_items=input_items,
            instructions=instructions,
            session_id=session_id,
            display=display,
            tracer=tracer,
            is_user_turn=is_user_turn,
            request_body=request_body,
        )

    def _build_request_body(
        self,
        *,
        input_items: list[dict[str, Any]],
        instructions: str | None,
        session_id: str | None = None,
        include_previous_response_id: bool = True,
    ) -> dict[str, Any]:
        request_options = self._responses_request_options()
        input_payload = self._build_input_payload(input_items)
        body: dict[str, Any] = {
            "model": self._settings.model,
            "input": input_payload,
            "tools": self._tools,
            "parallel_tool_calls": True,
            "store": request_options.store,
            "stream": request_options.stream,
            "include": responses_include(request_options.include),
            "reasoning": {
                "effort": self._settings.reasoning_effort,
            },
        }
        if not self._chatgpt_backend.enabled:
            body["reasoning"]["summary"] = "auto"
        if self._settings.provider == "openai" and self._settings.reasoning_mode:
            body["reasoning"]["mode"] = self._settings.reasoning_mode
        if request_options.verbosity is not None:
            body["text"] = {"verbosity": request_options.verbosity}
        if not self._tools:
            # Tool-less calls (prompt enhancement, compaction) send no tool fields.
            body.pop("tools")
            body.pop("parallel_tool_calls")
        elif request_options.tool_choice is not None:
            body["tool_choice"] = request_options.tool_choice
        if request_options.use_session_prompt_cache_key and session_id:
            body["prompt_cache_key"] = session_id
        if request_options.include_max_output_tokens:
            body["max_output_tokens"] = self._settings.max_tokens
        if request_options.include_prompt_cache_retention:
            body["prompt_cache_retention"] = "24h"
        if request_options.include_context_management:
            body["context_management"] = [
                {
                    "type": "compaction",
                    "compact_threshold": effective_compact_threshold(self._settings),
                }
            ]
        if (
            include_previous_response_id
            and self._previous_response_id
            and self._supports_previous_response_id()
        ):
            body["previous_response_id"] = self._previous_response_id
        if instructions:
            if not request_options.instructions_as_developer_input:
                body["instructions"] = instructions
            elif "previous_response_id" not in body:
                # A chained request already carries the developer item from the
                # first request of the chain; only full payloads need it.
                body["input"] = [
                    {"role": "developer", "content": instructions},
                    *input_payload,
                ]
        if self._settings.service_tier:
            body["service_tier"] = self._settings.service_tier
        return body

    def _build_input_payload(
        self,
        input_items: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        input_payload = self._chatgpt_backend.build_input_payload(
            input_items=input_items,
            live_followup=bool(self._previous_response_id),
        )
        if (
            self._restored_input_items
            and not self._previous_response_id
            and not self._chatgpt_backend.enabled
        ):
            return [*self._restored_input_items, *input_payload]
        return input_payload

    def _supports_previous_response_id(self) -> bool:
        return True

    def _record_exchange(
        self,
        input_items: list[dict[str, Any]],
        response: CompletedResponse,
    ) -> None:
        # Stateless ChatGPT HTTPS requests replay all exchanges, never WS deltas.
        self._previous_response_id = (
            None if self._https_fallback else response.response_id
        )
        self._chatgpt_backend.record_exchange(input_items, response)

    def _responses_request_options(self) -> ResponsesRequestOptions:
        return self._chatgpt_backend.request_options()

    def _record_completed_turn(self, response: CompletedResponse) -> None:
        if self._chatgpt_backend.enabled:
            return
        turn_input_items = self._turn_input_items
        if not turn_input_items:
            return
        self._restored_input_items.extend(
            _clone_input_item(item) for item in turn_input_items
        )
        assistant_text = response.text or "".join(response.assistant_messages)
        if assistant_text:
            self._restored_input_items.append(
                {"role": "assistant", "content": assistant_text}
            )

    def _tool_result_items_for_response(
        self,
        response: CompletedResponse,
        results: list[ToolResult],
    ) -> list[dict[str, Any]]:
        return self._chatgpt_backend.tool_result_items_for_response(response, results)

    def _request_headers(
        self,
        *,
        request_auth: Any,
        session_id: str | None,
        input_items: list[dict[str, Any]],
    ) -> dict[str, str]:
        del input_items
        headers = {
            "Accept": "text/event-stream",
            "Content-Type": "application/json",
            "User-Agent": f"pbi-agent/{__version__}",
            **request_auth.headers,
        }
        self._chatgpt_backend.apply_headers(headers, session_id=session_id)
        return headers

    def _parse_http_stream(
        self, events: Iterable[dict[str, Any]], on_text: Callable[[str], None]
    ) -> dict[str, Any]:
        return parse_responses_stream(events, on_text)

    def _parse_response(self, response_json: dict[str, Any]) -> CompletedResponse:
        return output.parse_response(response_json)


def _build_user_input_item(user_input: UserTurnInput) -> dict[str, Any]:
    if not user_input.images:
        return {"role": "user", "content": user_input.text}

    content: list[dict[str, Any]] = []
    if user_input.text:
        content.append({"type": "input_text", "text": user_input.text})
    for image in user_input.images:
        content.append(
            {
                "type": "input_image",
                "image_url": data_url_for_image(image),
                "detail": "original",
            }
        )
    return {"role": "user", "content": content}


def _has_sub_agent_call(response: CompletedResponse) -> bool:
    return any(call.name == "sub_agent" for call in response.function_calls)


def _message_record_can_restore(message: MessageRecord) -> bool:
    if message.role not in {"user", "assistant"}:
        return False
    return bool(message.content or message.image_attachments)


def _message_record_to_input_item(message: MessageRecord) -> dict[str, Any]:
    if message.role == "user" and message.image_attachments:
        return _build_user_input_item(
            UserTurnInput(
                text=message.content,
                images=[
                    load_uploaded_image(attachment.upload_id)
                    for attachment in message.image_attachments
                ],
            )
        )
    return {"role": message.role, "content": message.content}


def _history_items_to_input_items(
    items: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    restored_items: list[dict[str, Any]] = []
    for item in items:
        # Written by the model before its tool calls.
        if text := item.get("text"):
            restored_items.append({"role": "assistant", "content": text})
        if item.get("type") == "tool_call_group":
            child_items = item.get("calls", [])
        elif item.get("type") == "tool_result_group":
            child_items = item.get("results", [])
        else:
            child_items = None

        if child_items is not None:
            for child in child_items:
                if (
                    isinstance(child, dict)
                    and (restored := _history_item_to_input_item(child)) is not None
                ):
                    restored_items.append(restored)
            continue
        if (restored := _history_item_to_input_item(item)) is not None:
            restored_items.append(restored)
    return restored_items


def _history_item_to_input_item(item: dict[str, Any]) -> dict[str, Any] | None:
    item_type = item.get("type")
    if item_type == "provider_input_item":
        raw_item = item.get("item")
        if item.get("format") == "openai_responses" and isinstance(raw_item, dict):
            return _response_history_item_for_input(raw_item)
        return None
    if item_type == "message":
        message = item.get("message")
        if isinstance(message, MessageRecord) and _message_record_can_restore(message):
            return _message_record_to_input_item(message)
        return None
    if item_type == "tool_call":
        call_id = str(item.get("call_id") or "")
        name = str(item.get("name") or "")
        if not call_id or not name:
            return None
        arguments = item.get("arguments")
        if item.get("kind") == "custom":
            return {
                "type": "custom_tool_call",
                "call_id": call_id,
                "name": name,
                "input": arguments
                if isinstance(arguments, str)
                else json.dumps(arguments),
            }
        return {
            "type": "function_call",
            "call_id": call_id,
            "name": name,
            "arguments": (
                arguments if isinstance(arguments, str) else json.dumps(arguments or {})
            ),
        }
    if item_type == "tool_result":
        call_id = str(item.get("call_id") or "")
        if not call_id:
            return None
        restored = serialize_function_call_output(restored_tool_result(item))
        if item.get("kind") == "custom":
            restored["type"] = "custom_tool_call_output"
        return restored
    return None


def parse_responses_stream(
    events: Iterable[dict[str, Any]], on_text: Callable[[str], None]
) -> dict[str, Any]:
    try:
        return _parse_stream_events(events, on_text=on_text)
    except _ResponseIncompleteError as exc:
        response = exc.payload.get("response")
        return {
            **(response if isinstance(response, dict) else exc.payload),
            "status": "incomplete",
            "incomplete_details": {"reason": exc.reason},
        }


def _finish_stream_item(
    payload: dict[str, Any],
    output_items: dict[int, dict[str, Any]],
    item_indexes: dict[str, int],
) -> None:
    output_index = payload.get("output_index")
    item = payload.get("item")
    if isinstance(output_index, int) and isinstance(item, dict):
        normalized_item = _normalize_sse_output_item(item)
        item_id = normalized_item.get("id")
        existing_index = item_indexes.get(item_id) if isinstance(item_id, str) else None
        merge_index = existing_index if existing_index is not None else output_index
        existing_item = output_items.get(merge_index)
        if existing_item is not None:
            merged_item = _merge_sse_output_item(existing_item, normalized_item)
        else:
            merged_item = normalized_item
        if merge_index != output_index:
            output_items.pop(merge_index, None)
        output_items[output_index] = merged_item
        item_id = output_items[output_index].get("id")
        if isinstance(item_id, str):
            item_indexes[item_id] = output_index


def _append_stream_delta(
    payload: dict[str, Any],
    output_items: dict[int, dict[str, Any]],
    item_indexes: dict[str, int],
) -> None:
    event_type = payload.get("type")
    item_id = payload.get("item_id")
    if event_type == "response.custom_tool_call_input.delta":
        item_id = item_id or payload.get("call_id")
    delta = payload.get("delta")
    if not isinstance(item_id, str) or not isinstance(delta, str):
        return
    if event_type == "response.function_call_arguments.delta":
        _append_sse_function_arguments_delta(output_items, item_indexes, item_id, delta)
    elif event_type == "response.custom_tool_call_input.delta":
        _append_sse_custom_tool_input_delta(output_items, item_indexes, item_id, delta)
    elif event_type == "response.reasoning_summary_text.delta":
        summary_index = payload.get("summary_index", 0)
        if isinstance(summary_index, int):
            _append_sse_reasoning_summary_delta(
                output_items, item_indexes, item_id, summary_index, delta
            )
    elif event_type == "response.reasoning_text.delta":
        content_index = payload.get("content_index", 0)
        if isinstance(content_index, int):
            _append_sse_reasoning_text_delta(
                output_items, item_indexes, item_id, content_index, delta
            )


def _parse_stream_events(
    events: Iterable[dict[str, Any]], *, on_text: Callable[[str], None] | None = None
) -> dict[str, Any]:
    last_response: dict[str, Any] | None = None
    last_error: dict[str, Any] | None = None
    response_meta: dict[str, Any] = {}
    output_items: dict[int, dict[str, Any]] = {}
    item_indexes: dict[str, int] = {}
    current_text_item_id: str | None = None

    for payload in events:
        event_type = payload.get("type")
        if event_type == "response.created":
            response = payload.get("response")
            if isinstance(response, dict):
                response_meta.update(response)
        elif event_type == "response.output_item.added":
            output_index = payload.get("output_index")
            item = payload.get("item")
            if isinstance(output_index, int) and isinstance(item, dict):
                normalized_item = _normalize_sse_output_item(item)
                output_items[output_index] = normalized_item
                item_id = normalized_item.get("id")
                if isinstance(item_id, str):
                    item_indexes[item_id] = output_index
                    if normalized_item.get("type") == "message":
                        current_text_item_id = item_id
        elif event_type == "response.output_item.done":
            _finish_stream_item(payload, output_items, item_indexes)
        elif event_type == "response.output_text.delta":
            item_id = payload.get("item_id") or current_text_item_id
            delta = payload.get("delta")
            if on_text and isinstance(delta, str) and delta:
                on_text(delta)
            if isinstance(item_id, str) and isinstance(delta, str):
                current_text_item_id = item_id
                _append_sse_message_delta(output_items, item_indexes, item_id, delta)
        else:
            _append_stream_delta(payload, output_items, item_indexes)
        if event_type == "response.completed":
            response = payload.get("response")
            if isinstance(response, dict):
                last_response = response
                break
        elif event_type == "response.incomplete":
            response = payload.get("response")
            payload_for_error = response if isinstance(response, dict) else payload
            raise _ResponseIncompleteError(
                reason=_response_incomplete_reason(payload_for_error),
                payload=payload,
            )
        elif event_type == "response.failed":
            last_error = payload
            break
        elif event_type == "error":
            return {"error": payload.get("error") or payload}

    if last_response is not None:
        merged_response = dict(response_meta)
        merged_response.update(last_response)
        ordered_output = [
            output_items[index]
            for index in sorted(output_items)
            if isinstance(output_items[index], dict)
        ]
        if ordered_output and not merged_response.get("output"):
            merged_response["output"] = ordered_output
        return merged_response
    if last_error is not None:
        return last_error
    raise ConnectionError("Stream ended without a response.completed event")


def _display_web_search_result(
    display: DisplayProtocol,
    sources: list[WebSearchSource] | list[dict[str, Any]],
    *,
    queries: list[str] | None = None,
) -> None:
    normalized_sources = [
        source
        if isinstance(source, dict)
        else {"title": source.title, "url": source.url, "snippet": source.snippet}
        for source in sources
    ]
    display.function_start(1)
    display.function_result(
        name="web_search",
        success=True,
        call_id="",
        arguments={
            "queries": list(queries or []),
            "sources": normalized_sources,
        },
    )
    display.tool_group_end()


def _clone_input_item(item: dict[str, Any]) -> dict[str, Any]:
    return json.loads(json.dumps(item))


def _response_history_item_for_input(item: dict[str, Any]) -> dict[str, Any]:
    return response_history_item_for_input(item)


def _sleep_websocket_retry_backoff(attempt: int) -> None:
    wait_seconds = min(
        _CHATGPT_WEBSOCKET_RETRY_BACKOFF_BASE_SECS * (2**attempt),
        _CHATGPT_WEBSOCKET_RETRY_BACKOFF_MAX_SECS,
    )
    time.sleep(wait_seconds)

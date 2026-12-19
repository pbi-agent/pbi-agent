"""OpenAI Responses HTTP provider.

Uses direct synchronous HTTP calls to OpenAI's Responses API. Conversation
history is managed server-side via ``previous_response_id``.
"""

from __future__ import annotations

import http.client
import json
import time
import urllib.error
import urllib.request
from typing import TYPE_CHECKING, Any

from pbi_agent import __version__
from pbi_agent.agent.system_prompt import get_system_prompt
from pbi_agent.agent.tool_runtime import execute_tool_calls as _execute_tool_calls
from pbi_agent.auth.models import OAuthSessionAuth
from pbi_agent.auth.service import build_runtime_request_auth, refresh_runtime_auth
from pbi_agent.config import Settings, effective_compact_threshold
from pbi_agent.display.protocol import DisplayProtocol
from pbi_agent.media import data_url_for_image
from pbi_agent.models.messages import (
    CompletedResponse,
    TokenUsage,
    ToolCall,
    UserTurnInput,
    WebSearchSource,
)
from pbi_agent.providers import retry as provider_retry
from pbi_agent.providers.base import Provider
from pbi_agent.providers.chatgpt_codex_backend import (
    ChatGPTCodexBackend,
    ChatGPTCodexBackendProtocol,
    ResponsesRequestOptions,
)
from pbi_agent.providers.chatgpt_codex_transport import ChatGPTCodexWebSocketError
from pbi_agent.providers.protocols.openai_responses import (
    response_history_item_for_input,
    responses_include,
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
_CHATGPT_WEBSOCKET_RETRY_BACKOFF_BASE_SECS = 0.5
_CHATGPT_WEBSOCKET_RETRY_BACKOFF_MAX_SECS = 8.0
_RATE_LIMIT_MAX_RETRIES = provider_retry.MODEL_RATE_LIMIT_MAX_RETRIES
_HTTP_ERROR_TYPES = {
    429: "rate_limit_error",
    500: "server_error",
    503: "server_error",
}
_HTTP_ERROR_MESSAGES = {
    429: "Rate limit reached.",
    500: "The server had an error while processing your request.",
    503: "The engine is currently overloaded, please try again later.",
}
_RETRYABLE_RESPONSE_ERROR_CODES = provider_retry.RETRYABLE_SEMANTIC_ERROR_CODES


class _ResponseFailedError(RuntimeError):
    def __init__(self, *, code: str, message: str, payload: dict[str, Any]) -> None:
        self.code = code
        self.payload = payload
        super().__init__(_format_response_failed_message(code, message))

    @property
    def retryable(self) -> bool:
        return self.code.strip().lower() in _RETRYABLE_RESPONSE_ERROR_CODES


class _ResponseIncompleteError(RuntimeError):
    def __init__(self, *, reason: str, payload: dict[str, Any]) -> None:
        self.reason = reason
        self.payload = payload
        super().__init__(f"Incomplete response returned, reason: {reason}")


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
        self._previous_response_id = result.response_id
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
        if self._chatgpt_backend.enabled:
            return self._websocket_request(
                input_items=input_items,
                instructions=instructions,
                session_id=session_id,
                display=display,
                tracer=tracer,
                is_user_turn=is_user_turn,
                request_body=request_body,
            )
        request_data = json.dumps(request_body).encode("utf-8")

        max_retries = self._settings.max_retries
        rate_limit_max_retries = max(max_retries, _RATE_LIMIT_MAX_RETRIES)
        retry_notice_max_retries = max_retries
        last_error: Exception | None = None
        last_error_message: str | None = None
        retried_missing_previous_response = False
        retried_unauthorized_refresh = False

        for attempt in range(rate_limit_max_retries + 1):
            if attempt > 0:
                display.retry_notice(attempt, retry_notice_max_retries)

            req_start = time.perf_counter()
            request_auth = build_runtime_request_auth(
                provider_kind=self._settings.provider,
                request_url=self._settings.responses_url,
                auth=self._settings.auth,
            )
            headers = self._request_headers(
                request_auth=request_auth,
                session_id=session_id,
                input_items=input_items,
            )
            try:
                req = urllib.request.Request(
                    request_auth.request_url,
                    data=request_data,
                    headers=headers,
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=_REQUEST_TIMEOUT_SECS) as resp:
                    raw_body = resp.read().decode("utf-8")
                    self._chatgpt_backend.capture_response_headers(resp)
                    response_json = self._decode_response_body(
                        raw_body,
                        streamed=bool(request_body.get("stream")),
                    )

                try:
                    _raise_if_response_failed(response_json)
                except _ResponseIncompleteError as exc:
                    last_error = exc
                    last_error_message = str(exc)
                    _trace_provider_call(
                        tracer=tracer,
                        provider=self._settings.provider,
                        model=self._settings.model,
                        url=request_auth.request_url,
                        request_config=self._settings.redacted(),
                        request_payload=_sanitize_request_payload_for_observability(
                            request_body
                        ),
                        response_payload=response_json,
                        duration_ms=_duration_ms(req_start),
                        status_code=200,
                        success=False,
                        error_message=str(exc),
                        metadata={
                            "attempt": attempt + 1,
                            "semantic_error": True,
                            "incomplete": True,
                        },
                    )
                    if attempt < max_retries:
                        _trace_provider_retry(
                            tracer=tracer,
                            provider=self._settings.provider,
                            model=self._settings.model,
                            url=request_auth.request_url,
                            request_config=self._settings.redacted(),
                            request_payload=_sanitize_request_payload_for_observability(
                                request_body
                            ),
                            status_code=200,
                            error_message=str(exc),
                            attempt=attempt + 1,
                            max_retries=max_retries,
                            metadata={
                                "semantic_error": True,
                                "incomplete": True,
                                "retryable": True,
                            },
                        )
                        retry_notice_max_retries = max_retries
                        continue
                    display.wait_stop()
                    raise RuntimeError(str(exc)) from exc
                except _ResponseFailedError as exc:
                    last_error = exc
                    last_error_message = str(exc)
                    _trace_provider_call(
                        tracer=tracer,
                        provider=self._settings.provider,
                        model=self._settings.model,
                        url=request_auth.request_url,
                        request_config=self._settings.redacted(),
                        request_payload=_sanitize_request_payload_for_observability(
                            request_body
                        ),
                        response_payload=response_json,
                        duration_ms=_duration_ms(req_start),
                        status_code=200,
                        success=False,
                        error_message=str(exc),
                        metadata={
                            "attempt": attempt + 1,
                            "semantic_error": True,
                        },
                    )
                    if exc.retryable and attempt < max_retries:
                        _trace_provider_retry(
                            tracer=tracer,
                            provider=self._settings.provider,
                            model=self._settings.model,
                            url=request_auth.request_url,
                            request_config=self._settings.redacted(),
                            request_payload=_sanitize_request_payload_for_observability(
                                request_body
                            ),
                            status_code=200,
                            error_message=str(exc),
                            attempt=attempt + 1,
                            max_retries=max_retries,
                            metadata={
                                "semantic_error": True,
                                "retryable": True,
                            },
                        )
                        retry_notice_max_retries = max_retries
                        continue
                    if attempt < max_retries:
                        _trace_provider_retry(
                            tracer=tracer,
                            provider=self._settings.provider,
                            model=self._settings.model,
                            url=request_auth.request_url,
                            request_config=self._settings.redacted(),
                            request_payload=_sanitize_request_payload_for_observability(
                                request_body
                            ),
                            status_code=200,
                            error_message=str(exc),
                            attempt=attempt + 1,
                            max_retries=max_retries,
                            metadata={
                                "semantic_error": True,
                                "retryable": True,
                            },
                        )
                        if self._previous_response_id and not is_user_turn:
                            request_body = self._rebuild_chatgpt_websocket_request_without_previous_response(
                                input_items=input_items,
                                instructions=instructions,
                                session_id=session_id,
                            )
                        retry_notice_max_retries = max_retries
                        continue
                    display.wait_stop()
                    raise RuntimeError(str(exc)) from exc
                result = self._parse_response(response_json)
                _trace_provider_call(
                    tracer=tracer,
                    provider=self._settings.provider,
                    model=self._settings.model,
                    url=request_auth.request_url,
                    request_config=self._settings.redacted(),
                    request_payload=_sanitize_request_payload_for_observability(
                        request_body
                    ),
                    response_payload=response_json,
                    duration_ms=_duration_ms(req_start),
                    usage=result.usage,
                    status_code=200,
                    success=True,
                    metadata={"attempt": attempt + 1},
                )
                display.wait_stop()
                return result
            except urllib.error.HTTPError as exc:
                error_body = _read_error_body(exc)
                error_payload = _normalize_http_error(exc, error_body)
                _trace_provider_call(
                    tracer=tracer,
                    provider=self._settings.provider,
                    model=self._settings.model,
                    url=request_auth.request_url,
                    request_config=self._settings.redacted(),
                    request_payload=_sanitize_request_payload_for_observability(
                        request_body
                    ),
                    response_payload=error_payload or {"body": error_body},
                    duration_ms=_duration_ms(req_start),
                    status_code=exc.code,
                    success=False,
                    error_message=_format_error_message(
                        "OpenAI Responses API error",
                        error_payload,
                    ),
                    metadata={"attempt": attempt + 1},
                )

                if (
                    exc.code == 401
                    and not retried_unauthorized_refresh
                    and isinstance(self._settings.auth, OAuthSessionAuth)
                    and self._settings.auth.refresh_token
                ):
                    self._settings.auth = refresh_runtime_auth(
                        provider_kind=self._settings.provider,
                        auth=self._settings.auth,
                    )
                    retried_unauthorized_refresh = True
                    continue

                # Rate limiting
                if exc.code == 429:
                    if message := _usage_limit_message(error_payload):
                        display.wait_stop()
                        raise provider_retry.UsageLimitReached(message) from None
                    if not _should_retry_rate_limit(error_payload):
                        display.wait_stop()
                        raise RuntimeError(
                            _format_error_message(
                                "OpenAI Responses API error",
                                error_payload,
                            )
                        ) from exc
                    if attempt >= rate_limit_max_retries:
                        display.wait_stop()
                        raise RuntimeError(
                            _format_error_message(
                                "OpenAI rate limit exceeded after "
                                f"{rate_limit_max_retries + 1} attempts",
                                error_payload,
                            )
                        ) from exc
                    wait = _extract_retry_after(exc, attempt)
                    retry_notice_max_retries = rate_limit_max_retries
                    display.rate_limit_notice(
                        wait_seconds=wait,
                        attempt=attempt + 1,
                        max_retries=rate_limit_max_retries,
                    )
                    _trace_provider_retry(
                        tracer=tracer,
                        provider=self._settings.provider,
                        model=self._settings.model,
                        url=request_auth.request_url,
                        request_config=self._settings.redacted(),
                        request_payload=_sanitize_request_payload_for_observability(
                            request_body
                        ),
                        status_code=exc.code,
                        error_message=_format_error_message(
                            "OpenAI Responses API error",
                            error_payload,
                        ),
                        attempt=attempt + 1,
                        max_retries=rate_limit_max_retries,
                        metadata={"retryable": True},
                    )
                    time.sleep(wait)
                    continue

                # Overloaded (503/529)
                if provider_retry.is_overload_http_status(exc.code):
                    if attempt >= max_retries:
                        display.wait_stop()
                        raise RuntimeError(
                            _format_error_message(
                                f"OpenAI API overloaded after {max_retries + 1} attempts",
                                error_payload,
                            )
                        ) from exc
                    wait = _extract_retry_after(exc, attempt)
                    retry_notice_max_retries = max_retries
                    display.overload_notice(
                        wait_seconds=wait,
                        attempt=attempt + 1,
                        max_retries=max_retries,
                    )
                    _trace_provider_retry(
                        tracer=tracer,
                        provider=self._settings.provider,
                        model=self._settings.model,
                        url=request_auth.request_url,
                        request_config=self._settings.redacted(),
                        request_payload=_sanitize_request_payload_for_observability(
                            request_body
                        ),
                        status_code=exc.code,
                        error_message=_format_error_message(
                            "OpenAI Responses API error",
                            error_payload,
                        ),
                        attempt=attempt + 1,
                        max_retries=max_retries,
                        metadata={"retryable": True, "overloaded": True},
                    )
                    time.sleep(wait)
                    continue

                # Server errors -- retry shared transient statuses
                if provider_retry.is_retryable_http_status(exc.code):
                    last_error = exc
                    last_error_message = _format_error_message(
                        "OpenAI Responses API error",
                        error_payload,
                    )
                    if attempt >= max_retries:
                        break
                    retry_notice_max_retries = max_retries
                    _trace_provider_retry(
                        tracer=tracer,
                        provider=self._settings.provider,
                        model=self._settings.model,
                        url=request_auth.request_url,
                        request_config=self._settings.redacted(),
                        request_payload=_sanitize_request_payload_for_observability(
                            request_body
                        ),
                        status_code=exc.code,
                        error_message=last_error_message,
                        attempt=attempt + 1,
                        max_retries=max_retries,
                        metadata={"retryable": True},
                    )
                    continue

                # Client errors (4xx) -- don't retry
                if (
                    not retried_missing_previous_response
                    and self._previous_response_id
                    and self._restored_input_items
                    and _should_retry_missing_previous_response(error_payload)
                ):
                    self._previous_response_id = None
                    self._branch_response_id = None
                    retry_input_items = (
                        [*self._restored_input_items, *self._turn_input_items]
                        if self._turn_input_items
                        else input_items
                    )
                    request_body = self._build_request_body(
                        input_items=retry_input_items,
                        instructions=instructions,
                        session_id=session_id,
                        include_previous_response_id=include_previous_response_id,
                    )
                    request_data = json.dumps(request_body).encode("utf-8")
                    retried_missing_previous_response = True
                    continue
                display.wait_stop()
                raise RuntimeError(
                    _format_error_message("OpenAI Responses API error", error_payload)
                ) from exc
            except (http.client.IncompleteRead, TimeoutError, ConnectionError) as exc:
                last_error = exc
                _trace_provider_call(
                    tracer=tracer,
                    provider=self._settings.provider,
                    model=self._settings.model,
                    url=request_auth.request_url,
                    request_config=self._settings.redacted(),
                    request_payload=_sanitize_request_payload_for_observability(
                        request_body
                    ),
                    response_payload={"error": str(exc)},
                    duration_ms=_duration_ms(req_start),
                    success=False,
                    error_message=str(exc),
                    metadata={"attempt": attempt + 1},
                )
                if attempt >= max_retries:
                    break
                retry_notice_max_retries = max_retries
                _trace_provider_retry(
                    tracer=tracer,
                    provider=self._settings.provider,
                    model=self._settings.model,
                    url=request_auth.request_url,
                    request_config=self._settings.redacted(),
                    request_payload=_sanitize_request_payload_for_observability(
                        request_body
                    ),
                    status_code=None,
                    error_message=str(exc),
                    attempt=attempt + 1,
                    max_retries=max_retries,
                    metadata={"retryable": True},
                )
                continue
            except urllib.error.URLError as exc:
                last_error = exc
                _trace_provider_call(
                    tracer=tracer,
                    provider=self._settings.provider,
                    model=self._settings.model,
                    url=request_auth.request_url,
                    request_config=self._settings.redacted(),
                    request_payload=_sanitize_request_payload_for_observability(
                        request_body
                    ),
                    response_payload={"error": str(exc)},
                    duration_ms=_duration_ms(req_start),
                    success=False,
                    error_message=str(exc),
                    metadata={"attempt": attempt + 1},
                )
                if attempt >= max_retries:
                    break
                retry_notice_max_retries = max_retries
                _trace_provider_retry(
                    tracer=tracer,
                    provider=self._settings.provider,
                    model=self._settings.model,
                    url=request_auth.request_url,
                    request_config=self._settings.redacted(),
                    request_payload=_sanitize_request_payload_for_observability(
                        request_body
                    ),
                    status_code=None,
                    error_message=str(exc),
                    attempt=attempt + 1,
                    max_retries=max_retries,
                    metadata={"retryable": True},
                )
                continue

        display.wait_stop()
        if last_error is not None:
            raise RuntimeError(
                last_error_message
                or f"OpenAI request failed after {max_retries + 1} attempts: {last_error}"
            ) from last_error
        raise RuntimeError("OpenAI request failed after retries.")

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
    ) -> CompletedResponse:
        include_previous_response_id = not is_user_turn
        request_body = request_body or self._build_request_body(
            input_items=input_items,
            instructions=instructions,
            session_id=session_id,
            include_previous_response_id=include_previous_response_id,
        )
        max_retries = self._settings.max_retries
        rate_limit_max_retries = max(max_retries, _RATE_LIMIT_MAX_RETRIES)
        retry_notice_max_retries = max_retries
        retried_unauthorized_refresh = False
        retried_missing_previous_response = False
        last_error: Exception | None = None
        last_error_message: str | None = None

        for attempt in range(rate_limit_max_retries + 1):
            if attempt > 0:
                display.retry_notice(attempt, retry_notice_max_retries)
            req_start = time.perf_counter()
            request_auth = build_runtime_request_auth(
                provider_kind=self._settings.provider,
                request_url=self._chatgpt_backend.websocket_url,
                auth=self._settings.auth,
            )
            headers = self._request_headers(
                request_auth=request_auth,
                session_id=session_id,
                input_items=input_items,
            )
            try:
                sanitized_request_payload = _sanitize_request_payload_for_observability(
                    request_body
                )
                _trace_provider_request_start(
                    tracer=tracer,
                    provider=self._settings.provider,
                    model=self._settings.model,
                    url=request_auth.request_url,
                    request_config=self._settings.redacted(),
                    request_payload=sanitized_request_payload,
                    metadata={
                        "attempt": attempt + 1,
                        "transport": "websocket",
                        "status": "started",
                        "connect_timeout_secs": _CHATGPT_WEBSOCKET_CONNECT_TIMEOUT_SECS,
                        "idle_timeout_secs": _CHATGPT_WEBSOCKET_IDLE_TIMEOUT_SECS,
                        "request_timeout_secs": _CHATGPT_WEBSOCKET_REQUEST_TIMEOUT_SECS,
                    },
                )
                events = self._chatgpt_backend.send_websocket_request(
                    request_body=request_body,
                    headers=headers,
                    connect_timeout=_CHATGPT_WEBSOCKET_CONNECT_TIMEOUT_SECS,
                    idle_timeout=_CHATGPT_WEBSOCKET_IDLE_TIMEOUT_SECS,
                    request_timeout=_CHATGPT_WEBSOCKET_REQUEST_TIMEOUT_SECS,
                )
                try:
                    response_json = _parse_stream_events(events)
                except _ResponseIncompleteError as exc:
                    last_error = exc
                    last_error_message = str(exc)
                    error_payload = exc.payload
                    _trace_provider_call(
                        tracer=tracer,
                        provider=self._settings.provider,
                        model=self._settings.model,
                        url=request_auth.request_url,
                        request_config=self._settings.redacted(),
                        request_payload=_sanitize_request_payload_for_observability(
                            request_body
                        ),
                        response_payload=error_payload,
                        duration_ms=_duration_ms(req_start),
                        status_code=200,
                        success=False,
                        error_message=str(exc),
                        metadata={
                            "attempt": attempt + 1,
                            "semantic_error": True,
                            "transport": "websocket",
                            "incomplete": True,
                        },
                    )
                    if attempt < max_retries:
                        if self._previous_response_id and not is_user_turn:
                            request_body = self._rebuild_chatgpt_websocket_request_without_previous_response(
                                input_items=input_items,
                                instructions=instructions,
                                session_id=session_id,
                            )
                        retry_notice_max_retries = max_retries
                        continue
                    display.wait_stop()
                    raise RuntimeError(str(exc)) from exc
                try:
                    _raise_if_response_failed(response_json)
                except _ResponseIncompleteError as exc:
                    last_error = exc
                    last_error_message = str(exc)
                    _trace_provider_call(
                        tracer=tracer,
                        provider=self._settings.provider,
                        model=self._settings.model,
                        url=request_auth.request_url,
                        request_config=self._settings.redacted(),
                        request_payload=_sanitize_request_payload_for_observability(
                            request_body
                        ),
                        response_payload=response_json,
                        duration_ms=_duration_ms(req_start),
                        status_code=200,
                        success=False,
                        error_message=str(exc),
                        metadata={
                            "attempt": attempt + 1,
                            "semantic_error": True,
                            "transport": "websocket",
                            "incomplete": True,
                        },
                    )
                    if attempt < max_retries:
                        if self._previous_response_id and not is_user_turn:
                            request_body = self._rebuild_chatgpt_websocket_request_without_previous_response(
                                input_items=input_items,
                                instructions=instructions,
                                session_id=session_id,
                            )
                        retry_notice_max_retries = max_retries
                        continue
                    display.wait_stop()
                    raise RuntimeError(str(exc)) from exc
                except _ResponseFailedError as exc:
                    last_error = exc
                    last_error_message = str(exc)
                    _trace_provider_call(
                        tracer=tracer,
                        provider=self._settings.provider,
                        model=self._settings.model,
                        url=request_auth.request_url,
                        request_config=self._settings.redacted(),
                        request_payload=_sanitize_request_payload_for_observability(
                            request_body
                        ),
                        response_payload=response_json,
                        duration_ms=_duration_ms(req_start),
                        status_code=200,
                        success=False,
                        error_message=str(exc),
                        metadata={
                            "attempt": attempt + 1,
                            "semantic_error": True,
                            "transport": "websocket",
                        },
                    )
                    if exc.retryable and attempt < max_retries:
                        _trace_provider_retry(
                            tracer=tracer,
                            provider=self._settings.provider,
                            model=self._settings.model,
                            url=request_auth.request_url,
                            request_config=self._settings.redacted(),
                            request_payload=sanitized_request_payload,
                            status_code=200,
                            error_message=str(exc),
                            attempt=attempt + 1,
                            max_retries=max_retries,
                            metadata={
                                "semantic_error": True,
                                "transport": "websocket",
                            },
                        )
                        if self._previous_response_id and not is_user_turn:
                            request_body = self._rebuild_chatgpt_websocket_request_without_previous_response(
                                input_items=input_items,
                                instructions=instructions,
                                session_id=session_id,
                            )
                        retry_notice_max_retries = max_retries
                        continue
                    if attempt < max_retries:
                        _trace_provider_retry(
                            tracer=tracer,
                            provider=self._settings.provider,
                            model=self._settings.model,
                            url=request_auth.request_url,
                            request_config=self._settings.redacted(),
                            request_payload=sanitized_request_payload,
                            status_code=200,
                            error_message=str(exc),
                            attempt=attempt + 1,
                            max_retries=max_retries,
                            metadata={
                                "semantic_error": True,
                                "transport": "websocket",
                            },
                        )
                        if self._previous_response_id and not is_user_turn:
                            request_body = self._rebuild_chatgpt_websocket_request_without_previous_response(
                                input_items=input_items,
                                instructions=instructions,
                                session_id=session_id,
                            )
                        retry_notice_max_retries = max_retries
                        continue
                    display.wait_stop()
                    raise RuntimeError(str(exc)) from exc

                result = self._parse_response(response_json)
                _trace_provider_call(
                    tracer=tracer,
                    provider=self._settings.provider,
                    model=self._settings.model,
                    url=request_auth.request_url,
                    request_config=self._settings.redacted(),
                    request_payload=_sanitize_request_payload_for_observability(
                        request_body
                    ),
                    response_payload=response_json,
                    duration_ms=_duration_ms(req_start),
                    usage=result.usage,
                    status_code=200,
                    success=True,
                    metadata={"attempt": attempt + 1, "transport": "websocket"},
                )
                display.wait_stop()
                return result
            except ChatGPTCodexWebSocketError as exc:
                last_error = exc
                error_payload = exc.payload or {"error": {"message": str(exc)}}
                last_error_message = _format_error_message(
                    "OpenAI Responses WebSocket error",
                    error_payload,
                )
                _trace_provider_call(
                    tracer=tracer,
                    provider=self._settings.provider,
                    model=self._settings.model,
                    url=request_auth.request_url,
                    request_config=self._settings.redacted(),
                    request_payload=_sanitize_request_payload_for_observability(
                        request_body
                    ),
                    response_payload=error_payload,
                    duration_ms=_duration_ms(req_start),
                    status_code=exc.status,
                    success=False,
                    error_message=str(exc),
                    metadata={"attempt": attempt + 1, "transport": "websocket"},
                )

                if (
                    exc.status == 401
                    and not retried_unauthorized_refresh
                    and isinstance(self._settings.auth, OAuthSessionAuth)
                    and self._settings.auth.refresh_token
                ):
                    self._settings.auth = refresh_runtime_auth(
                        provider_kind=self._settings.provider,
                        auth=self._settings.auth,
                    )
                    retried_unauthorized_refresh = True
                    continue

                if (
                    exc.previous_response_not_found
                    or (
                        exc.invalid_previous_response_id
                        and request_body.get("previous_response_id")
                    )
                ) and not retried_missing_previous_response:
                    request_body = self._rebuild_chatgpt_websocket_request_without_previous_response(
                        input_items=input_items,
                        instructions=instructions,
                        session_id=session_id,
                    )
                    retried_missing_previous_response = True
                    retry_notice_max_retries = max_retries
                    continue

                if exc.status == 429:
                    if message := _usage_limit_message(error_payload):
                        display.wait_stop()
                        raise provider_retry.UsageLimitReached(message) from None
                    if not exc.connection_limit:
                        display.wait_stop()
                        raise RuntimeError(last_error_message) from exc
                    if attempt >= max_retries:
                        break
                    _trace_provider_retry(
                        tracer=tracer,
                        provider=self._settings.provider,
                        model=self._settings.model,
                        url=request_auth.request_url,
                        request_config=self._settings.redacted(),
                        request_payload=sanitized_request_payload,
                        status_code=exc.status,
                        error_message=str(exc),
                        attempt=attempt + 1,
                        max_retries=max_retries,
                        metadata={
                            "transport": "websocket",
                            "retryable": True,
                            "connection_limit": True,
                        },
                    )
                    if self._previous_response_id and not is_user_turn:
                        request_body = self._rebuild_chatgpt_websocket_request_without_previous_response(
                            input_items=input_items,
                            instructions=instructions,
                            session_id=session_id,
                        )
                    retry_notice_max_retries = max_retries
                    continue

                if exc.status == 503:
                    if attempt >= max_retries:
                        display.wait_stop()
                        raise RuntimeError(
                            _format_error_message(
                                f"OpenAI API overloaded after {max_retries + 1} attempts",
                                error_payload,
                            )
                        ) from exc
                    wait = _extract_retry_after(exc, attempt)
                    retry_notice_max_retries = max_retries
                    display.overload_notice(
                        wait_seconds=wait,
                        attempt=attempt + 1,
                        max_retries=max_retries,
                    )
                    time.sleep(wait)
                    continue

                if exc.retryable:
                    if attempt >= max_retries:
                        break
                    _trace_provider_retry(
                        tracer=tracer,
                        provider=self._settings.provider,
                        model=self._settings.model,
                        url=request_auth.request_url,
                        request_config=self._settings.redacted(),
                        request_payload=sanitized_request_payload,
                        status_code=exc.status,
                        error_message=str(exc),
                        attempt=attempt + 1,
                        max_retries=max_retries,
                        metadata={
                            "transport": "websocket",
                            "retryable": True,
                        },
                    )
                    if self._previous_response_id and not is_user_turn:
                        request_body = self._rebuild_chatgpt_websocket_request_without_previous_response(
                            input_items=input_items,
                            instructions=instructions,
                            session_id=session_id,
                        )
                    retry_notice_max_retries = max_retries
                    _sleep_websocket_retry_backoff(attempt)
                    continue

                display.wait_stop()
                raise RuntimeError(last_error_message) from exc

        display.wait_stop()
        if last_error is not None:
            raise RuntimeError(
                last_error_message
                or f"OpenAI request failed after {max_retries + 1} attempts: {last_error}"
            ) from last_error
        raise RuntimeError("OpenAI request failed after retries.")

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
                "summary": "auto",
            },
        }
        if self._settings.provider == "openai" and self._settings.reasoning_mode:
            body["reasoning"]["mode"] = self._settings.reasoning_mode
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
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": f"pbi-agent/{__version__}",
            **request_auth.headers,
        }
        self._chatgpt_backend.apply_headers(headers, session_id=session_id)
        return headers

    def _decode_response_body(
        self,
        raw_body: str,
        *,
        streamed: bool,
    ) -> dict[str, Any]:
        return _decode_responses_body(raw_body, streamed=streamed)

    def _parse_response(self, response_json: dict[str, Any]) -> CompletedResponse:
        assistant_messages: list[str] = []
        reasoning_summary_parts: list[str] = []
        reasoning_content_parts: list[str] = []
        function_calls: list[ToolCall] = []
        web_search_sources: list[WebSearchSource] = []
        had_web_search_call = False
        display_items: list[dict[str, Any]] = []
        function_call_items: dict[str, dict[str, Any]] = {}

        output_items = response_json.get("output", [])
        if not isinstance(output_items, list):
            output_items = []

        for item in output_items:
            if not isinstance(item, dict):
                continue
            item_type = item.get("type")

            if item_type == "reasoning":
                reasoning_summary_parts.extend(
                    _extract_reasoning_summary_texts(item.get("summary"))
                )
                for content_entry in item.get("content", []):
                    if not isinstance(content_entry, dict):
                        continue
                    if content_entry.get("type") == "reasoning_text":
                        reasoning_text = content_entry.get("text", "")
                        if reasoning_text:
                            reasoning_content_parts.append(reasoning_text)

            elif item_type == "message":
                message_parts: list[str] = []
                for part in item.get("content", []):
                    if not isinstance(part, dict):
                        continue
                    if part.get("type") == "output_text":
                        text = part.get("text", "")
                        if text:
                            message_parts.append(text)
                        for annotation in part.get("annotations", []):
                            if not isinstance(annotation, dict):
                                continue
                            if annotation.get("type") == "url_citation":
                                web_search_sources.append(
                                    WebSearchSource(
                                        title=str(annotation.get("title", "")),
                                        url=str(annotation.get("url", "")),
                                    )
                                )
                message_text = "".join(message_parts).strip()
                if message_text:
                    assistant_messages.append(message_text)
                    display_items.append({"type": "message", "text": message_text})

            elif item_type == "function_call":
                call_id = item.get("call_id")
                if isinstance(call_id, str) and call_id:
                    function_call_items[call_id] = dict(item)
                function_calls.append(_parse_function_call(item))

            elif item_type == "custom_tool_call":
                call_id = item.get("call_id")
                if isinstance(call_id, str) and call_id:
                    function_call_items[call_id] = dict(item)
                function_calls.append(_parse_custom_tool_call(item))

            elif item_type == "web_search_call":
                had_web_search_call = True
                item_sources = _extract_web_search_sources(item)
                web_search_sources.extend(item_sources)
                display_items.append(
                    {
                        "type": "web_search_call",
                        "queries": _extract_web_search_queries(item),
                        "sources": [
                            {
                                "title": source.title,
                                "url": source.url,
                                "snippet": source.snippet,
                            }
                            for source in item_sources
                        ],
                    }
                )

        usage_obj = response_json.get("usage", {})
        input_tokens = int(_usage_value(usage_obj, "input_tokens"))
        output_tokens = int(_usage_value(usage_obj, "output_tokens"))
        total_tokens = int(_usage_value(usage_obj, "total_tokens"))
        input_details = usage_obj.get("input_tokens_details", {})
        output_details = usage_obj.get("output_tokens_details", {})

        cached_input_tokens = (
            int(
                input_details.get(
                    "cached_tokens",
                    input_details.get("cached_input_tokens", 0),
                )
                or 0
            )
            if isinstance(input_details, dict)
            else 0
        )
        cache_write_tokens = (
            int(input_details.get("cache_write_tokens", 0) or 0)
            if isinstance(input_details, dict)
            else 0
        )
        reasoning_tokens = (
            int(output_details.get("reasoning_tokens", 0) or 0)
            if isinstance(output_details, dict)
            else 0
        )

        reasoning_summary = "\n\n".join(
            part for part in reasoning_summary_parts if part.strip()
        ).strip()
        reasoning_content = "\n\n".join(
            part for part in reasoning_content_parts if part.strip()
        ).strip()
        reasoning_display_items = _build_reasoning_display_items(
            reasoning_summary_parts,
            reasoning_content,
        )
        text = assistant_messages[-1] if assistant_messages else ""
        if not text:
            output_text = response_json.get("output_text")
            if isinstance(output_text, str):
                text = output_text.strip()

        return CompletedResponse(
            response_id=response_json.get("id"),
            text=text,
            assistant_messages=assistant_messages,
            usage=TokenUsage(
                input_tokens=input_tokens,
                cached_input_tokens=cached_input_tokens,
                cache_write_tokens=cache_write_tokens,
                output_tokens=output_tokens,
                reasoning_tokens=reasoning_tokens,
                context_tokens=total_tokens or (input_tokens + output_tokens),
                model=_response_model_name(response_json),
            ),
            function_calls=function_calls,
            reasoning_summary=reasoning_summary,
            reasoning_content=reasoning_content,
            provider_data={
                "reasoning": response_json.get("reasoning"),
                "reasoning_display_items": reasoning_display_items,
                "display_items": display_items,
                "function_call_items": function_call_items,
                "output_items": output_items,
            },
            web_search_sources=web_search_sources,
            had_web_search_call=had_web_search_call,
        )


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
        output = item.get("output")
        return {
            "type": (
                "custom_tool_call_output"
                if item.get("kind") == "custom"
                else "function_call_output"
            ),
            "call_id": call_id,
            "output": output if isinstance(output, str) else json.dumps(output),
        }
    return None


def _decode_responses_body(raw_body: str, *, streamed: bool) -> dict[str, Any]:
    normalized = raw_body.strip()
    if not streamed or normalized.startswith("{"):
        return json.loads(normalized)
    return _parse_sse_response(normalized)


def _parse_sse_response(raw_body: str) -> dict[str, Any]:
    event_name: str | None = None
    data_lines: list[str] = []
    events: list[dict[str, Any]] = []

    def flush_event() -> None:
        nonlocal event_name, data_lines
        if not data_lines:
            event_name = None
            return
        payload_text = "\n".join(data_lines).strip()
        data_lines = []
        if not payload_text:
            event_name = None
            return
        payload = json.loads(payload_text)
        if isinstance(payload, dict):
            if event_name and "type" not in payload:
                payload["type"] = event_name
            events.append(payload)
        event_name = None

    for raw_line in raw_body.splitlines():
        line = raw_line.rstrip("\r")
        if not line:
            flush_event()
            continue
        if line.startswith(":"):
            continue
        if line.startswith("event:"):
            event_name = line[6:].strip()
            continue
        if line.startswith("data:"):
            data_lines.append(line[5:].lstrip())

    flush_event()
    return _parse_stream_events(events)


def _parse_stream_events(events: list[dict[str, Any]]) -> dict[str, Any]:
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
            output_index = payload.get("output_index")
            item = payload.get("item")
            if isinstance(output_index, int) and isinstance(item, dict):
                normalized_item = _normalize_sse_output_item(item)
                item_id = normalized_item.get("id")
                existing_index = (
                    item_indexes.get(item_id) if isinstance(item_id, str) else None
                )
                merge_index = (
                    existing_index if existing_index is not None else output_index
                )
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
        elif event_type == "response.output_text.delta":
            item_id = payload.get("item_id") or current_text_item_id
            delta = payload.get("delta")
            if isinstance(item_id, str) and isinstance(delta, str):
                current_text_item_id = item_id
                _append_sse_message_delta(output_items, item_indexes, item_id, delta)
        elif event_type == "response.function_call_arguments.delta":
            item_id = payload.get("item_id")
            delta = payload.get("delta")
            if isinstance(item_id, str) and isinstance(delta, str):
                _append_sse_function_arguments_delta(
                    output_items, item_indexes, item_id, delta
                )
        elif event_type == "response.custom_tool_call_input.delta":
            item_id = payload.get("item_id") or payload.get("call_id")
            delta = payload.get("delta")
            if isinstance(item_id, str) and isinstance(delta, str):
                _append_sse_custom_tool_input_delta(
                    output_items, item_indexes, item_id, delta
                )
        elif event_type == "response.reasoning_summary_text.delta":
            item_id = payload.get("item_id")
            delta = payload.get("delta")
            summary_index = payload.get("summary_index", 0)
            if (
                isinstance(item_id, str)
                and isinstance(delta, str)
                and isinstance(summary_index, int)
            ):
                _append_sse_reasoning_summary_delta(
                    output_items,
                    item_indexes,
                    item_id,
                    summary_index,
                    delta,
                )
        elif event_type == "response.reasoning_text.delta":
            item_id = payload.get("item_id")
            delta = payload.get("delta")
            content_index = payload.get("content_index", 0)
            if (
                isinstance(item_id, str)
                and isinstance(delta, str)
                and isinstance(content_index, int)
            ):
                _append_sse_reasoning_text_delta(
                    output_items,
                    item_indexes,
                    item_id,
                    content_index,
                    delta,
                )
        if event_type == "response.completed":
            response = payload.get("response")
            if isinstance(response, dict):
                last_response = response
        elif event_type == "response.incomplete":
            response = payload.get("response")
            payload_for_error = response if isinstance(response, dict) else payload
            raise _ResponseIncompleteError(
                reason=_response_incomplete_reason(payload_for_error),
                payload=payload,
            )
        elif event_type == "response.failed":
            last_error = payload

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
    raise ValueError("Stream ended without a response.completed event")


def _normalize_sse_output_item(item: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(item)
    item_type = normalized.get("type")
    if item_type == "message":
        normalized.setdefault("role", "assistant")
        content = normalized.get("content")
        if not isinstance(content, list):
            normalized["content"] = []
    elif item_type == "reasoning":
        summary = normalized.get("summary")
        if not isinstance(summary, list):
            normalized["summary"] = []
    return normalized


def _merge_sse_output_item(
    existing: dict[str, Any], new_item: dict[str, Any]
) -> dict[str, Any]:
    merged = dict(existing)
    for key, value in new_item.items():
        if key == "content" and isinstance(value, list):
            if not value:
                continue
            existing_content = merged.get("content")
            if isinstance(existing_content, list):
                merged["content"] = _merge_sse_indexed_list(existing_content, value)
                continue
        if key == "summary" and isinstance(value, list):
            if not value:
                continue
            existing_summary = merged.get("summary")
            if isinstance(existing_summary, list):
                merged["summary"] = _merge_sse_indexed_list(existing_summary, value)
                continue
        merged[key] = value
    return merged


def _merge_sse_indexed_list(existing: list[Any], new_values: list[Any]) -> list[Any]:
    merged = list(existing)
    for index, value in enumerate(new_values):
        if index >= len(merged):
            merged.append(value)
        elif not merged[index]:
            merged[index] = value
    return merged


def _append_sse_message_delta(
    output_items: dict[int, dict[str, Any]],
    item_indexes: dict[str, int],
    item_id: str,
    delta: str,
) -> None:
    item = _get_or_create_sse_item(
        output_items, item_indexes, item_id, item_type="message"
    )
    content = item.setdefault("content", [])
    if not content:
        content.append({"type": "output_text", "text": delta})
        return
    first_part = content[0]
    if isinstance(first_part, dict) and first_part.get("type") == "output_text":
        first_part["text"] = f"{first_part.get('text', '')}{delta}"


def _append_sse_function_arguments_delta(
    output_items: dict[int, dict[str, Any]],
    item_indexes: dict[str, int],
    item_id: str,
    delta: str,
) -> None:
    item = _get_or_create_sse_item(
        output_items,
        item_indexes,
        item_id,
        item_type="function_call",
    )
    item["arguments"] = f"{item.get('arguments', '')}{delta}"


def _append_sse_custom_tool_input_delta(
    output_items: dict[int, dict[str, Any]],
    item_indexes: dict[str, int],
    item_id: str,
    delta: str,
) -> None:
    item = _get_or_create_sse_item(
        output_items,
        item_indexes,
        item_id,
        item_type="custom_tool_call",
    )
    item["input"] = f"{item.get('input', '')}{delta}"


def _append_sse_reasoning_summary_delta(
    output_items: dict[int, dict[str, Any]],
    item_indexes: dict[str, int],
    item_id: str,
    summary_index: int,
    delta: str,
) -> None:
    item = _get_or_create_sse_item(
        output_items,
        item_indexes,
        item_id,
        item_type="reasoning",
    )
    summary = item.setdefault("summary", [])
    while len(summary) <= summary_index:
        summary.append({"type": "summary_text", "text": ""})
    summary_item = summary[summary_index]
    if isinstance(summary_item, dict):
        summary_item["type"] = "summary_text"
        summary_item["text"] = f"{summary_item.get('text', '')}{delta}"


def _append_sse_reasoning_text_delta(
    output_items: dict[int, dict[str, Any]],
    item_indexes: dict[str, int],
    item_id: str,
    content_index: int,
    delta: str,
) -> None:
    item = _get_or_create_sse_item(
        output_items,
        item_indexes,
        item_id,
        item_type="reasoning",
    )
    content = item.setdefault("content", [])
    while len(content) <= content_index:
        content.append({"type": "reasoning_text", "text": ""})
    content_item = content[content_index]
    if isinstance(content_item, dict):
        content_item["type"] = "reasoning_text"
        content_item["text"] = f"{content_item.get('text', '')}{delta}"


def _get_or_create_sse_item(
    output_items: dict[int, dict[str, Any]],
    item_indexes: dict[str, int],
    item_id: str,
    *,
    item_type: str,
) -> dict[str, Any]:
    output_index = item_indexes.get(item_id)
    if output_index is None:
        output_index = max(output_items.keys(), default=-1) + 1
        item_indexes[item_id] = output_index
    item = output_items.get(output_index)
    if item is None:
        new_item: dict[str, Any] = {"id": item_id, "type": item_type}
        if item_type == "message":
            new_item["role"] = "assistant"
            new_item["content"] = []
        elif item_type == "reasoning":
            new_item["summary"] = []
        elif item_type == "function_call":
            new_item["arguments"] = ""
        elif item_type == "custom_tool_call":
            new_item["input"] = ""
        output_items[output_index] = new_item
        return new_item
    return item


def _extract_reasoning_summary_texts(raw_summary: Any) -> list[str]:
    if not isinstance(raw_summary, list):
        return []

    summary_parts: list[str] = []
    for entry in raw_summary:
        if isinstance(entry, dict):
            if entry.get("type") == "summary_text":
                text = entry.get("text", "")
                if text:
                    summary_parts.append(text)
        elif isinstance(entry, str) and entry:
            summary_parts.append(entry)
    return summary_parts


def _parse_function_call(item: dict[str, Any]) -> ToolCall:
    raw_args = item.get("arguments", "")
    arguments: dict[str, Any] | str | None
    if isinstance(raw_args, str):
        try:
            arguments = json.loads(raw_args) if raw_args else {}
        except json.JSONDecodeError:
            arguments = raw_args
    else:
        arguments = raw_args

    return ToolCall(
        call_id=str(item.get("call_id", "")),
        name=str(item.get("name", "")),
        arguments=arguments,
    )


def _parse_custom_tool_call(item: dict[str, Any]) -> ToolCall:
    raw_input = item.get("input", "")
    return ToolCall(
        call_id=str(item.get("call_id", "")),
        name=str(item.get("name", "")),
        arguments=raw_input if isinstance(raw_input, str) else str(raw_input),
        kind="custom",
    )


def _extract_web_search_sources(item: dict[str, Any]) -> list[WebSearchSource]:
    action = item.get("action")
    if not isinstance(action, dict):
        return []

    raw_sources = action.get("sources")
    if not isinstance(raw_sources, list):
        return []

    sources: list[WebSearchSource] = []
    for source in raw_sources:
        if not isinstance(source, dict):
            continue
        url = str(source.get("url", "")).strip()
        if not url:
            continue
        title = str(source.get("title", "")).strip() or url
        snippet = str(source.get("snippet", "")).strip()
        sources.append(
            WebSearchSource(
                title=title,
                url=url,
                snippet=snippet,
            )
        )
    return sources


def _extract_web_search_queries(item: dict[str, Any]) -> list[str]:
    action = item.get("action")
    if not isinstance(action, dict):
        return []

    raw_queries = action.get("queries")
    if isinstance(raw_queries, list):
        return [str(query).strip() for query in raw_queries if str(query).strip()]

    raw_query = action.get("query")
    if isinstance(raw_query, str) and raw_query.strip():
        return [raw_query.strip()]

    return []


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


def _raise_if_response_failed(response_json: dict[str, Any]) -> None:
    error_obj = _response_error_object(response_json)
    if isinstance(error_obj, dict):
        code = str(error_obj.get("code", "unknown_error"))
        message = str(error_obj.get("message", "No error message"))
        raise _ResponseFailedError(code=code, message=message, payload=response_json)

    if response_json.get("status") == "incomplete":
        raise _ResponseIncompleteError(
            reason=_response_incomplete_reason(response_json),
            payload=response_json,
        )

    nested_status = _nested_response_status(response_json)
    if nested_status == "incomplete":
        nested_response = response_json.get("response")
        payload = (
            nested_response if isinstance(nested_response, dict) else response_json
        )
        raise _ResponseIncompleteError(
            reason=_response_incomplete_reason(payload),
            payload=response_json,
        )

    if response_json.get("status") == "failed" or nested_status == "failed":
        raise _ResponseFailedError(
            code="unknown_error",
            message="No error details.",
            payload=response_json,
        )


def _response_error_object(response_json: dict[str, Any]) -> Any:
    error_obj = response_json.get("error")
    if isinstance(error_obj, dict):
        return error_obj
    nested_response = response_json.get("response")
    if isinstance(nested_response, dict):
        return nested_response.get("error")
    return None


def _nested_response_status(response_json: dict[str, Any]) -> str | None:
    nested_response = response_json.get("response")
    if not isinstance(nested_response, dict):
        return None
    status = nested_response.get("status")
    return status if isinstance(status, str) else None


def _response_incomplete_reason(response_json: dict[str, Any]) -> str:
    details = response_json.get("incomplete_details")
    if isinstance(details, dict):
        reason = details.get("reason")
        if isinstance(reason, str) and reason:
            return reason
    return "unknown"


def _clone_input_item(item: dict[str, Any]) -> dict[str, Any]:
    return json.loads(json.dumps(item))


def _response_history_item_for_input(item: dict[str, Any]) -> dict[str, Any]:
    return response_history_item_for_input(item)


def _format_response_failed_message(code: str, message: str) -> str:
    return f"OpenAI response failed ({code}): {message}"


def _usage_value(usage_obj: Any, key: str) -> int:
    if not isinstance(usage_obj, dict):
        return 0
    return int(usage_obj.get(key, 0) or 0)


def _response_model_name(response_json: dict[str, Any]) -> str:
    model = response_json.get("model")
    return model if isinstance(model, str) else ""


def _read_error_body(exc: urllib.error.HTTPError) -> str:
    return provider_retry.read_error_body(exc)


def _normalize_http_error(
    exc: urllib.error.HTTPError,
    error_body: str,
) -> dict[str, Any]:
    payload = provider_retry.parse_error_payload(error_body)
    error_type = _HTTP_ERROR_TYPES.get(exc.code)
    message = _HTTP_ERROR_MESSAGES.get(exc.code, f"HTTP {exc.code}")
    request_id = _request_id_from_headers(exc)
    limit_details = {}

    if payload is not None:
        payload_request_id = payload.get("request_id")
        if isinstance(payload_request_id, str) and payload_request_id.strip():
            request_id = payload_request_id.strip()

        error_value = payload.get("error")
        if isinstance(error_value, dict):
            if exc.code == 429:
                limit_details = {
                    key: error_value[key]
                    for key in ("code", "resets_in_seconds")
                    if key in error_value
                }
            payload_type = error_value.get("type")
            if isinstance(payload_type, str) and payload_type.strip():
                error_type = payload_type.strip()
            payload_message = error_value.get("message")
            if isinstance(payload_message, str) and payload_message.strip():
                message = payload_message.strip()
        elif isinstance(error_value, str) and error_value.strip():
            message = error_value.strip()

    if error_type is None:
        if 400 <= exc.code < 500:
            error_type = "invalid_request_error"
        else:
            error_type = "api_error"

    return {
        "type": "error",
        "status": exc.code,
        "error": {
            "type": error_type,
            "message": message,
            **limit_details,
        },
        **({"request_id": request_id} if request_id else {}),
    }


def _request_id_from_headers(exc: urllib.error.HTTPError) -> str | None:
    return provider_retry.request_id_from_headers(exc)


def _format_error_message(prefix: str, error_payload: dict[str, Any]) -> str:
    return provider_retry.format_error_message(prefix, error_payload)


def _usage_limit_message(payload: dict[str, Any]) -> str | None:
    error = payload.get("error")
    if not isinstance(error, dict) or "usage_limit_reached" not in (
        error.get("type"),
        error.get("code"),
    ):
        return None
    seconds = error.get("resets_in_seconds")
    if type(seconds) is not int or seconds <= 0:
        return "OpenAI usage limit reached. Try again after your limit resets."
    hours, minutes = divmod((seconds + 59) // 60, 60)
    delay = f"{hours}h {minutes}m" if hours else f"{minutes}m"
    return f"OpenAI usage limit reached. Try again in {delay}."


def _should_retry_rate_limit(error_payload: dict[str, Any]) -> bool:
    return provider_retry.should_retry_rate_limit(error_payload)


def _should_retry_missing_previous_response(error_payload: dict[str, Any]) -> bool:
    error = error_payload.get("error")
    if not isinstance(error, dict):
        return False
    message = error.get("message")
    if not isinstance(message, str):
        return False
    normalized = message.strip().lower()
    return "previous response with id" in normalized and "not found" in normalized


def _extract_retry_after(exc: Any, attempt: int) -> float:
    return provider_retry.retry_after_seconds(exc, attempt)


def _duration_ms(started_at: float) -> int:
    return provider_retry.duration_ms(started_at)


def _redact_inline_image_url(value: str) -> str:
    normalized = value.lower()
    if not normalized.startswith("data:image/"):
        return value
    prefix, separator, _ = value.partition(",")
    if not separator:
        return value
    return f"{prefix},<redacted>"


def _sanitize_request_payload_for_observability(value: Any) -> Any:
    if isinstance(value, dict):
        sanitized = {
            key: _sanitize_request_payload_for_observability(inner)
            for key, inner in value.items()
        }
        image_url = sanitized.get("image_url")
        if isinstance(image_url, str):
            sanitized["image_url"] = _redact_inline_image_url(image_url)
        return sanitized
    if isinstance(value, list):
        return [_sanitize_request_payload_for_observability(item) for item in value]
    if isinstance(value, tuple):
        return tuple(
            _sanitize_request_payload_for_observability(item) for item in value
        )
    return value


def _trace_provider_call(
    *,
    tracer,
    provider: str,
    model: str,
    url: str,
    request_config: dict[str, Any],
    request_payload: dict[str, Any],
    response_payload: dict[str, Any],
    duration_ms: int,
    usage: TokenUsage | None = None,
    prompt_tokens: int | None = None,
    completion_tokens: int | None = None,
    total_tokens: int | None = None,
    status_code: int | None = None,
    success: bool,
    error_message: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    provider_retry.trace_provider_call(
        tracer=tracer,
        provider=provider,
        model=model,
        url=url,
        request_config=request_config,
        request_payload=request_payload,
        response_payload=response_payload,
        duration_ms=duration_ms,
        usage=usage,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        status_code=status_code,
        success=success,
        error_message=error_message,
        metadata=metadata,
    )


def _trace_provider_request_start(
    *,
    tracer,
    provider: str,
    model: str,
    url: str,
    request_config: dict[str, Any],
    request_payload: dict[str, Any],
    metadata: dict[str, Any] | None = None,
) -> None:
    provider_retry.trace_provider_request_start(
        tracer=tracer,
        provider=provider,
        model=model,
        url=url,
        request_config=request_config,
        request_payload=request_payload,
        metadata=metadata,
    )


def _trace_provider_retry(
    *,
    tracer,
    provider: str,
    model: str,
    url: str,
    request_config: dict[str, Any],
    request_payload: dict[str, Any],
    status_code: int | None,
    error_message: str,
    attempt: int,
    max_retries: int,
    metadata: dict[str, Any] | None = None,
) -> None:
    provider_retry.trace_provider_retry(
        tracer=tracer,
        provider=provider,
        model=model,
        url=url,
        request_config=request_config,
        request_payload=request_payload,
        status_code=status_code,
        error_message=error_message,
        attempt=attempt,
        max_retries=max_retries,
        metadata=metadata,
    )


def _sleep_websocket_retry_backoff(attempt: int) -> None:
    wait_seconds = min(
        _CHATGPT_WEBSOCKET_RETRY_BACKOFF_BASE_SECS * (2**attempt),
        _CHATGPT_WEBSOCKET_RETRY_BACKOFF_MAX_SECS,
    )
    time.sleep(wait_seconds)


def _build_reasoning_display_items(
    reasoning_summary_parts: list[str],
    reasoning_content: str,
) -> list[dict[str, str | None]]:
    clean_summary_parts = [
        part.strip() for part in reasoning_summary_parts if part.strip()
    ]
    clean_reasoning_content = reasoning_content.strip()
    if clean_reasoning_content:
        summary = "\n\n".join(clean_summary_parts)
        return [
            {
                "text": clean_reasoning_content,
                "title": summary or None,
            }
        ]

    return [
        {
            "text": _reasoning_body_text("", summary),
            "title": summary,
        }
        for summary in clean_summary_parts
    ]


def _reasoning_body_text(reasoning_text: str, summary_text: str) -> str | None:
    if reasoning_text.strip():
        return reasoning_text
    body = _summary_body_text(summary_text)
    return body if body.strip() else None


def _summary_body_text(summary_text: str) -> str:
    lines = summary_text.splitlines()
    first_non_empty_index = next(
        (idx for idx, line in enumerate(lines) if line.strip()),
        None,
    )
    if first_non_empty_index is None:
        return ""
    remaining_non_empty = any(
        line.strip() for line in lines[first_non_empty_index + 1 :]
    )
    if not remaining_non_empty:
        return ""
    return "\n".join(lines[first_non_empty_index + 1 :]).lstrip("\r\n")

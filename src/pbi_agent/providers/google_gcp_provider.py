"""Google Cloud Vertex AI provider wrapper.

This provider introduces the Google Cloud runtime kind and routes to
provider-shape boundaries. Gemini ``generateContent``, OpenAI-compatible
Chat Completions, OpenAI-compatible Responses, and Anthropic Messages are
implemented here.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, Any, ClassVar, cast

from pbi_agent.agent.system_prompt import get_system_prompt
from pbi_agent.agent.tool_runtime import execute_tool_calls as _execute_tool_calls
from pbi_agent.config import Settings
from pbi_agent.display.protocol import DisplayProtocol
from pbi_agent.models.messages import (
    CompletedResponse,
    TokenUsage,
    UserTurnInput,
)
from pbi_agent.providers import google_gcp_payloads as payloads
from pbi_agent.providers import google_gcp_shape as shape
from pbi_agent.providers.auth_strategies import (
    google_gcp_auth,
    json_model_headers,
)
from pbi_agent.providers.base import Provider
from pbi_agent.providers.endpoints import (
    google_gcp_endpoint_url,
    google_gcp_express_endpoint_url,
)
from pbi_agent.providers.google_gcp_shape import GoogleGcpShapeName
from pbi_agent.providers.protocols.anthropic_messages import (
    normalize_http_error as normalize_anthropic_http_error,
)
from pbi_agent.providers.protocols.anthropic_messages import (
    render_messages_response,
)
from pbi_agent.providers.protocols.chat_completions import (
    ChatCompletionsProtocol,
    raise_if_content_filtered,
)
from pbi_agent.providers.protocols.gemini_generate_content import (
    GeminiGenerateContentProtocol,
)
from pbi_agent.providers.protocols.openai_responses import (
    render_responses_display,
    serialize_function_call_output,
)
from pbi_agent.providers.runtime import (
    record_failed_response_usage,
    record_response_usage,
)
from pbi_agent.providers.tool_execution import (
    ToolResultSerializer,
    execute_provider_tool_calls,
)
from pbi_agent.providers.transport import (
    JsonErrorPolicy,
    JsonModelTransport,
    JsonRequestSpec,
    json_error_message,
    parse_json_error_body,
)
from pbi_agent.session_store import MessageRecord
from pbi_agent.tools.availability import (
    default_excluded_tool_names,
    effective_excluded_tool_names,
)
from pbi_agent.tools.catalog import ToolCatalog
from pbi_agent.tools.types import ParentContextSnapshot
from pbi_agent.web.uploads import load_uploaded_image

if TYPE_CHECKING:
    from pbi_agent.hooks.runtime import HookRuntime
    from pbi_agent.observability import RunTracer

# Retain the original module-level helper names for existing callers.
_endpoint_shape = shape.endpoint_shape
_is_google_gcp_api_key_auth_unsupported_error = (
    shape.is_google_gcp_api_key_auth_unsupported_error
)
_is_google_gcp_token_expiry_error = shape.is_google_gcp_token_expiry_error
_raise_shape_not_implemented = shape.raise_shape_not_implemented
_anthropic_content_blocks = payloads.anthropic_content_blocks
_anthropic_message_record_can_restore = payloads.anthropic_message_record_can_restore
_anthropic_tool_result_item = payloads.anthropic_tool_result_item
_anthropic_user_content_blocks = payloads.anthropic_user_content_blocks
_clone_json_dict = payloads.clone_json_dict
_google_gcp_anthropic_endpoint_model = payloads.google_gcp_anthropic_endpoint_model
_google_gcp_openai_responses_tools = payloads.google_gcp_openai_responses_tools
_openai_responses_history_items_to_input_items = (
    payloads.openai_responses_history_items_to_input_items
)
_openai_responses_user_input_item = payloads.openai_responses_user_input_item
_validate_google_gcp_openai_responses_response = (
    payloads.validate_google_gcp_openai_responses_response
)
_anthropic_image_block = payloads.anthropic_image_block
_anthropic_tool_result_content = payloads.anthropic_tool_result_content
_extract_anthropic_web_search_queries = payloads.extract_anthropic_web_search_queries
_google_gcp_json_schema_for_tool = payloads.google_gcp_json_schema_for_tool
_google_gcp_openai_responses_error_message = (
    payloads.google_gcp_openai_responses_error_message
)
_google_gcp_sanitize_json_schema = payloads.google_gcp_sanitize_json_schema
_json_schema_option_label = payloads.json_schema_option_label
_json_schema_option_labels = payloads.json_schema_option_labels
_openai_responses_function_call = payloads.openai_responses_function_call
_openai_responses_history_item_to_input_item = (
    payloads.openai_responses_history_item_to_input_item
)
_openai_responses_message_text = payloads.openai_responses_message_text
_openai_responses_model_name = payloads.openai_responses_model_name
_openai_responses_reasoning_content_texts = (
    payloads.openai_responses_reasoning_content_texts
)
_openai_responses_reasoning_summary_texts = (
    payloads.openai_responses_reasoning_summary_texts
)
_openai_responses_usage_value = payloads.openai_responses_usage_value
_string_or_empty = payloads.string_or_empty
_string_or_none = payloads.string_or_none
_usage_int = payloads.usage_int

GOOGLE_GCP_SHAPES: tuple[GoogleGcpShapeName, ...] = (
    "gemini_generate_content",
    "openai_chat_completions",
    "openai_responses",
    "anthropic_messages",
)
GOOGLE_GCP_SHAPE_ENV = "PBI_AGENT_GOOGLE_GCP_SHAPE"
_REQUEST_TIMEOUT_SECS = 3600.0
_VERTEX_ANTHROPIC_VERSION = "vertex-2023-10-16"


class GoogleGcpProvider(Provider):
    """Provider wrapper for Google Cloud Vertex AI model shapes."""

    def __init__(
        self,
        settings: Settings,
        *,
        system_prompt: str | None = None,
        excluded_tools: set[str] | None = None,
        tool_catalog: ToolCatalog | None = None,
        access_token_resolver: Callable[[], str] | None = None,
    ) -> None:
        self._settings = settings
        self._tool_catalog = tool_catalog or ToolCatalog.from_builtin_registry()
        self._excluded_tools = default_excluded_tool_names(excluded_tools)
        self._instructions = system_prompt or get_system_prompt(
            settings=self._settings,
            excluded_tools=self._excluded_tools,
        )
        self._access_token_resolver = access_token_resolver
        self._shape = self._build_shape()

    @property
    def settings(self) -> Settings:
        return self._settings

    @property
    def shape_name(self) -> GoogleGcpShapeName:
        return self._shape.shape_name

    @property
    def endpoint_url(self) -> str:
        return self._shape.endpoint_url

    @property
    def auth_headers(self) -> dict[str, str]:
        return self._shape.headers

    def connect(self) -> None:
        self._shape.connect()

    def close(self) -> None:
        self._shape.close()

    def reset_conversation(self) -> None:
        self._shape.reset_conversation()

    def set_previous_response_id(self, response_id: str | None) -> None:
        self._shape.set_previous_response_id(response_id)

    def get_conversation_checkpoint(self) -> str | None:
        return self._shape.get_conversation_checkpoint()

    def restore_messages(self, messages: list[MessageRecord]) -> None:
        self._shape.restore_messages(messages)

    def restore_history_items(self, items: list[dict[str, Any]]) -> None:
        self._shape.restore_history_items(items)

    def set_system_prompt(self, system_prompt: str) -> None:
        self._instructions = system_prompt
        self._shape.set_system_prompt(system_prompt)

    def refresh_tools(self) -> None:
        self._shape.refresh_tools()

    def set_runtime_settings(self, settings: Settings) -> None:
        if self._settings == settings:
            return
        self._settings = settings
        if google_gcp_shape_for_model(settings.model) == self._shape.shape_name:
            self._shape.set_runtime_settings(settings)
            self._sync_shape_runtime_context()
            return
        self._shape = self._build_shape()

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
        self._sync_shape_runtime_context()
        return self._shape.request_turn(
            user_message=user_message,
            user_input=user_input,
            tool_result_items=tool_result_items,
            steer_user_input=steer_user_input,
            instructions=instructions,
            session_id=session_id,
            display=display,
            session_usage=session_usage,
            turn_usage=turn_usage,
            tracer=tracer,
        )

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
        self._sync_shape_runtime_context()
        return self._shape.execute_tool_calls(
            response,
            max_workers=max_workers,
            display=display,
            session_usage=session_usage,
            turn_usage=turn_usage,
            sub_agent_depth=sub_agent_depth,
            parent_context=parent_context,
            tracer=tracer,
            hook_runtime=hook_runtime,
        )

    def set_excluded_tools(self, excluded_tools: set[str]) -> None:
        normalized = default_excluded_tool_names(excluded_tools)
        if self._excluded_tools == normalized:
            return
        self._excluded_tools = normalized
        self._shape.set_excluded_tools(normalized)

    def set_tool_availability_overridden(self, overridden: bool) -> None:
        self._tool_availability_overridden = overridden
        self._shape.set_tool_availability_overridden(overridden)

    def _build_shape(self) -> _GoogleGcpShapeStub:
        shape_name = google_gcp_shape_for_model(self._settings.model)
        shape = _create_google_gcp_shape(
            shape_name,
            settings=self._settings,
            instructions=self._instructions,
            access_token_resolver=self._access_token_resolver,
            tool_catalog=self._tool_catalog,
            excluded_tools=self._excluded_tools,
        )
        self._sync_shape_runtime_context(shape)
        return shape

    def _sync_shape_runtime_context(
        self,
        shape: _GoogleGcpShapeStub | None = None,
    ) -> None:
        target = self._shape if shape is None else shape
        target.set_tool_availability_overridden(
            getattr(self, "_tool_availability_overridden", False)
        )
        if hasattr(self, "_workspace_root"):
            setattr(target, "_workspace_root", getattr(self, "_workspace_root"))
        if hasattr(self, "_workspace_directory_key"):
            setattr(
                target,
                "_workspace_directory_key",
                getattr(self, "_workspace_directory_key"),
            )


class _GoogleGcpShapeStub(shape.GoogleGcpShapeBase):
    def _default_endpoint_url(
        self, *, require_project: bool, express: bool = False
    ) -> str:
        endpoint = _endpoint_shape(self.shape_name)
        if express:
            return google_gcp_express_endpoint_url(self._settings, endpoint)
        return google_gcp_endpoint_url(
            self._settings, endpoint, require_project=require_project
        )

    def _connect(self, *, allow_api_key: bool) -> None:
        auth = google_gcp_auth(
            self._settings,
            access_token_resolver=self._access_token_resolver,
            allow_api_key=allow_api_key,
        )
        self._auth = auth
        self._endpoint_url = self._endpoint_url_for_auth(
            auth,
            require_project=True,
        )
        headers = json_model_headers()
        headers.update(auth.headers)
        self._headers = headers


class _ToolCallingShape(_GoogleGcpShapeStub):
    """Use the provider's runtime context with a shape-specific result serializer."""

    def _tool_result_serializer(
        self, response: CompletedResponse
    ) -> ToolResultSerializer:
        raise NotImplementedError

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
        if not response.function_calls and self.shape_name != "openai_chat_completions":
            return [], False

        return execute_provider_tool_calls(
            response.function_calls,
            max_workers=max_workers,
            settings=self._settings,
            display=display,
            session_usage=session_usage,
            turn_usage=turn_usage,
            tool_catalog=self._tool_catalog,
            excluded_tools=self._excluded_tools,
            serialize_result=self._tool_result_serializer(response),
            sub_agent_depth=sub_agent_depth,
            parent_context=parent_context,
            tracer=tracer,
            hook_runtime=hook_runtime,
            tool_availability_overridden=self._tool_availability_overridden,
            workspace_root=getattr(self, "_workspace_root", None),
            workspace_directory_key=getattr(self, "_workspace_directory_key", None),
            execute_calls=_execute_tool_calls,
        )


class _ProtocolShape[P: (GeminiGenerateContentProtocol, ChatCompletionsProtocol)](
    _ToolCallingShape
):
    """Keep the shared conversation protocol in sync with the Vertex shape."""

    def __init__(
        self,
        *,
        settings: Settings,
        instructions: str,
        access_token_resolver: Callable[[], str] | None,
        tool_catalog: ToolCatalog,
        excluded_tools: set[str],
    ) -> None:
        super().__init__(
            settings=settings,
            instructions=instructions,
            access_token_resolver=access_token_resolver,
            tool_catalog=tool_catalog,
            excluded_tools=excluded_tools,
        )
        self._protocol = self._build_protocol()
        self._transport = JsonModelTransport()

    def _build_protocol(self) -> P:
        raise NotImplementedError

    def reset_conversation(self) -> None:
        super().reset_conversation()
        self._protocol.reset_conversation()

    def set_previous_response_id(self, response_id: str | None) -> None:
        del response_id
        self._previous_response_id = None

    def get_conversation_checkpoint(self) -> str | None:
        return None

    def restore_messages(self, messages: list[MessageRecord]) -> None:
        super().restore_messages(messages)
        self._protocol.restore_messages(messages)

    def restore_history_items(self, items: list[dict[str, Any]]) -> None:
        super().restore_history_items(items)
        self._protocol.restore_history_items(items)

    def set_system_prompt(self, system_prompt: str) -> None:
        super().set_system_prompt(system_prompt)
        self._protocol.set_system_prompt(system_prompt)

    def set_runtime_settings(self, settings: Settings) -> None:
        super().set_runtime_settings(settings)
        self._protocol.set_runtime_settings(settings)

    def set_excluded_tools(self, excluded_tools: set[str]) -> None:
        self._excluded_tools = default_excluded_tool_names(excluded_tools)
        self._protocol.set_excluded_tools(self._excluded_tools)

    def refresh_tools(self) -> None:
        self._protocol.refresh_tools()


class _GeminiGenerateContentShape(_ProtocolShape[GeminiGenerateContentProtocol]):
    shape_name: ClassVar[GoogleGcpShapeName] = "gemini_generate_content"

    def _build_protocol(self) -> GeminiGenerateContentProtocol:
        return GeminiGenerateContentProtocol(
            self._settings,
            system_prompt=self._instructions,
            excluded_tools=self._excluded_tools,
            tool_catalog=self._tool_catalog,
        )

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
        del session_id
        wait_input = self._protocol.accept_turn(
            user_message=user_message,
            user_input=user_input,
            tool_result_items=tool_result_items,
            steer_user_input=steer_user_input,
        )
        result = self._http_request(
            wait_input=wait_input,
            instructions=instructions or self._protocol.system_prompt,
            display=display,
            tracer=tracer,
        )
        record_response_usage(
            result,
            display=display,
            session_usage=session_usage,
            turn_usage=turn_usage,
        )
        self._protocol.record_response(result)
        self._protocol.render_response(display, result)
        return result

    def _tool_result_serializer(
        self, response: CompletedResponse
    ) -> ToolResultSerializer:
        calls_by_id = {call.call_id: call for call in response.function_calls}
        return lambda result: self._protocol.serialize_tool_result(
            result, calls_by_id.get(result.call_id)
        )

    def _http_request(
        self,
        *,
        wait_input: str | list[dict[str, Any]],
        instructions: str,
        display: DisplayProtocol,
        tracer: RunTracer | None = None,
    ) -> CompletedResponse:
        if not self._endpoint_url or not self._headers:
            self.connect()

        return self._post_with_auth_refresh(
            self._transport,
            JsonRequestSpec(
                provider=self._settings.provider,
                model=self._settings.model,
                url=self._endpoint_url,
                headers=self._headers,
                body=self._protocol.build_request_body(instructions=instructions),
                request_config=self._settings.redacted(),
                wait_input=wait_input,
                timeout=_REQUEST_TIMEOUT_SECS,
                error_policy=JsonErrorPolicy(
                    api_error_label="Google GCP Gemini API error",
                    rate_limit_exhausted_label="Google GCP Gemini rate limit exceeded",
                    overload_exhausted_label="Google GCP Gemini API overloaded",
                    request_failed_label="Google GCP Gemini request failed",
                    normalize_http_error=parse_json_error_body,
                    format_error=json_error_message,
                ),
                sleep=time.sleep,
            ),
            display=display,
            tracer=tracer,
            parse_response=self._protocol.parse_response,
        )


class _OpenAIChatCompletionsShape(_ProtocolShape[ChatCompletionsProtocol]):
    shape_name: ClassVar[GoogleGcpShapeName] = "openai_chat_completions"

    def _build_protocol(self) -> ChatCompletionsProtocol:
        return ChatCompletionsProtocol(
            self._settings,
            system_prompt=self._instructions,
            excluded_tools=self._excluded_tools,
            tool_catalog=self._tool_catalog,
        )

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
        del session_id
        input_value = self._protocol.accept_turn(
            user_message=user_message,
            user_input=user_input,
            tool_result_items=tool_result_items,
            steer_user_input=steer_user_input,
        )
        try:
            result = self._http_request(
                input_value=input_value,
                instructions=instructions or self._protocol.system_prompt,
                display=display,
                tracer=tracer,
            )
        except RuntimeError as exc:
            record_failed_response_usage(
                exc,
                display=display,
                session_usage=session_usage,
                turn_usage=turn_usage,
            )
            raise
        record_response_usage(
            result,
            display=display,
            session_usage=session_usage,
            turn_usage=turn_usage,
        )
        self._protocol.record_response(result)
        self._protocol.render_response(display, result)
        return result

    def _tool_result_serializer(
        self, response: CompletedResponse
    ) -> ToolResultSerializer:
        return self._protocol.serialize_tool_result

    def _http_request(
        self,
        *,
        input_value: str | list[dict[str, Any]],
        instructions: str,
        display: DisplayProtocol,
        tracer: RunTracer | None = None,
    ) -> CompletedResponse:
        if not self._endpoint_url or not self._headers:
            self.connect()

        body = self._protocol.build_request_body(instructions=instructions)
        body["stream"] = False

        return self._post_with_auth_refresh(
            self._transport,
            JsonRequestSpec(
                provider=self._settings.provider,
                model=self._settings.model,
                url=self._endpoint_url,
                headers=self._headers,
                body=body,
                request_config=self._settings.redacted(),
                wait_input=input_value,
                timeout=_REQUEST_TIMEOUT_SECS,
                error_policy=JsonErrorPolicy(
                    api_error_label="Google GCP OpenAI Chat Completions API error",
                    rate_limit_exhausted_label=(
                        "Google GCP OpenAI Chat Completions rate limit exceeded"
                    ),
                    overload_exhausted_label=(
                        "Google GCP OpenAI Chat Completions API overloaded"
                    ),
                    request_failed_label=(
                        "Google GCP OpenAI Chat Completions request failed"
                    ),
                    normalize_http_error=parse_json_error_body,
                    format_error=json_error_message,
                ),
                sleep=time.sleep,
            ),
            display=display,
            tracer=tracer,
            parse_response=self._protocol.parse_response,
            semantic_validator=raise_if_content_filtered,
        )


class _OpenAIResponsesShape(_ToolCallingShape):
    shape_name: ClassVar[GoogleGcpShapeName] = "openai_responses"

    def __init__(
        self,
        *,
        settings: Settings,
        instructions: str,
        access_token_resolver: Callable[[], str] | None,
        tool_catalog: ToolCatalog,
        excluded_tools: set[str],
    ) -> None:
        super().__init__(
            settings=settings,
            instructions=instructions,
            access_token_resolver=access_token_resolver,
            tool_catalog=tool_catalog,
            excluded_tools=excluded_tools,
        )
        self._transport = JsonModelTransport()
        self._tools: list[dict[str, Any]] = []
        self._input_history_items: list[dict[str, Any]] = []
        self.refresh_tools()

    def reset_conversation(self) -> None:
        super().reset_conversation()
        self._input_history_items.clear()

    def set_previous_response_id(self, response_id: str | None) -> None:
        del response_id
        self._previous_response_id = None

    def get_conversation_checkpoint(self) -> str | None:
        return None

    def restore_messages(self, messages: list[MessageRecord]) -> None:
        super().restore_messages(messages)
        self._input_history_items = [
            {"role": message.role, "content": message.content}
            for message in messages
            if message.role in {"user", "assistant"} and message.content
        ]

    def restore_history_items(self, items: list[dict[str, Any]]) -> None:
        super().restore_history_items(items)
        self._input_history_items = _openai_responses_history_items_to_input_items(
            items
        )

    def set_excluded_tools(self, excluded_tools: set[str]) -> None:
        self._excluded_tools = default_excluded_tool_names(excluded_tools)
        self.refresh_tools()

    def set_runtime_settings(self, settings: Settings) -> None:
        super().set_runtime_settings(settings)
        self.refresh_tools()

    def refresh_tools(self) -> None:
        excluded_tools = effective_excluded_tool_names(
            self._settings, self._excluded_tools
        )
        self._tools = _google_gcp_openai_responses_tools(
            self._tool_catalog.get_openai_tool_definitions(
                excluded_names=excluded_tools
            )
        )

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
        del session_id
        _input_items, wait_input, simple_prompt = self._accept_turn(
            user_message=user_message,
            user_input=user_input,
            tool_result_items=tool_result_items,
        )
        result = self._http_request(
            wait_input=wait_input,
            simple_prompt=simple_prompt,
            instructions=instructions or self._instructions,
            display=display,
            tracer=tracer,
        )
        record_response_usage(
            result,
            display=display,
            session_usage=session_usage,
            turn_usage=turn_usage,
        )
        self._record_response(result)
        render_responses_display(display, result)
        return result

    def _tool_result_serializer(
        self, response: CompletedResponse
    ) -> ToolResultSerializer:
        return serialize_function_call_output

    def _accept_turn(
        self,
        *,
        user_message: str | None,
        user_input: UserTurnInput | None,
        tool_result_items: list[dict[str, Any]] | None,
    ) -> tuple[list[dict[str, Any]], str | list[dict[str, Any]], str | None]:
        had_history = bool(self._input_history_items)
        if user_input is None and user_message is not None:
            user_input = UserTurnInput(text=user_message)

        if user_input is not None:
            if user_input.images:
                raise ValueError(
                    "Google GCP xAI Responses image inputs are not enabled "
                    "in this build."
                )
            input_items = [_openai_responses_user_input_item(user_input.text)]
            wait_input: str | list[dict[str, Any]] = user_input.text
            simple_prompt = user_input.text if not had_history else None
        elif tool_result_items is not None:
            input_items = [_clone_json_dict(item) for item in tool_result_items]
            wait_input = input_items
            simple_prompt = None
        else:
            raise ValueError("Either user_input or tool_result_items is required")

        self._input_history_items.extend(_clone_json_dict(item) for item in input_items)
        return input_items, wait_input, simple_prompt

    def _http_request(
        self,
        *,
        wait_input: str | list[dict[str, Any]],
        simple_prompt: str | None,
        instructions: str,
        display: DisplayProtocol,
        tracer: RunTracer | None = None,
    ) -> CompletedResponse:
        if not self._endpoint_url or not self._headers:
            self.connect()

        return self._post_with_auth_refresh(
            self._transport,
            JsonRequestSpec(
                provider=self._settings.provider,
                model=self._settings.model,
                url=self._endpoint_url,
                headers=self._headers,
                body=self._build_request_body(
                    instructions=instructions,
                    simple_prompt=simple_prompt,
                ),
                request_config=self._settings.redacted(),
                wait_input=wait_input,
                timeout=_REQUEST_TIMEOUT_SECS,
                error_policy=JsonErrorPolicy(
                    api_error_label="Google GCP OpenAI Responses API error",
                    rate_limit_exhausted_label=(
                        "Google GCP OpenAI Responses rate limit exceeded"
                    ),
                    overload_exhausted_label=(
                        "Google GCP OpenAI Responses API overloaded"
                    ),
                    request_failed_label="Google GCP OpenAI Responses request failed",
                    normalize_http_error=parse_json_error_body,
                    format_error=json_error_message,
                ),
                sleep=time.sleep,
            ),
            display=display,
            tracer=tracer,
            parse_response=self._parse_response,
            semantic_validator=_validate_google_gcp_openai_responses_response,
        )

    def _build_request_body(
        self,
        *,
        instructions: str | None,
        simple_prompt: str | None = None,
    ) -> dict[str, Any]:
        request_input: str | list[dict[str, Any]]
        if simple_prompt is not None:
            request_input = simple_prompt
        else:
            request_input = [
                _clone_json_dict(item) for item in self._input_history_items
            ]

        body: dict[str, Any] = {
            "model": self._settings.model,
            "input": request_input,
            "max_output_tokens": self._settings.max_tokens,
            "stream": False,
            "store": False,
        }
        if instructions:
            body["instructions"] = instructions
        if self._tools:
            body["tools"] = [_clone_json_dict(tool) for tool in self._tools]
            body["parallel_tool_calls"] = True
        return body

    def _parse_response(self, response_json: dict[str, Any]) -> CompletedResponse:
        return payloads.parse_responses_response(response_json)

    def _record_response(self, response: CompletedResponse) -> None:
        provider_data = response.provider_data
        if not isinstance(provider_data, dict):
            return
        output_items = provider_data.get("history_output_items")
        if not isinstance(output_items, list):
            return
        self._input_history_items.extend(
            _clone_json_dict(item) for item in output_items if isinstance(item, dict)
        )


def _anthropic_message_record_to_message(message: MessageRecord) -> dict[str, Any]:
    return payloads.anthropic_message_record_to_message(message, load_uploaded_image)


def _anthropic_history_item_to_message(item: dict[str, Any]) -> dict[str, Any] | None:
    return payloads.anthropic_history_item_to_message(
        item, _anthropic_message_record_to_message
    )


class _AnthropicMessagesShape(_ToolCallingShape):
    shape_name: ClassVar[GoogleGcpShapeName] = "anthropic_messages"

    def __init__(
        self,
        *,
        settings: Settings,
        instructions: str,
        access_token_resolver: Callable[[], str] | None,
        tool_catalog: ToolCatalog,
        excluded_tools: set[str],
    ) -> None:
        super().__init__(
            settings=settings,
            instructions=instructions,
            access_token_resolver=access_token_resolver,
            tool_catalog=tool_catalog,
            excluded_tools=excluded_tools,
        )
        self._transport = JsonModelTransport()
        self._tools: list[dict[str, Any]] = []
        self._messages: list[dict[str, Any]] = []
        self._endpoint_url = google_gcp_endpoint_url(
            self._settings,
            _endpoint_shape(self.shape_name),
            model=_google_gcp_anthropic_endpoint_model(self._settings.model),
            require_project=False,
        )
        self.refresh_tools()

    def connect(self) -> None:
        auth = google_gcp_auth(
            self._settings,
            access_token_resolver=self._access_token_resolver,
            allow_api_key=self._supports_api_key_auth(),
        )
        self._auth = auth
        self._endpoint_url = self._endpoint_url_for_auth(
            auth,
            require_project=True,
        )
        headers = json_model_headers()
        headers.update(auth.headers)
        self._headers = headers

    def reset_conversation(self) -> None:
        super().reset_conversation()
        self._messages.clear()

    def set_previous_response_id(self, response_id: str | None) -> None:
        del response_id
        self._previous_response_id = None

    def get_conversation_checkpoint(self) -> str | None:
        return None

    def restore_messages(self, messages: list[MessageRecord]) -> None:
        super().restore_messages(messages)
        self._messages = [
            _anthropic_message_record_to_message(message)
            for message in messages
            if _anthropic_message_record_can_restore(message)
        ]

    def restore_history_items(self, items: list[dict[str, Any]]) -> None:
        super().restore_history_items(items)
        self._messages = [
            restored
            for item in items
            if (restored := _anthropic_history_item_to_message(item)) is not None
        ]

    def set_excluded_tools(self, excluded_tools: set[str]) -> None:
        self._excluded_tools = default_excluded_tool_names(excluded_tools)
        self.refresh_tools()

    def set_runtime_settings(self, settings: Settings) -> None:
        super().set_runtime_settings(settings)
        self.refresh_tools()

    def refresh_tools(self) -> None:
        excluded_tools = effective_excluded_tool_names(
            self._settings, self._excluded_tools
        )
        self._tools = self._tool_catalog.get_anthropic_tool_definitions(
            excluded_names=excluded_tools
        )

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
        del session_id
        input_value = self._accept_turn(
            user_message=user_message,
            user_input=user_input,
            tool_result_items=tool_result_items,
        )
        result = self._http_request(
            input_value=input_value,
            system_prompt=instructions or self._instructions,
            display=display,
            tracer=tracer,
        )
        record_response_usage(
            result,
            display=display,
            session_usage=session_usage,
            turn_usage=turn_usage,
        )
        self._record_response(result)
        render_messages_response(display, result)
        return result

    def _tool_result_serializer(
        self, response: CompletedResponse
    ) -> ToolResultSerializer:
        return _anthropic_tool_result_item

    def _accept_turn(
        self,
        *,
        user_message: str | None,
        user_input: UserTurnInput | None,
        tool_result_items: list[dict[str, Any]] | None,
    ) -> str | list[dict[str, Any]]:
        if user_input is None and user_message is not None:
            user_input = UserTurnInput(text=user_message)

        if user_input is not None:
            self._messages.append(
                {
                    "role": "user",
                    "content": _anthropic_user_content_blocks(user_input),
                }
            )
            return user_input.text

        if tool_result_items is not None:
            self._messages.append(
                {
                    "role": "user",
                    "content": [_clone_json_dict(item) for item in tool_result_items],
                }
            )
            return tool_result_items

        raise ValueError("Either user_input or tool_result_items is required")

    def _http_request(
        self,
        *,
        input_value: str | list[dict[str, Any]],
        system_prompt: str | None,
        display: DisplayProtocol,
        tracer: RunTracer | None = None,
    ) -> CompletedResponse:
        if not self._endpoint_url or not self._headers:
            self.connect()

        return self._post_with_auth_refresh(
            self._transport,
            JsonRequestSpec(
                provider=self._settings.provider,
                model=self._settings.model,
                url=self._endpoint_url,
                headers=self._headers,
                body=self._build_request_body(system_prompt=system_prompt),
                request_config=self._settings.redacted(),
                wait_input=input_value,
                timeout=_REQUEST_TIMEOUT_SECS,
                error_policy=JsonErrorPolicy(
                    api_error_label="Google GCP Anthropic Messages API error",
                    rate_limit_exhausted_label=(
                        "Google GCP Anthropic Messages rate limit exceeded"
                    ),
                    overload_exhausted_label=(
                        "Google GCP Anthropic Messages API overloaded"
                    ),
                    request_failed_label=(
                        "Google GCP Anthropic Messages request failed"
                    ),
                    normalize_http_error=normalize_anthropic_http_error,
                    format_error=json_error_message,
                ),
                sleep=time.sleep,
            ),
            display=display,
            tracer=tracer,
            parse_response=self._parse_response,
        )

    def _build_request_body(self, *, system_prompt: str | None) -> dict[str, Any]:
        body: dict[str, Any] = {
            "anthropic_version": _VERTEX_ANTHROPIC_VERSION,
            "max_tokens": self._settings.max_tokens,
            "stream": False,
            "messages": [_clone_json_dict(message) for message in self._messages],
        }
        if self._tools:
            body["tools"] = [_clone_json_dict(tool) for tool in self._tools]
        if system_prompt:
            body["system"] = system_prompt
        return body

    def _endpoint_url_for_settings(self, *, require_project: bool) -> str:
        return google_gcp_endpoint_url(
            self._settings,
            _endpoint_shape(self.shape_name),
            model=_google_gcp_anthropic_endpoint_model(self._settings.model),
            require_project=require_project,
        )

    def _parse_response(self, response_json: dict[str, Any]) -> CompletedResponse:
        return payloads.parse_anthropic_response(response_json)

    def _record_response(self, response: CompletedResponse) -> None:
        provider_data = response.provider_data
        if not isinstance(provider_data, dict):
            return
        content_blocks = provider_data.get("content_blocks")
        if not isinstance(content_blocks, list):
            return
        self._messages.append(
            {
                "role": "assistant",
                "content": [
                    _clone_json_dict(block)
                    for block in content_blocks
                    if isinstance(block, dict)
                ],
            }
        )


_SHAPE_TYPES: dict[GoogleGcpShapeName, type[_GoogleGcpShapeStub]] = {
    "gemini_generate_content": _GeminiGenerateContentShape,
    "openai_chat_completions": _OpenAIChatCompletionsShape,
    "openai_responses": _OpenAIResponsesShape,
    "anthropic_messages": _AnthropicMessagesShape,
}


def google_gcp_shape_for_model(
    model: str,
    *,
    env: Mapping[str, str] | None = None,
) -> GoogleGcpShapeName:
    """Return the Google Cloud provider shape for a model name."""
    source = os.environ if env is None else env
    override = source.get(GOOGLE_GCP_SHAPE_ENV, "").strip().lower()
    if override:
        if override not in GOOGLE_GCP_SHAPES:
            allowed = ", ".join(GOOGLE_GCP_SHAPES)
            raise ValueError(f"{GOOGLE_GCP_SHAPE_ENV} must be one of: {allowed}.")
        return cast(GoogleGcpShapeName, override)

    normalized = model.strip().lower()
    if "grok" in normalized or normalized.startswith("xai/"):
        return "openai_responses"
    if normalized.startswith("claude") or "/claude" in normalized:
        return "anthropic_messages"
    if normalized.startswith("anthropic/"):
        return "anthropic_messages"
    if normalized.startswith("gemini") or "/gemini" in normalized:
        return "gemini_generate_content"
    if normalized.startswith("google/"):
        return "gemini_generate_content"
    if "/" in normalized:
        return "openai_chat_completions"
    return "gemini_generate_content"


def _create_google_gcp_shape(
    shape_name: GoogleGcpShapeName,
    *,
    settings: Settings,
    instructions: str,
    access_token_resolver: Callable[[], str] | None,
    tool_catalog: ToolCatalog,
    excluded_tools: set[str],
) -> _GoogleGcpShapeStub:
    return _SHAPE_TYPES[shape_name](
        settings=settings,
        instructions=instructions,
        access_token_resolver=access_token_resolver,
        tool_catalog=tool_catalog,
        excluded_tools=excluded_tools,
    )


__all__ = [
    "GOOGLE_GCP_SHAPES",
    "GOOGLE_GCP_SHAPE_ENV",
    "GoogleGcpProvider",
    "GoogleGcpShapeName",
    "google_gcp_shape_for_model",
]

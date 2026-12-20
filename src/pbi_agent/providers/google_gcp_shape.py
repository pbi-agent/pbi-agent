"""Shared Vertex shape lifecycle, endpoints and authentication refresh."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import TYPE_CHECKING, Any, ClassVar, Literal, NoReturn, cast

from pbi_agent.config import Settings
from pbi_agent.display.protocol import DisplayProtocol
from pbi_agent.models.messages import (
    CompletedResponse,
    TokenUsage,
    UserTurnInput,
)
from pbi_agent.providers.auth_strategies import (
    GoogleGcpAuth,
)
from pbi_agent.providers.endpoints import (
    GoogleGcpEndpointShape,
)
from pbi_agent.providers.transport import (
    JsonModelTransport,
    JsonRequestSpec,
)
from pbi_agent.session_store import MessageRecord
from pbi_agent.tools.availability import (
    default_excluded_tool_names,
)
from pbi_agent.tools.catalog import ToolCatalog
from pbi_agent.tools.types import ParentContextSnapshot

if TYPE_CHECKING:
    from pbi_agent.hooks.runtime import HookRuntime
    from pbi_agent.observability import RunTracer

GoogleGcpShapeName = Literal[
    "gemini_generate_content",
    "openai_chat_completions",
    "openai_responses",
    "anthropic_messages",
]


class GoogleGcpShapeBase:
    shape_name: ClassVar[GoogleGcpShapeName]

    def __init__(
        self,
        *,
        settings: Settings,
        instructions: str,
        access_token_resolver: Callable[[], str] | None,
        tool_catalog: ToolCatalog,
        excluded_tools: set[str],
    ) -> None:
        self._settings = settings
        self._instructions = instructions
        self._access_token_resolver = access_token_resolver
        self._tool_catalog = tool_catalog
        self._excluded_tools = default_excluded_tool_names(excluded_tools)
        self._tool_availability_overridden = False
        self._endpoint_url = self._default_endpoint_url(require_project=False)
        self._headers: dict[str, str] = {}
        self._auth: GoogleGcpAuth | None = None
        self._previous_response_id: str | None = None
        self._restored_messages: list[MessageRecord] = []
        self._restored_history_items: list[dict[str, Any]] = []

    @property
    def endpoint_url(self) -> str:
        return self._endpoint_url

    @property
    def headers(self) -> dict[str, str]:
        return dict(self._headers)

    def connect(self) -> None:
        self._connect(allow_api_key=self._supports_api_key_auth())

    def _connect(self, *, allow_api_key: bool) -> None:
        raise NotImplementedError

    def close(self) -> None:
        pass

    def reset_conversation(self) -> None:
        self._previous_response_id = None
        self._restored_messages.clear()
        self._restored_history_items.clear()

    def set_previous_response_id(self, response_id: str | None) -> None:
        self._previous_response_id = response_id

    def get_conversation_checkpoint(self) -> str | None:
        return self._previous_response_id

    def restore_messages(self, messages: list[MessageRecord]) -> None:
        self._restored_messages = list(messages)

    def restore_history_items(self, items: list[dict[str, Any]]) -> None:
        self._restored_history_items = list(items)

    def set_system_prompt(self, system_prompt: str) -> None:
        self._instructions = system_prompt

    def set_runtime_settings(self, settings: Settings) -> None:
        self._settings = settings
        self._endpoint_url = self._endpoint_url_for_settings(require_project=False)
        self._headers = {}
        self._auth = None

    def set_excluded_tools(self, excluded_tools: set[str]) -> None:
        self._excluded_tools = default_excluded_tool_names(excluded_tools)
        self.refresh_tools()

    def set_tool_availability_overridden(self, overridden: bool) -> None:
        self._tool_availability_overridden = overridden

    def refresh_tools(self) -> None:
        pass

    def _supports_api_key_auth(self) -> bool:
        return self.shape_name == "gemini_generate_content"

    def _default_endpoint_url(
        self, *, require_project: bool, express: bool = False
    ) -> str:
        raise NotImplementedError

    def _endpoint_url_for_settings(self, *, require_project: bool) -> str:
        return self._default_endpoint_url(require_project=require_project)

    def _endpoint_url_for_auth(
        self,
        auth: GoogleGcpAuth,
        *,
        require_project: bool,
    ) -> str:
        if auth.kind == "api_key" and self.shape_name == "gemini_generate_content":
            return self._default_endpoint_url(
                require_project=require_project, express=True
            )
        return self._endpoint_url_for_settings(require_project=require_project)

    def _post_with_auth_refresh(
        self,
        transport: JsonModelTransport,
        spec: JsonRequestSpec,
        *,
        display: DisplayProtocol,
        tracer: RunTracer | None,
        parse_response: Callable[[dict[str, Any]], CompletedResponse],
        semantic_validator: Callable[[dict[str, Any]], None] | None = None,
    ) -> CompletedResponse:
        try:
            return transport.post(
                spec,
                settings=self._settings,
                display=display,
                tracer=tracer,
                parse_response=parse_response,
                semantic_validator=semantic_validator,
            )
        except RuntimeError as exc:
            if self._should_refresh_cached_bearer_after_error(exc):
                self._headers = {}
                self._auth = None
                self.connect()
            elif self._should_retry_with_bearer_after_api_key_error(exc):
                self._headers = {}
                self._auth = None
                self._connect(allow_api_key=False)
            else:
                raise
            return transport.post(
                replace(spec, url=self._endpoint_url, headers=self._headers),
                settings=self._settings,
                display=display,
                tracer=tracer,
                parse_response=parse_response,
                semantic_validator=semantic_validator,
            )

    def _should_refresh_cached_bearer_after_error(self, exc: RuntimeError) -> bool:
        return bool(
            self._auth is not None
            and self._auth.refreshable
            and is_google_gcp_token_expiry_error(str(exc))
        )

    def _should_retry_with_bearer_after_api_key_error(self, exc: RuntimeError) -> bool:
        return bool(
            self._auth is not None
            and self._auth.kind == "api_key"
            and self.shape_name == "gemini_generate_content"
            and is_google_gcp_api_key_auth_unsupported_error(str(exc))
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
        del (
            user_message,
            user_input,
            tool_result_items,
            instructions,
            session_id,
            display,
            session_usage,
            turn_usage,
            tracer,
        )
        raise_shape_not_implemented(self.shape_name)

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
        del (
            response,
            max_workers,
            display,
            session_usage,
            turn_usage,
            sub_agent_depth,
            parent_context,
            tracer,
        )
        raise_shape_not_implemented(self.shape_name)


def endpoint_shape(shape_name: GoogleGcpShapeName) -> GoogleGcpEndpointShape:
    return cast(GoogleGcpEndpointShape, shape_name)


def is_google_gcp_token_expiry_error(message: str) -> bool:
    normalized = message.lower()
    return (
        "access_token_expired" in normalized
        or "token expired" in normalized
        or "access token expired" in normalized
        or ("unauthenticated" in normalized and "expired" in normalized)
    )


def is_google_gcp_api_key_auth_unsupported_error(message: str) -> bool:
    normalized = message.lower()
    return (
        "access_token_type_unsupported" in normalized
        or "api_key_service_blocked" in normalized
        or "api keys are not supported by this api" in normalized
        or "expected oauth 2 access token" in normalized
        or "expected oauth2 access token" in normalized
    )


def raise_shape_not_implemented(shape_name: GoogleGcpShapeName) -> NoReturn:
    raise NotImplementedError(
        "Google GCP provider shape "
        f"{shape_name!r} is not implemented yet. "
        "Add a dedicated Google GCP shape implementation before routing models "
        "to it."
    )

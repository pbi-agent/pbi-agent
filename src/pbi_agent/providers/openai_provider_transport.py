"""Responses transport loops. Resolve hooks through the provider at call time."""

from __future__ import annotations

import http.client
import json
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from pbi_agent.config import Settings
from pbi_agent.display.protocol import DisplayProtocol
from pbi_agent.models.messages import CompletedResponse
from pbi_agent.providers import openai_provider as api
from pbi_agent.providers import retry as provider_retry
from pbi_agent.providers.streaming import read_response

if TYPE_CHECKING:
    from pbi_agent.observability import RunTracer


@dataclass(repr=False)
class _Attempt:
    settings: Settings
    tracer: RunTracer | None
    url: str
    body: dict[str, Any]
    started: float
    index: int
    headers: dict[str, str]
    websocket: bool

    @classmethod
    def start(
        cls,
        provider: api.OpenAIProvider,
        *,
        websocket: bool,
        body: dict[str, Any],
        input_items: list[dict[str, Any]],
        session_id: str | None,
        tracer: RunTracer | None,
        index: int,
    ) -> _Attempt:
        req_start = time.perf_counter()
        request_auth = api.build_runtime_request_auth(
            provider_kind=provider._settings.provider,
            request_url=provider._chatgpt_backend.websocket_url
            if websocket
            else provider._settings.responses_url,
            auth=provider._settings.auth,
        )
        headers = provider._request_headers(
            request_auth=request_auth,
            session_id=session_id,
            input_items=input_items,
        )
        if not websocket and provider._chatgpt_backend.enabled:
            headers.pop("OpenAI-Beta", None)
            headers["Accept"] = "text/event-stream"
        trace = cls(
            settings=provider._settings,
            tracer=tracer,
            url=request_auth.request_url,
            body=body,
            started=req_start,
            index=index,
            headers=headers,
            websocket=websocket,
        )
        if provider._https_fallback:
            api._trace_provider_request_start(
                **trace.trace_fields(),
                metadata={
                    "attempt": index + 1,
                    "transport": "https",
                    "status": "started",
                },
            )
        return trace

    def trace_fields(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        return dict(
            tracer=self.tracer,
            provider=self.settings.provider,
            model=self.settings.model,
            url=self.url,
            request_config=self.settings.redacted(),
            request_payload=payload
            if payload is not None
            else api._sanitize_request_payload_for_observability(self.body),
        )

    def complete(
        self,
        provider: api.OpenAIProvider,
        response_json: dict[str, Any],
        display: DisplayProtocol,
    ) -> CompletedResponse:
        result = provider._parse_response(response_json)
        metadata: dict[str, Any] = {"attempt": self.index + 1}
        if self.websocket:
            metadata["transport"] = "websocket"
        elif provider._https_fallback:
            metadata["transport"] = "https"
        api._trace_provider_call(
            **self.trace_fields(),
            response_payload=response_json,
            duration_ms=api._duration_ms(self.started),
            usage=result.usage,
            status_code=200,
            success=True,
            metadata=metadata,
        )
        display.wait_stop()
        return result

    def semantic_failure(
        self,
        exc: api._ResponseIncompleteError | api._ResponseFailedError,
        display: DisplayProtocol,
        max_retries: int,
        *,
        websocket_payload: dict[str, Any] | None = None,
    ) -> None:
        incomplete = isinstance(exc, api._ResponseIncompleteError)
        metadata: dict[str, Any] = {"semantic_error": True}
        if self.websocket:
            metadata["transport"] = "websocket"
        if incomplete:
            metadata["incomplete"] = True
        api._trace_provider_call(
            **self.trace_fields(),
            response_payload=exc.payload,
            duration_ms=api._duration_ms(self.started),
            status_code=200,
            success=False,
            error_message=str(exc),
            metadata={"attempt": self.index + 1, **metadata},
        )
        if self.index >= max_retries:
            if (
                self.websocket
                and isinstance(exc, api._ResponseFailedError)
                and exc.retryable
            ):
                return  # The caller falls back to HTTPS.
            display.wait_stop()
            raise RuntimeError(str(exc)) from exc
        if self.websocket and incomplete:
            return
        if not self.websocket:
            metadata["retryable"] = True
        api._trace_provider_retry(
            **self.trace_fields(websocket_payload),
            status_code=200,
            error_message=str(exc),
            attempt=self.index + 1,
            max_retries=max_retries,
            metadata=metadata,
        )


def _refresh_auth(settings: Settings) -> bool:
    if (
        not isinstance(settings.auth, api.OAuthSessionAuth)
        or not settings.auth.refresh_token
    ):
        return False
    settings.auth = api.refresh_runtime_auth(
        provider_kind=settings.provider, auth=settings.auth
    )
    return True


def _wait_for_capacity(
    exc: urllib.error.HTTPError,
    error_payload: dict[str, Any],
    display: DisplayProtocol,
    trace: _Attempt,
    max_retries: int,
    rate_limit_max_retries: int,
) -> int:
    attempt = trace.index
    # Rate limiting
    if exc.code == 429:
        if message := api._usage_limit_message(error_payload):
            display.wait_stop()
            raise provider_retry.UsageLimitReached(message) from None
        if not api._should_retry_rate_limit(error_payload):
            display.wait_stop()
            raise RuntimeError(
                api._format_error_message(
                    "OpenAI Responses API error",
                    error_payload,
                )
            ) from exc
        if attempt >= rate_limit_max_retries:
            display.wait_stop()
            raise RuntimeError(
                api._format_error_message(
                    "OpenAI rate limit exceeded after "
                    f"{rate_limit_max_retries + 1} attempts",
                    error_payload,
                )
            ) from exc
        wait = api._extract_retry_after(exc, attempt)
        display.rate_limit_notice(
            wait_seconds=wait,
            attempt=attempt + 1,
            max_retries=rate_limit_max_retries,
        )
        api._trace_provider_retry(
            **trace.trace_fields(),
            status_code=exc.code,
            error_message=api._format_error_message(
                "OpenAI Responses API error",
                error_payload,
            ),
            attempt=attempt + 1,
            max_retries=rate_limit_max_retries,
            metadata={"retryable": True},
        )
        time.sleep(wait)
        return rate_limit_max_retries
    # Overloaded (503/529)
    else:
        if attempt >= max_retries:
            display.wait_stop()
            raise RuntimeError(
                api._format_error_message(
                    f"OpenAI API overloaded after {max_retries + 1} attempts",
                    error_payload,
                )
            ) from exc
        wait = api._extract_retry_after(exc, attempt)
        display.overload_notice(
            wait_seconds=wait,
            attempt=attempt + 1,
            max_retries=max_retries,
        )
        api._trace_provider_retry(
            **trace.trace_fields(),
            status_code=exc.code,
            error_message=api._format_error_message(
                "OpenAI Responses API error",
                error_payload,
            ),
            attempt=attempt + 1,
            max_retries=max_retries,
            metadata={"retryable": True, "overloaded": True},
        )
        time.sleep(wait)
        return max_retries


def send_http(
    provider: api.OpenAIProvider,
    *,
    request_body: dict[str, Any],
    input_items: list[dict[str, Any]],
    instructions: str,
    session_id: str | None,
    display: DisplayProtocol,
    tracer: RunTracer | None = None,
    is_user_turn: bool = False,
) -> CompletedResponse:
    include_previous_response_id = not is_user_turn
    request_data = json.dumps(request_body).encode("utf-8")

    max_retries = provider._settings.max_retries
    rate_limit_max_retries = max(max_retries, api._RATE_LIMIT_MAX_RETRIES)
    retry_notice_max_retries = max_retries
    last_error: Exception | None = None
    last_error_message: str | None = None
    retried_missing_previous_response = False
    retried_unauthorized_refresh = False
    timeout = (
        api._CHATGPT_WEBSOCKET_IDLE_TIMEOUT_SECS
        if provider._https_fallback
        else api._REQUEST_TIMEOUT_SECS
    )

    for attempt in range(rate_limit_max_retries + 1):
        if attempt > 0:
            display.retry_notice(attempt, retry_notice_max_retries)

        trace = _Attempt.start(
            provider,
            websocket=False,
            body=request_body,
            input_items=input_items,
            session_id=session_id,
            tracer=tracer,
            index=attempt,
        )
        preview = getattr(display, "render_assistant_delta", None)
        keep_preview = False
        try:
            req = urllib.request.Request(
                trace.url,
                data=request_data,
                headers=trace.headers,
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                provider._chatgpt_backend.capture_response_headers(resp)
                response_json = read_response(
                    resp, provider._parse_http_stream, preview or (lambda _: None)
                )

            try:
                api._raise_if_response_failed(response_json)
            except (api._ResponseIncompleteError, api._ResponseFailedError) as exc:
                last_error = exc
                last_error_message = str(exc)
                trace.semantic_failure(exc, display, max_retries)
                if (
                    isinstance(exc, api._ResponseFailedError)
                    and not exc.retryable
                    and provider._previous_response_id
                    and not is_user_turn
                ):
                    request_body = provider._rebuild_chatgpt_websocket_request_without_previous_response(
                        input_items=input_items,
                        instructions=instructions,
                        session_id=session_id,
                    )
                retry_notice_max_retries = max_retries
                continue
            result = trace.complete(provider, response_json, display)
            keep_preview = bool(result.assistant_messages)
            return result
        except urllib.error.HTTPError as exc:
            error_body = api._read_error_body(exc)
            error_payload = api._normalize_http_error(exc, error_body)
            api._trace_provider_call(
                **trace.trace_fields(),
                response_payload=error_payload or {"body": error_body},
                duration_ms=api._duration_ms(trace.started),
                status_code=exc.code,
                success=False,
                error_message=api._format_error_message(
                    "OpenAI Responses API error",
                    error_payload,
                ),
                metadata={"attempt": attempt + 1},
            )

            if (
                exc.code == 401
                and not retried_unauthorized_refresh
                and _refresh_auth(provider._settings)
            ):
                retried_unauthorized_refresh = True
                continue

            if exc.code == 429 or provider_retry.is_overload_http_status(exc.code):
                retry_notice_max_retries = _wait_for_capacity(
                    exc,
                    error_payload,
                    display,
                    trace,
                    max_retries,
                    rate_limit_max_retries,
                )
                continue
            # Server errors -- retry shared transient statuses
            if provider_retry.is_retryable_http_status(exc.code):
                last_error = exc
                last_error_message = api._format_error_message(
                    "OpenAI Responses API error",
                    error_payload,
                )
                if attempt >= max_retries:
                    break
                retry_notice_max_retries = max_retries
                api._trace_provider_retry(
                    **trace.trace_fields(),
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
                and provider._previous_response_id
                and provider._restored_input_items
                and api._should_retry_missing_previous_response(error_payload)
            ):
                provider._previous_response_id = None
                provider._branch_response_id = None
                retry_input_items = (
                    [*provider._restored_input_items, *provider._turn_input_items]
                    if provider._turn_input_items
                    else input_items
                )
                request_body = provider._build_request_body(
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
                api._format_error_message("OpenAI Responses API error", error_payload)
            ) from exc
        except (
            http.client.IncompleteRead,
            TimeoutError,
            ConnectionError,
            urllib.error.URLError,
        ) as exc:
            last_error = exc
            api._trace_provider_call(
                **trace.trace_fields(),
                response_payload={"error": str(exc)},
                duration_ms=api._duration_ms(trace.started),
                success=False,
                error_message=str(exc),
                metadata={"attempt": attempt + 1},
            )
            if attempt >= max_retries:
                break
            retry_notice_max_retries = max_retries
            api._trace_provider_retry(
                **trace.trace_fields(),
                status_code=None,
                error_message=str(exc),
                attempt=attempt + 1,
                max_retries=max_retries,
                metadata={"retryable": True},
            )
            continue
        finally:
            if preview and not keep_preview:
                preview(None)
    display.wait_stop()
    if last_error is not None:
        raise RuntimeError(
            last_error_message
            or f"OpenAI request failed after {max_retries + 1} attempts: {last_error}"
        ) from last_error
    raise RuntimeError("OpenAI request failed after retries.")


def _read_websocket_response(
    events: Iterable[dict[str, Any]],
    display: DisplayProtocol,
    trace: _Attempt,
    provider: api.OpenAIProvider,
) -> CompletedResponse:
    preview = getattr(display, "render_assistant_delta", None)
    try:
        response = api._parse_stream_events(events, on_text=preview)
        api._raise_if_response_failed(response)
        result = trace.complete(provider, response, display)
        if preview is not None and not result.assistant_messages:
            preview(None)
        return result
    except BaseException:
        # A retry starts a new response, never append to an abandoned preview.
        if preview is not None:
            preview(None)
        raise


def send_websocket(
    provider: api.OpenAIProvider,
    *,
    sleep_backoff: Callable[[int], None],
    request_body: dict[str, Any],
    input_items: list[dict[str, Any]],
    instructions: str,
    session_id: str | None,
    display: DisplayProtocol,
    tracer: RunTracer | None = None,
    is_user_turn: bool = False,
) -> CompletedResponse | None:
    """Return None only when the caller should replay this request over HTTPS."""
    max_retries = provider._settings.max_retries
    rate_limit_max_retries = max(max_retries, api._RATE_LIMIT_MAX_RETRIES)
    retry_notice_max_retries = max_retries
    retried_unauthorized_refresh = False
    retried_missing_previous_response = False
    last_error: Exception | None = None
    last_error_message: str | None = None

    for attempt in range(rate_limit_max_retries + 1):
        if attempt > 0:
            display.retry_notice(attempt, retry_notice_max_retries)
        trace = _Attempt.start(
            provider,
            websocket=True,
            body=request_body,
            input_items=input_items,
            session_id=session_id,
            tracer=tracer,
            index=attempt,
        )
        try:
            sanitized_request_payload = api._sanitize_request_payload_for_observability(
                request_body
            )
            api._trace_provider_request_start(
                **trace.trace_fields(sanitized_request_payload),
                metadata={
                    "attempt": attempt + 1,
                    "transport": "websocket",
                    "status": "started",
                    "connect_timeout_secs": api._CHATGPT_WEBSOCKET_CONNECT_TIMEOUT_SECS,
                    "idle_timeout_secs": api._CHATGPT_WEBSOCKET_IDLE_TIMEOUT_SECS,
                    "request_timeout_secs": api._CHATGPT_WEBSOCKET_REQUEST_TIMEOUT_SECS,
                },
            )
            events = provider._chatgpt_backend.send_websocket_request(
                request_body=request_body,
                headers=trace.headers,
                connect_timeout=api._CHATGPT_WEBSOCKET_CONNECT_TIMEOUT_SECS,
                idle_timeout=api._CHATGPT_WEBSOCKET_IDLE_TIMEOUT_SECS,
                request_timeout=api._CHATGPT_WEBSOCKET_REQUEST_TIMEOUT_SECS,
            )
            try:
                return _read_websocket_response(events, display, trace, provider)
            except (api._ResponseIncompleteError, api._ResponseFailedError) as exc:
                last_error = exc
                last_error_message = str(exc)
                trace.semantic_failure(
                    exc,
                    display,
                    max_retries,
                    websocket_payload=sanitized_request_payload,
                )
                if attempt >= max_retries:
                    return None
                if provider._previous_response_id and not is_user_turn:
                    request_body = provider._rebuild_chatgpt_websocket_request_without_previous_response(
                        input_items=input_items,
                        instructions=instructions,
                        session_id=session_id,
                    )
                retry_notice_max_retries = max_retries
                continue
        except api.ChatGPTCodexWebSocketError as exc:
            last_error = exc
            error_payload = exc.payload or {"error": {"message": str(exc)}}
            last_error_message = api._format_error_message(
                "OpenAI Responses WebSocket error",
                error_payload,
            )
            api._trace_provider_call(
                **trace.trace_fields(),
                response_payload=error_payload,
                duration_ms=api._duration_ms(trace.started),
                status_code=exc.status,
                success=False,
                error_message=str(exc),
                metadata={"attempt": attempt + 1, "transport": "websocket"},
            )

            if (
                exc.status == 401
                and not retried_unauthorized_refresh
                and _refresh_auth(provider._settings)
            ):
                retried_unauthorized_refresh = True
                continue

            if (
                exc.previous_response_not_found
                or (
                    exc.invalid_previous_response_id
                    and request_body.get("previous_response_id")
                )
            ) and not retried_missing_previous_response:
                request_body = provider._rebuild_chatgpt_websocket_request_without_previous_response(
                    input_items=input_items,
                    instructions=instructions,
                    session_id=session_id,
                )
                retried_missing_previous_response = True
                retry_notice_max_retries = max_retries
                continue

            if exc.status in {200, 413, 426} or exc.message_too_large:
                return None
            # Proxies may refuse only the upgrade; error events stay terminal.
            if (
                exc.upgrade_rejected
                and not exc.retryable
                and exc.status not in {401, 429}
            ):
                return None
            if exc.status == 429:
                if message := api._usage_limit_message(error_payload):
                    display.wait_stop()
                    raise provider_retry.UsageLimitReached(message) from None
                if not exc.connection_limit:
                    display.wait_stop()
                    raise RuntimeError(last_error_message) from exc
            if exc.status == 503:
                wait = api._extract_retry_after(exc, attempt)
                if attempt >= max_retries:
                    time.sleep(wait)
                    return None
                retry_notice_max_retries = max_retries
                display.overload_notice(
                    wait_seconds=wait,
                    attempt=attempt + 1,
                    max_retries=max_retries,
                )
                time.sleep(wait)
                continue

            if exc.status == 429 or exc.retryable:
                if attempt >= max_retries:
                    return None
                api._trace_provider_retry(
                    **trace.trace_fields(sanitized_request_payload),
                    status_code=exc.status,
                    error_message=str(exc),
                    attempt=attempt + 1,
                    max_retries=max_retries,
                    metadata={
                        "transport": "websocket",
                        "retryable": True,
                        **({"connection_limit": True} if exc.status == 429 else {}),
                    },
                )
                if provider._previous_response_id and not is_user_turn:
                    request_body = provider._rebuild_chatgpt_websocket_request_without_previous_response(
                        input_items=input_items,
                        instructions=instructions,
                        session_id=session_id,
                    )
                retry_notice_max_retries = max_retries
                if exc.status != 429:
                    sleep_backoff(attempt)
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

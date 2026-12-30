"""Responses transport loops. Resolve hooks through the provider at call time."""

from __future__ import annotations

import http.client
import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from pbi_agent.config import Settings
from pbi_agent.display.protocol import DisplayProtocol
from pbi_agent.models.messages import CompletedResponse
from pbi_agent.providers import chatgpt_https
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

    @classmethod
    def start(
        cls,
        provider: api.OpenAIProvider,
        *,
        body: dict[str, Any],
        input_items: list[dict[str, Any]],
        session_id: str | None,
        tracer: RunTracer | None,
        index: int,
    ) -> _Attempt:
        req_start = time.perf_counter()
        request_auth = api.build_runtime_request_auth(
            provider_kind=provider._settings.provider,
            request_url=provider._settings.responses_url,
            auth=provider._settings.auth,
        )
        headers = provider._request_headers(
            request_auth=request_auth,
            session_id=session_id,
            input_items=input_items,
        )
        trace = cls(
            settings=provider._settings,
            tracer=tracer,
            url=request_auth.request_url,
            body=body,
            started=req_start,
            index=index,
            headers=headers,
        )
        if provider._chatgpt_backend.enabled:
            api._trace_provider_request_start(
                **trace.trace_fields(),
                metadata={
                    "attempt": index + 1,
                    "transport": "https",
                    "status": "started",
                },
            )
        return trace

    def trace_fields(self) -> dict[str, Any]:
        return dict(
            tracer=self.tracer,
            provider=self.settings.provider,
            model=self.settings.model,
            url=self.url,
            request_config=self.settings.redacted(),
            request_payload=api._sanitize_request_payload_for_observability(self.body),
        )

    def complete(
        self,
        provider: api.OpenAIProvider,
        response_json: dict[str, Any],
        display: DisplayProtocol,
    ) -> CompletedResponse:
        result = provider._parse_response(response_json)
        metadata: dict[str, Any] = {"attempt": self.index + 1}
        if provider._chatgpt_backend.enabled:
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
    ) -> None:
        incomplete = isinstance(exc, api._ResponseIncompleteError)
        metadata: dict[str, Any] = {"semantic_error": True}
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
            display.wait_stop()
            raise RuntimeError(str(exc)) from exc
        metadata["retryable"] = True
        api._trace_provider_retry(
            **self.trace_fields(),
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


@dataclass
class _Failure:
    message: str
    payload: dict[str, Any]
    status: int | None = None
    delay: float | None = None
    retryable: bool = True


_TERMINAL_ERRORS = {
    "insufficient_quota",
    "credit_balance_exhausted",
    "usage_not_included",
    "usage_limit_reached",
    "budget_reached",
    "api_key_spend_limit_exceeded",
    "project_spend_limit_exceeded",
    "organization_spend_limit_exceeded",
    "context_length_exceeded",
    "invalid_prompt",
    "invalid_request_error",
    "content_policy_violation",
    "misalignment_policy_violation",
    "inference_hook_denied",
    "cyber_policy",
    "bio_policy",
    "daybreak_red_strong_session_required",
    "invalid_access_program",
    "unsupported_access_program",
    "access_program_not_enabled",
    "authentication_error",
    "permission_error",
    "model_not_found",
    "invalid_api_key",
}


def _error_kinds(error: dict[str, Any]) -> set[str]:
    return {str(error.get(k, "")).strip().lower() for k in ("code", "type")}


def _http_failure(result: chatgpt_https.HttpFailure) -> _Failure:
    error = result.error
    payload = api._normalize_http_error(error, result.body)
    delay = chatgpt_https.retry_after(error.headers)
    retryable = 500 <= error.code < 600
    if error.code == 429:
        retryable = (
            delay is not None
            and api._should_retry_rate_limit(payload)
            and not _error_kinds(payload["error"]) & _TERMINAL_ERRORS
        )
    return _Failure(
        api._format_error_message("OpenAI Responses API error", payload),
        payload,
        error.code,
        delay,
        retryable,
    )


def _stream_failure(
    exc: api._ResponseIncompleteError | api._ResponseFailedError,
) -> _Failure:
    payload = exc.payload
    response = payload.get("response")
    error = (response if isinstance(response, dict) else payload).get("error")
    error = error if isinstance(error, dict) else {}
    delay = chatgpt_https.retry_after(error.get("headers"))
    if delay is None:
        delay = chatgpt_https.retry_after(payload.get("headers"))
    kinds = _error_kinds(error)
    if kinds & _TERMINAL_ERRORS:
        retryable = False
    elif isinstance(exc, api._ResponseIncompleteError):
        retryable = exc.reason == "content_filter"
    elif kinds & {"server_is_overloaded", "policy_capacity_unavailable"}:
        retryable = delay is not None
    elif kinds & {"rate_limit_exceeded", "slow_down"}:
        if delay is None:
            delay = chatgpt_https.rate_limit_delay(str(error.get("message", "")))
        retryable = True
    else:
        retryable = payload.get("type") == "response.failed" or bool(
            kinds
            & (
                provider_retry.RETRYABLE_SEMANTIC_ERROR_CODES
                | {"timeout", "content_filter", "rate_limit_error"}
            )
        )
    return _Failure(str(exc), payload, 200, delay, retryable)


def _chatgpt_attempt(
    reader: chatgpt_https.ResponseReader,
    provider: api.OpenAIProvider,
    trace: _Attempt,
    display: DisplayProtocol,
) -> CompletedResponse | _Failure:
    preview = getattr(display, "render_assistant_delta", None)
    keep_preview = False
    try:
        try:
            result = reader.read(
                provider._chatgpt_backend.capture_response_headers,
                provider._parse_http_stream,
                preview or (lambda _: None),
            )
        except chatgpt_https.TransportFailure as exc:
            return _Failure(str(exc), {"error": str(exc)}, retryable=exc.retryable)
        except (TimeoutError, ConnectionError) as exc:
            return _Failure(str(exc), {"error": str(exc)})
        if isinstance(result, chatgpt_https.HttpFailure):
            return _http_failure(result)
        try:
            if result.get("type") == "response.failed":
                result = {**result, "status": "failed"}
            api._raise_if_response_failed(result)
        except (api._ResponseIncompleteError, api._ResponseFailedError) as exc:
            return _stream_failure(exc)
        completed = trace.complete(provider, result, display)
        keep_preview = bool(completed.assistant_messages)
        return completed
    finally:
        if preview and not keep_preview:
            preview(None)


def send_chatgpt(
    provider: api.OpenAIProvider,
    *,
    request_body: dict[str, Any],
    input_items: list[dict[str, Any]],
    session_id: str | None,
    display: DisplayProtocol,
    tracer: RunTracer | None,
) -> CompletedResponse:
    settings = provider._settings
    budget = chatgpt_https.RetryBudget(min(settings.max_retries, 100))
    data = json.dumps(request_body).encode("utf-8")
    refreshed = False
    index = 0
    while True:
        trace = _Attempt.start(
            provider,
            body=request_body,
            input_items=input_items,
            session_id=session_id,
            tracer=tracer,
            index=index,
        )
        index += 1
        request = urllib.request.Request(
            trace.url, data=data, headers=trace.headers, method="POST"
        )
        reader = chatgpt_https.ResponseReader(request, api._CHATGPT_IDLE_TIMEOUT_SECS)
        failure = _chatgpt_attempt(reader, provider, trace, display)
        if not isinstance(failure, _Failure):
            return failure

        stream = reader.opened or failure.status == 429
        metadata = {
            "attempt": index,
            "transport": "https",
            "layer": "stream" if stream else "http",
        }
        api._trace_provider_call(
            **trace.trace_fields(),
            response_payload=failure.payload,
            duration_ms=api._duration_ms(trace.started),
            status_code=failure.status,
            success=False,
            error_message=failure.message,
            metadata=metadata,
        )
        if failure.status == 401 and not refreshed and _refresh_auth(settings):
            refreshed = True
            continue
        if message := api._usage_limit_message(failure.payload):
            display.wait_stop()
            raise provider_retry.UsageLimitReached(message)
        retry = budget.take(stream=stream) if failure.retryable else None
        if retry is None:
            display.wait_stop()
            raise RuntimeError(failure.message)
        attempt, limit = retry
        _wait_for_chatgpt_retry(failure, trace, display, metadata, attempt, limit)


def _wait_for_chatgpt_retry(
    failure: _Failure,
    trace: _Attempt,
    display: DisplayProtocol,
    metadata: dict[str, Any],
    attempt: int,
    limit: int,
) -> None:
    delay = (
        failure.delay
        if failure.delay is not None
        else chatgpt_https.backoff(attempt - 1)
    )
    api._trace_provider_retry(
        **trace.trace_fields(),
        status_code=failure.status,
        error_message=failure.message,
        attempt=attempt,
        max_retries=limit,
        metadata={**metadata, "retryable": True, "delay": delay},
    )
    if failure.status == 429:
        display.rate_limit_notice(
            wait_seconds=delay, attempt=attempt, max_retries=limit
        )
    elif failure.status in {503, 529}:
        display.overload_notice(wait_seconds=delay, attempt=attempt, max_retries=limit)
    display.retry_notice(attempt, limit)
    _wait_interruptibly(display, delay)


def _wait_interruptibly(display: DisplayProtocol, delay: float) -> None:
    from pbi_agent.agent.session.shared import (
        SessionTurnInterrupted,
        interrupt_requested,
    )

    if not callable(getattr(display, "interrupt_requested", None)):
        time.sleep(delay)
        return
    while True:
        if interrupt_requested(display):
            display.wait_stop()
            raise SessionTurnInterrupted()
        if delay <= 0:
            return
        interval = min(delay, 0.25)
        time.sleep(interval)
        delay -= interval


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
    timeout = api._REQUEST_TIMEOUT_SECS

    for attempt in range(rate_limit_max_retries + 1):
        if attempt > 0:
            display.retry_notice(attempt, retry_notice_max_retries)

        trace = _Attempt.start(
            provider,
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
                    request_body = provider._rebuild_request_without_previous_response(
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

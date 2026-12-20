"""OpenAI Responses failure classification, retry policy and trace adapters."""

from __future__ import annotations

import urllib.error
from typing import Any

from pbi_agent.models.messages import TokenUsage
from pbi_agent.providers import retry as provider_retry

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


def raise_if_response_failed(response_json: dict[str, Any]) -> None:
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


def _format_response_failed_message(code: str, message: str) -> str:
    return f"OpenAI response failed ({code}): {message}"


def read_error_body(exc: urllib.error.HTTPError) -> str:
    return provider_retry.read_error_body(exc)


def normalize_http_error(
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


def format_error_message(prefix: str, error_payload: dict[str, Any]) -> str:
    return provider_retry.format_error_message(prefix, error_payload)


def usage_limit_message(payload: dict[str, Any]) -> str | None:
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


def should_retry_rate_limit(error_payload: dict[str, Any]) -> bool:
    return provider_retry.should_retry_rate_limit(error_payload)


def should_retry_missing_previous_response(error_payload: dict[str, Any]) -> bool:
    error = error_payload.get("error")
    if not isinstance(error, dict):
        return False
    message = error.get("message")
    if not isinstance(message, str):
        return False
    normalized = message.strip().lower()
    return "previous response with id" in normalized and "not found" in normalized


def extract_retry_after(exc: Any, attempt: int) -> float:
    return provider_retry.retry_after_seconds(exc, attempt)


def duration_ms(started_at: float) -> int:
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


def trace_provider_call(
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


def trace_provider_request_start(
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


def trace_provider_retry(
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

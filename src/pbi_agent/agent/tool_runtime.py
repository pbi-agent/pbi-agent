from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from contextvars import copy_context
from dataclasses import dataclass, replace
from typing import Any

from pbi_agent.hooks.schemas import HookEventName
from pbi_agent.media import data_url_for_image
from pbi_agent.models.messages import ImageAttachment, ToolCall
from pbi_agent.tools.catalog import ToolCatalog
from pbi_agent.tools.consent import require_consent
from pbi_agent.tools.model_output import render_error, render_tool_output
from pbi_agent.tools.registry import get_tool_handler, get_tool_spec
from pbi_agent.tools.types import ToolContext, ToolOutput, ToolResult
from pbi_agent.web.uploads import store_image_attachment

_log = logging.getLogger(__name__)


@dataclass(slots=True)
class ToolExecutionBatch:
    results: list[ToolResult]
    had_errors: bool = False


@dataclass(slots=True)
class _PreToolHookOutcome:
    arguments: dict[str, Any]
    context_text: str | None = None
    blocked_result: ToolResult | None = None
    block_message: str | None = None


@dataclass(slots=True)
class _HookedToolResult:
    result: ToolResult
    attachment_count: int


def execute_tool_calls(
    calls: list[ToolCall],
    *,
    max_workers: int,
    context: ToolContext | None = None,
    on_result: Callable[[ToolCall, ToolResult], None] | None = None,
) -> ToolExecutionBatch:
    if not calls:
        return ToolExecutionBatch(results=[], had_errors=False)

    if context is not None and len(calls) > 1:
        context = replace(context, child_claims={})
    tool_catalog = context.tool_catalog if context is not None else None

    if len(calls) == 1 or max_workers == 1:
        return _execute_tool_calls_serially(
            calls, tool_catalog=tool_catalog, context=context, on_result=on_result
        )

    worker_count = max_workers
    while worker_count > 1:
        try:
            return _execute_tool_calls_parallel(
                calls,
                max_workers=worker_count,
                tool_catalog=tool_catalog,
                context=context,
                on_result=on_result,
            )
        except ToolThreadStartError as exc:
            next_worker_count = worker_count - 1
            if next_worker_count > 1:
                _log.warning(
                    "Retrying tool execution with %d workers after thread start "
                    "failure: %s",
                    next_worker_count,
                    exc,
                )
            else:
                _log.warning(
                    "Falling back to serial tool execution after thread start "
                    "failure: %s",
                    exc,
                )
            worker_count = next_worker_count

    return _execute_tool_calls_serially(
        calls, tool_catalog=tool_catalog, context=context, on_result=on_result
    )


def _execute_tool_calls_serially(
    calls: list[ToolCall],
    *,
    tool_catalog: ToolCatalog | None,
    context: ToolContext | None,
    on_result: Callable[[ToolCall, ToolResult], None] | None,
) -> ToolExecutionBatch:
    results: list[ToolResult] = []
    previous: dict[str, ToolResult] = {}
    for call in calls:
        result = _execute_after(
            previous.get(call.name), call, tool_catalog=tool_catalog, context=context
        )
        if _is_ordered(call, tool_catalog):
            previous[call.name] = result
        results.append(result)
        if on_result is not None:
            on_result(call, result)
    return ToolExecutionBatch(
        results=results, had_errors=any(r.is_error for r in results)
    )


def _execute_tool_calls_parallel(
    calls: list[ToolCall],
    *,
    max_workers: int,
    tool_catalog: ToolCatalog | None,
    context: ToolContext | None,
    on_result: Callable[[ToolCall, ToolResult], None] | None,
) -> ToolExecutionBatch:
    results: list[ToolResult | None] = [None] * len(calls)
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        try:
            _warm_executor(executor, max_workers)
        except RuntimeError as exc:
            if _is_thread_start_failure(exc):
                raise ToolThreadStartError(str(exc)) from exc
            raise
        futures: dict[Future[ToolResult], tuple[int, ToolCall]] = {}
        # Workers take jobs in submission order, so a job that waits for the
        # previous call of its tool never holds the worker that call needs.
        previous: dict[str, Future[ToolResult]] = {}
        for idx, call in enumerate(calls):
            future = executor.submit(
                copy_context().run,
                _execute_after,
                previous.get(call.name),
                call,
                tool_catalog,
                context,
            )
            futures[future] = (idx, call)
            if _is_ordered(call, tool_catalog):
                previous[call.name] = future
        for future in as_completed(futures):
            idx, call = futures[future]
            result = future.result()
            results[idx] = result
            if on_result is not None:
                on_result(call, result)

    ordered_results = [result for result in results if result is not None]
    return ToolExecutionBatch(
        results=ordered_results,
        had_errors=any(result.is_error for result in ordered_results),
    )


def _warm_executor(executor: ThreadPoolExecutor, max_workers: int) -> None:
    release = threading.Event()
    futures = []
    try:
        for _ in range(max_workers):
            futures.append(executor.submit(_executor_warmup_wait, release))
    finally:
        release.set()
    for future in futures:
        future.result()


def _executor_warmup_wait(release: threading.Event) -> None:
    release.wait()


def to_function_call_output_items(
    results: list[ToolResult],
    calls: list[ToolCall] | None = None,
    *,
    image_detail: str | None = None,
) -> list[dict[str, Any]]:
    calls_by_id = {call.call_id: call for call in calls or []}
    items: list[dict[str, Any]] = []
    for result in results:
        output: str | list[dict[str, Any]] = result.output
        if result.attachments:
            output = [{"type": "input_text", "text": result.output}]
            for attachment in result.attachments:
                output.append(
                    {
                        "type": "input_image",
                        "image_url": data_url_for_image(attachment),
                        **({"detail": image_detail} if image_detail else {}),
                    }
                )
        call = calls_by_id.get(result.call_id)
        item_type = (
            "custom_tool_call_output"
            if call is not None and call.kind == "custom"
            else "function_call_output"
        )
        item: dict[str, Any] = {
            "type": item_type,
            "call_id": result.call_id,
            "output": output,
        }
        items.append(item)
    return items


def _is_ordered(call: ToolCall, tool_catalog: ToolCatalog | None) -> bool:
    spec = tool_catalog.get_spec(call.name) if tool_catalog is not None else None
    return spec is not None and spec.ordered


def _execute_after(
    previous: Future[ToolResult] | ToolResult | None,
    call: ToolCall,
    tool_catalog: ToolCatalog | None = None,
    context: ToolContext | None = None,
) -> ToolResult:
    """Execute a call once the previous one of its ordered tool succeeded."""
    if isinstance(previous, Future):
        previous = previous.result()
    if previous is not None and previous.is_error:
        return _error_result(
            call, "skipped", f"An earlier {call.name} call in this batch failed."
        )
    return _execute_one_tool_call(call, tool_catalog, context)


def _execute_one_tool_call(
    call: ToolCall,
    tool_catalog: ToolCatalog | None = None,
    context: ToolContext | None = None,
) -> ToolResult:
    start = time.monotonic()
    tracer = context.tracer if context is not None else None
    _log.debug("Starting tool call %s (%s)", call.call_id, call.name)
    if context is not None and call.name in context.disabled_tool_names:
        result = _error_result(
            call,
            "disabled_tool",
            f"Tool '{call.name}' is disabled for this run.",
        )
        _log_tool_call(
            tracer=tracer,
            call=call,
            output_payload=result.output,
            duration_ms=_duration_ms(start),
            success=False,
            error_message=f"Tool '{call.name}' is disabled for this run.",
        )
        return result
    handler = (
        tool_catalog.get_handler(call.name) if tool_catalog is not None else None
    ) or get_tool_handler(call.name)
    spec = (tool_catalog.get_spec(call.name) if tool_catalog is not None else None) or (
        get_tool_spec(call.name)
    )
    if handler is None:
        result = _error_result(
            call, "unknown_tool", f"Tool '{call.name}' is not registered."
        )
        _log_tool_call(
            tracer=tracer,
            call=call,
            output_payload=result.output,
            duration_ms=_duration_ms(start),
            success=False,
            error_message=f"Tool '{call.name}' is not registered.",
        )
        _log.debug(
            "Finished tool call %s (%s) in %.3fs with error",
            call.call_id,
            call.name,
            time.monotonic() - start,
        )
        return result

    args_or_error = _normalize_arguments(call.arguments)
    if isinstance(args_or_error, str):
        result = _error_result(call, "invalid_arguments", args_or_error)
        _log_tool_call(
            tracer=tracer,
            call=call,
            output_payload=result.output,
            duration_ms=_duration_ms(start),
            success=False,
            error_message=args_or_error,
        )
        _log.debug(
            "Finished tool call %s (%s) in %.3fs with error",
            call.call_id,
            call.name,
            time.monotonic() - start,
        )
        return result

    pre_hook_outcome = _run_pre_tool_hooks(
        call=call,
        arguments=args_or_error,
        context=context,
        tracer=tracer,
    )
    if pre_hook_outcome.blocked_result is not None:
        _log_tool_call(
            tracer=tracer,
            call=call,
            output_payload=pre_hook_outcome.blocked_result.output,
            duration_ms=_duration_ms(start),
            success=False,
            error_message=pre_hook_outcome.block_message,
            metadata={"hook_blocked": True},
        )
        return pre_hook_outcome.blocked_result
    arguments = pre_hook_outcome.arguments

    try:
        tool_context = _tool_context_for_call(context, call_id=call.call_id)
        require_consent(call.name, tool_context)
        output = handler(arguments, tool_context)
        attachments = []
        trace_metadata: dict[str, Any] = {}
        display_metadata = dict(tool_context.display_metadata)
        if isinstance(output, ToolOutput):
            is_error = output.is_error
            result_payload = output.result
            attachments = list(output.attachments)
            display_metadata.update(output.display_metadata)
            trace_metadata.update(output.trace_metadata)
        else:
            result_payload = output
            is_error = isinstance(output, dict) and bool(output.get("error"))
        output_text = render_tool_output(result_payload, spec=spec, is_error=is_error)
        result = ToolResult(
            call_id=call.call_id,
            output=output_text,
            is_error=is_error,
            attachments=attachments,
            display_metadata=display_metadata,
            payload={"ok": not is_error, "result": result_payload},
        )
        hooked_result = _apply_tool_hooks_to_result(
            call=call,
            arguments=arguments,
            result=result,
            pre_hook_context=pre_hook_outcome.context_text,
            context=context,
            tracer=tracer,
        )
        result = hooked_result.result
        if hooked_result.attachment_count:
            result.image_upload_ids = _save_images(result.attachments)
            trace_metadata["image_upload_ids"] = result.image_upload_ids
        _log_tool_call(
            tracer=tracer,
            call=call,
            output_payload=result.output,
            duration_ms=_duration_ms(start),
            success=not result.is_error,
            error_message=result.output if result.is_error else None,
            metadata={
                **trace_metadata,
                "attachment_count": hooked_result.attachment_count,
            },
        )
        _log.debug(
            "Finished tool call %s (%s) in %.3fs",
            call.call_id,
            call.name,
            time.monotonic() - start,
        )
        return result
    except Exception as exc:
        result = _error_result(call, "tool_execution_failed", str(exc))
        _log_tool_call(
            tracer=tracer,
            call=call,
            output_payload=result.output,
            duration_ms=_duration_ms(start),
            success=False,
            error_message=str(exc),
        )
        _log.debug(
            "Finished tool call %s (%s) in %.3fs with exception: %s",
            call.call_id,
            call.name,
            time.monotonic() - start,
            exc,
        )
        return result


def _save_images(images: list[ImageAttachment]) -> list[str]:
    """Store images, so the chat and later turns can still show them."""
    upload_ids: list[str] = []
    for image in images:
        try:
            upload_ids.append(store_image_attachment(image).upload_id)
        except OSError:
            _log.warning("Could not save tool image", exc_info=True)
            upload_ids.append("")
    return upload_ids


def _run_pre_tool_hooks(
    *,
    call: ToolCall,
    arguments: dict[str, Any],
    context: ToolContext | None,
    tracer,
) -> _PreToolHookOutcome:
    hook_runtime = context.hook_runtime if context is not None else None
    if hook_runtime is None:
        return _PreToolHookOutcome(arguments=arguments)

    pre_result = hook_runtime.run(
        HookEventName.PRE_TOOL_USE,
        matcher_value=call.name,
        payload={
            "tool_name": call.name,
            "tool_use_id": call.call_id,
            "tool_input": arguments,
        },
        tracer=tracer,
    )
    if not pre_result.blocked:
        return _PreToolHookOutcome(
            arguments=(
                pre_result.updated_input
                if pre_result.updated_input is not None
                else arguments
            ),
            context_text=pre_result.context_text,
        )

    message = pre_result.block_reason or "Blocked by hook."
    result = _error_result(call, "hook_blocked", message)
    if pre_result.context_text:
        result = _with_hook_context(result, pre_result.context_text)
    return _PreToolHookOutcome(
        arguments=arguments,
        context_text=pre_result.context_text,
        blocked_result=result,
        block_message=message,
    )


def _apply_tool_hooks_to_result(
    *,
    call: ToolCall,
    arguments: dict[str, Any],
    result: ToolResult,
    pre_hook_context: str | None,
    context: ToolContext | None,
    tracer,
) -> _HookedToolResult:
    attachment_count = len(result.attachments)
    hook_runtime = context.hook_runtime if context is not None else None
    if hook_runtime is None:
        if pre_hook_context:
            result = _with_hook_context(result, pre_hook_context)
        return _HookedToolResult(result, attachment_count)

    post_result = hook_runtime.run(
        HookEventName.POST_TOOL_USE,
        matcher_value=call.name,
        payload={
            "tool_name": call.name,
            "tool_use_id": call.call_id,
            "tool_input": arguments,
            "tool_response": result.output,
            "tool_result": result.payload,
            "tool_is_error": result.is_error,
        },
        tracer=tracer,
    )
    combined_context = "\n\n".join(
        text for text in (pre_hook_context, post_result.context_text) if text
    )
    if combined_context:
        result = _with_hook_context(result, combined_context)
    if post_result.replacement is not None:
        result = ToolResult(
            call_id=call.call_id,
            output=post_result.replacement,
            is_error=result.is_error,
            attachments=[],
            display_metadata=result.display_metadata,
            payload={"ok": not result.is_error, "result": post_result.replacement},
        )
    return _HookedToolResult(result, attachment_count)


_HOOK_CONTEXT_LABEL = "[hook]"


def _with_hook_context(result: ToolResult, context_text: str) -> ToolResult:
    display_metadata = dict(result.display_metadata)
    display_metadata["hook_context"] = context_text
    return replace(
        result,
        output=f"{result.output}\n{_HOOK_CONTEXT_LABEL}\n{context_text}",
        display_metadata=display_metadata,
    )


def _is_thread_start_failure(exc: RuntimeError) -> bool:
    return "can't start new thread" in str(exc)


class ToolThreadStartError(RuntimeError):
    """Raised before any real tool call is queued when workers cannot start."""


def _normalize_arguments(
    arguments: dict[str, Any] | str | None,
) -> dict[str, Any] | str:
    if arguments is None:
        return {}
    if isinstance(arguments, dict):
        return arguments
    if isinstance(arguments, str):
        if not arguments.strip():
            return {}
        try:
            parsed = json.loads(arguments)
        except json.JSONDecodeError:
            return "tool arguments must be a JSON object"
        if not isinstance(parsed, dict):
            return "tool arguments must decode to a JSON object"
        return parsed
    return "tool arguments must be a JSON object"


def _error_result(call: ToolCall, error_type: str, message: str) -> ToolResult:
    return ToolResult(
        call_id=call.call_id,
        output=render_error(error_type, message),
        is_error=True,
        payload={
            "ok": False,
            "error": {"type": error_type, "message": message},
            "tool": call.name,
        },
    )


def _tool_context_for_call(
    context: ToolContext | None,
    *,
    call_id: str,
) -> ToolContext:
    if context is None:
        return ToolContext(tool_call_id=call_id)
    return replace(context, display_metadata={}, tool_call_id=call_id)


def _duration_ms(start: float) -> int:
    return max(0, int((time.monotonic() - start) * 1000))


def _log_tool_call(
    *,
    tracer,
    call: ToolCall,
    output_payload: Any,
    duration_ms: int,
    success: bool,
    error_message: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    if tracer is None:
        return
    tracer.log_tool_call(
        tool_name=call.name,
        tool_call_id=call.call_id,
        tool_input=call.arguments,
        tool_output=output_payload,
        duration_ms=duration_ms,
        success=success,
        error_message=error_message,
        metadata=metadata,
    )

from __future__ import annotations

import json
import urllib.error
from collections.abc import Callable
from email.message import Message
from io import BytesIO
from typing import Any

import pytest
from fastapi.testclient import TestClient

from pbi_agent import keep_awake, worktrees
from pbi_agent.models.messages import TokenUsage, WebSearchSource
from pbi_agent.web import uploads
from pbi_agent.workspace_context import (
    SANDBOX_ENV,
    WORKSPACE_DISPLAY_PATH_ENV,
    WORKSPACE_KEY_ENV,
)


class DisplaySpy:
    def __init__(self) -> None:
        self.wait_messages: list[str] = []
        self.wait_stop_calls = 0
        self.retry_notices: list[tuple[int, int]] = []
        self.rate_limit_notices: list[tuple[float, int, int]] = []
        self.overload_notices: list[tuple[float, int, int]] = []
        self.session_usage_snapshots: list[TokenUsage] = []
        self.thinking_calls: list[dict[str, object | None]] = []
        self.redacted_thinking_calls = 0
        self.markdown_calls: list[str] = []
        self.user_message_calls: list[str] = []
        self.function_counts: list[int] = []
        self.function_results: list[dict[str, object]] = []
        self.tool_execution_starts: list[list[object]] = []
        self.tool_execution_stop_count = 0
        self.tool_group_end_count = 0
        self.web_search_sources_calls: list[list[WebSearchSource]] = []
        self.interrupted_tool_call_ids: set[str] = set()

    def begin_sub_agent(
        self,
        *,
        task_instruction: str,
        reasoning_effort: str | None = None,
        name: str = "sub_agent",
        intent: str | None = None,
    ) -> DisplaySpy:
        del task_instruction, reasoning_effort, name, intent
        return self

    def finish_sub_agent(self, *, status: str) -> None:
        del status

    def wait_start(self, message: str = "") -> None:
        self.wait_messages.append(message)

    def wait_stop(self) -> None:
        self.wait_stop_calls += 1

    def retry_notice(self, attempt: int, max_retries: int) -> None:
        self.retry_notices.append((attempt, max_retries))

    def rate_limit_notice(
        self,
        *,
        wait_seconds: float,
        attempt: int,
        max_retries: int,
    ) -> None:
        self.rate_limit_notices.append((wait_seconds, attempt, max_retries))

    def overload_notice(
        self,
        *,
        wait_seconds: float,
        attempt: int,
        max_retries: int,
    ) -> None:
        self.overload_notices.append((wait_seconds, attempt, max_retries))

    def session_usage(self, usage: TokenUsage) -> None:
        self.session_usage_snapshots.append(usage.snapshot())

    def render_thinking(
        self,
        text: str | None = None,
        *,
        title: str | None = None,
        replace_existing: bool = False,
        widget_id: str | None = None,
    ) -> str | None:
        self.thinking_calls.append(
            {
                "text": text,
                "title": title,
                "replace_existing": replace_existing,
                "widget_id": widget_id,
            }
        )
        return widget_id or f"thinking-{len(self.thinking_calls)}"

    def render_redacted_thinking(self) -> None:
        self.redacted_thinking_calls += 1

    def render_user_message(self, text: str) -> None:
        self.user_message_calls.append(text)

    def render_markdown(self, text: str) -> None:
        self.markdown_calls.append(text)

    def function_start(self, count: int) -> None:
        self.function_counts.append(count)

    def tool_execution_start(self, calls: list[object]) -> None:
        self.tool_execution_starts.append(list(calls))

    def tool_execution_stop(self) -> None:
        self.tool_execution_stop_count += 1

    def request_tool_interrupt(
        self,
        call_id: str,
        *,
        sub_agent_id: str | None = None,
    ) -> None:
        del sub_agent_id
        self.interrupted_tool_call_ids.add(call_id)

    def tool_interrupt_requested(self, call_id: str) -> bool:
        return call_id in self.interrupted_tool_call_ids

    def function_result(
        self,
        *,
        name: str,
        success: bool,
        call_id: str,
        arguments: object,
        result: object = None,
    ) -> None:
        _ = result
        self.function_results.append(
            {
                "name": name,
                "success": success,
                "call_id": call_id,
                "arguments": arguments,
            }
        )

    def patch_result(
        self,
        path: str,
        operation: str,
        success: bool,
        *,
        call_id: str = "",
        detail: str = "",
        diff: str = "",
        diff_line_numbers: list[dict[str, int | None]] | None = None,
        tool_name: str = "apply_patch",
        result: object = None,
        **_: object,
    ) -> None:
        arguments = {
            "path": path,
            "operation_type": operation,
            "detail": detail,
            "diff": diff,
        }
        if diff_line_numbers:
            arguments["diff_line_numbers"] = diff_line_numbers
        _ = result
        entry = {
            "name": "apply_patch",
            "success": success,
            "call_id": call_id,
            "arguments": arguments,
        }
        if tool_name != "apply_patch":
            entry["tool_name"] = tool_name
        self.function_results.append(entry)

    def tool_group_end(self) -> None:
        self.tool_group_end_count += 1

    def web_search_sources(self, sources: list[WebSearchSource]) -> None:
        self.web_search_sources_calls.append(list(sources))


class FakeHTTPResponse:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload

    def read(self) -> bytes:
        return json.dumps(self._payload).encode("utf-8")

    def __enter__(self) -> FakeHTTPResponse:
        return self

    def __exit__(self, *_: object) -> None:
        return None


@pytest.fixture
def display_spy() -> DisplaySpy:
    return DisplaySpy()


@pytest.fixture(autouse=True)
def isolate_internal_config_path(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    monkeypatch.setenv(
        "PBI_AGENT_INTERNAL_CONFIG_PATH", str(tmp_path / "internal-config.json")
    )


@pytest.fixture(autouse=True)
def isolate_session_db(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(tmp_path / "sessions.db"))


@pytest.fixture(autouse=True)
def isolate_workspace_context_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (WORKSPACE_KEY_ENV, WORKSPACE_DISPLAY_PATH_ENV, SANDBOX_ENV):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def isolate_local_session_titles(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    # Never download the title model or llama.cpp from tests.
    monkeypatch.setenv("PBI_AGENT_LOCAL_TITLES", "0")
    monkeypatch.setenv("PBI_AGENT_TITLE_MODEL_DIR", str(tmp_path / "title-model"))


@pytest.fixture(autouse=True)
def isolate_local_stt(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    # Never read or download the real speech model from tests.
    monkeypatch.setenv("PBI_AGENT_STT_MODEL_DIR", str(tmp_path / "stt-model"))
    monkeypatch.setattr("pbi_agent.stt.local._last_error", None)


@pytest.fixture(autouse=True)
def isolate_keep_awake(monkeypatch: pytest.MonkeyPatch) -> None:
    # Never take a real sleep lock from tests.
    monkeypatch.setattr(keep_awake, "_acquire", lambda: None)


@pytest.fixture(autouse=True)
def isolate_web_uploads(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    monkeypatch.setattr(uploads, "_UPLOADS_ROOT", tmp_path / "web_uploads")


@pytest.fixture(autouse=True)
def isolate_worktrees(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    monkeypatch.setattr(worktrees, "WORKTREES_ROOT", tmp_path / "worktrees")


@pytest.fixture
def make_http_response() -> Callable[[dict[str, Any]], FakeHTTPResponse]:
    def factory(payload: dict[str, Any]) -> FakeHTTPResponse:
        return FakeHTTPResponse(payload)

    return factory


@pytest.fixture
def make_http_error() -> Callable[..., urllib.error.HTTPError]:
    def factory(
        *,
        url: str = "https://example.invalid",
        code: int,
        body: str = "",
        headers: dict[str, str] | None = None,
    ) -> urllib.error.HTTPError:
        message = Message()
        for key, value in (headers or {}).items():
            message[key] = str(value)
        return urllib.error.HTTPError(
            url=url,
            code=code,
            msg=f"HTTP {code}",
            hdrs=message,
            fp=BytesIO(body.encode("utf-8")),
        )

    return factory


@pytest.fixture(autouse=True)
def isolate_shell_raw_output_dir(
    monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory
) -> None:
    from pbi_agent.tools import raw_output

    raw_dir = tmp_path_factory.getbasetemp() / "shell-raw-output"
    monkeypatch.setattr(raw_output, "raw_output_dir", lambda: raw_dir)


@pytest.fixture(autouse=True)
def _local_test_client(monkeypatch: pytest.MonkeyPatch) -> None:
    """Call the web app as a local browser does: it refuses unknown host names."""
    original = TestClient.__init__

    def init(self: TestClient, app: Any, base_url: str = "http://localhost", **kw: Any):
        original(self, app, base_url, **kw)

    monkeypatch.setattr(TestClient, "__init__", init)

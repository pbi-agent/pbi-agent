"""Console-oriented display bridge for single-turn CLI modes."""

from __future__ import annotations

from typing import Any, TextIO

from rich.console import Console
from rich.live import Live
from rich.markdown import Markdown
from rich.panel import Panel
from rich.text import Text
from rich.tree import Tree

from pbi_agent.branding import PBI_AGENT_ACCENT
from pbi_agent.display.formatting import (
    REDACTED_THINKING_NOTICE,
    TOOL_BORDER_STYLES,
    TOOL_ICONS,
    escape_markup_text,
    format_patch_tool_item,
    format_session_subtitle,
    format_shell_tool_item,
    format_usage_summary,
    format_wait_seconds,
    format_web_search_sources_item,
    resolve_reasoning_panel,
    route_function_result,
    status_markup,
    tool_group_class,
    tool_item_class,
)
from pbi_agent.display.protocol import (
    DisplayProtocol,
    PendingToolCall,
    PendingToolGroup,
    PendingUserQuestion,
    UserQuestionAnswer,
)
from pbi_agent.models.messages import TokenUsage, WebSearchSource
from pbi_agent.session_store import MessageRecord


class ConsoleDisplay(DisplayProtocol):
    """Sync stdout/stderr display for headless single-turn execution."""

    def __init__(
        self,
        *,
        verbose: bool = False,
        stdout: TextIO | None = None,
        stderr: TextIO | None = None,
        final_response_only: bool = False,
    ) -> None:
        self.verbose = verbose
        self.final_response_only = final_response_only
        # In final-response-only mode every intermediate step (welcome panel,
        # spinners, thinking, tool groups, sub-agents, usage) goes to a quiet
        # console; only the last assistant message is printed, on flush.
        self._console = Console(file=stdout, quiet=final_response_only)
        self._output_console = Console(file=stdout)
        self._final_response_parts: list[str] = []
        self._error_console = Console(file=stderr, stderr=True)
        self._tool_group = PendingToolGroup()
        self._thinking_counter = 0
        self._latest_session_subtitle: str | None = None
        self._usage_section_open = False
        self._turn_count = 0
        self._status: Any = None
        self._preview = ""

    def _stop_spinner(self) -> None:
        """Stop the wait spinner if one is currently active."""
        if self._status is not None:
            self._status.stop()
            self._status = None
            self._preview = ""

    def _start_tool_group(
        self,
        label: str,
        *,
        classes: str = "",
        function_count: int = 0,
    ) -> None:
        self._tool_group.start(label, classes=classes, function_count=function_count)

    def _append_tool_line(self, tool_name: str, text: str) -> None:
        self._tool_group.add_item(text, classes=tool_item_class(tool_name))

    def _print_tool_item(self, text: str) -> None:
        lines = text.splitlines() or [text]
        for index, line in enumerate(lines):
            prefix = "  - " if index == 0 else "    "
            self._console.print(f"{prefix}{line}")

    def request_shutdown(self) -> None:
        return None

    def request_interrupt(
        self, *, item_id: str | None = None, input_text: str | None = None
    ) -> None:
        del item_id, input_text
        return None

    def clear_interrupt(self) -> None:
        return None

    def interrupt_requested(self) -> bool:
        return False

    def request_tool_interrupt(
        self,
        call_id: str,
        *,
        sub_agent_id: str | None = None,
    ) -> None:
        del call_id, sub_agent_id
        raise RuntimeError("Console tool calls cannot be interrupted remotely.")

    def tool_interrupt_requested(self, call_id: str) -> bool:
        del call_id
        return False

    def bind_session(self, session_id: str | None) -> None:
        del session_id

    def submit_input(
        self,
        value: str,
        *,
        file_paths: list[str] | None = None,
        image_paths: list[str] | None = None,
        images=None,
        image_attachments=None,
        interactive_mode: bool = False,
        include_tool_history: bool = False,
        item_id: str | None = None,
    ) -> None:
        del (
            value,
            file_paths,
            image_paths,
            images,
            image_attachments,
            interactive_mode,
            include_tool_history,
            item_id,
        )
        return None

    def request_new_session(self) -> None:
        raise RuntimeError(
            "ConsoleDisplay does not support interactive new-session requests."
        )

    def ask_user_questions(
        self, questions: list[PendingUserQuestion]
    ) -> list[UserQuestionAnswer]:
        del questions
        return []

    def reset_session(self) -> None:
        self._stop_spinner()
        self._tool_group.reset()
        self._final_response_parts.clear()
        self._usage_section_open = False
        self._turn_count = 0

    def begin_sub_agent(
        self,
        *,
        task_instruction: str,
        reasoning_effort: str | None = None,
        name: str = "sub_agent",
        intent: str | None = None,
        conversation_id: str | None = None,
    ) -> DisplayProtocol:
        from pbi_agent.display.console_sub_agent_display import ConsoleSubAgentDisplay

        display_class: Any = ConsoleSubAgentDisplay
        return display_class(
            parent=self,
            task_instruction=task_instruction,
            reasoning_effort=reasoning_effort,
            name=name,
        )

    def finish_sub_agent(self, *, status: str) -> None:
        del status

    def welcome(
        self,
        *,
        interactive: bool = True,
        model: str | None = None,
        reasoning_effort: str | None = None,
        single_turn_hint: str | None = None,
    ) -> None:
        mode = "interactive" if interactive else "single-turn"
        detail_parts: list[str] = []
        if model:
            detail_parts.append(f"[dim]model:[/dim] {escape_markup_text(model)}")
        if reasoning_effort:
            detail_parts.append(
                f"[dim]reasoning:[/dim] {escape_markup_text(reasoning_effort)}"
            )
        content = f"[dim]{escape_markup_text(mode)}[/dim]"
        if detail_parts:
            content += "\n" + "\n".join(detail_parts)
        self._console.print(
            Panel(
                content,
                border_style=PBI_AGENT_ACCENT,
                expand=False,
                padding=(0, 2),
            )
        )
        if single_turn_hint:
            self._console.print(f"[dim]{escape_markup_text(single_turn_hint)}[/dim]")

    def user_prompt(self) -> str:
        raise RuntimeError("ConsoleDisplay does not support interactive user input.")

    def assistant_start(self) -> None:
        return None

    def assistant_stop(self) -> None:
        self._stop_spinner()

    def tool_execution_start(self, calls: list[PendingToolCall]) -> None:
        # Tool calls mean the assistant text so far was not the last response.
        self._final_response_parts.clear()
        displayable_calls = [call for call in calls if call.name != "sub_agent"]
        if not displayable_calls:
            return
        count = len(displayable_calls)
        self._stop_spinner()
        message = f"running {count} local tool{'s' if count != 1 else ''}..."
        if self._console.is_terminal:
            from rich.status import Status

            self._status = Status(
                escape_markup_text(message),
                console=self._console,
                spinner="dots",
                spinner_style="cyan",
            )
            self._status.start()
        else:
            self._console.print(f"[dim]... {escape_markup_text(message)}[/dim]")

    def tool_execution_stop(self) -> None:
        self._stop_spinner()

    def wait_start(self, message: str = "model is processing your request...") -> None:
        self._stop_spinner()
        if self._console.is_terminal:
            from rich.status import Status

            self._status = Status(
                escape_markup_text(message),
                console=self._console,
                spinner="dots",
                spinner_style="cyan",
            )
            self._status.start()
        else:
            self._console.print(f"[dim]... {escape_markup_text(message)}[/dim]")

    def wait_stop(self) -> None:
        self._stop_spinner()

    def render_user_message(self, text: str) -> None:
        del text

    def render_assistant_delta(self, delta: str | None) -> None:
        # Pipes and final-only mode must never receive partial or retried text.
        if self.final_response_only or not self._console.is_terminal:
            return
        if delta is None:
            self._stop_spinner()
            return
        if not self._preview:
            self._stop_spinner()
            self._status = Live(
                console=self._console, transient=True, refresh_per_second=12
            )
            self._status.start()
        self._preview = (self._preview + delta)[-1200:]
        # Live crops the bottom of tall output: show only the newest lines.
        lines = Text(self._preview).wrap(self._console, self._console.width)
        visible = lines[-max(self._console.height - 1, 1) :]
        self._status.update(Text("\n").join(visible))

    def render_markdown(self, text: str) -> None:
        self._stop_spinner()
        if self.final_response_only:
            self._final_response_parts.append(text)
            return
        self._console.print(Markdown(text))

    def flush_final_response(self) -> None:
        """Print the buffered last assistant response (final-only mode)."""
        if not self.final_response_only:
            return
        parts = [part for part in self._final_response_parts if part.strip()]
        self._final_response_parts.clear()
        if parts:
            self._output_console.print(Markdown("\n\n".join(parts)))

    def render_thinking(
        self,
        text: str | None = None,
        *,
        title: str | None = None,
        replace_existing: bool = False,
        widget_id: str | None = None,
    ) -> str | None:
        self._stop_spinner()
        del replace_existing
        summary = title or ""
        body, display_title = resolve_reasoning_panel(text, summary)
        if body is None and not summary.strip():
            return None

        resolved_widget_id = widget_id
        if resolved_widget_id is None:
            self._thinking_counter += 1
            resolved_widget_id = f"thinking-{self._thinking_counter}"

        content = Markdown(body) if body else Text("...", style="dim")
        self._console.print(
            Panel(
                content,
                title=f"[italic]{escape_markup_text(display_title)}[/italic]",
                title_align="left",
                border_style="dim",
                padding=(0, 1),
            )
        )
        return resolved_widget_id

    def render_redacted_thinking(self) -> None:
        self._stop_spinner()
        self._console.print(REDACTED_THINKING_NOTICE)

    def session_usage(self, usage: TokenUsage) -> None:
        self._latest_session_subtitle = format_session_subtitle(usage.snapshot())
        if (
            self._usage_section_open
            and self._latest_session_subtitle
            and self._turn_count > 1
        ):
            self._console.print(f"[dim]{self._latest_session_subtitle}[/dim]")
            self._usage_section_open = False

    def turn_usage(self, usage: TokenUsage, elapsed_seconds: float) -> None:
        self._stop_spinner()
        self._turn_count += 1
        self._console.print()
        summary = format_usage_summary(
            usage.snapshot(),
            elapsed_seconds=elapsed_seconds,
            label="Turn",
        )
        self._console.print(
            Panel(
                summary,
                title="[bold]Usage[/bold]",
                title_align="left",
                border_style="dim",
                expand=True,
                padding=(0, 1),
            )
        )
        self._usage_section_open = True

    def shell_start(self, commands: list[str]) -> None:
        count = len(commands)
        self._start_tool_group(
            f"Running {count} shell command{'s' if count != 1 else ''}",
            classes=tool_group_class("shell"),
        )

    def shell_command(
        self,
        command: str,
        exit_code: int | None,
        timed_out: bool,
        *,
        call_id: str = "",
        working_directory: str = ".",
        yield_time_ms: int | str = "default",
        result: Any = None,
    ) -> None:
        del result
        self._append_tool_line(
            "shell",
            format_shell_tool_item(
                command,
                verbose=self.verbose,
                bold_command=True,
                status=status_markup(timed_out=timed_out, exit_code=exit_code),
                call_id=call_id,
                working_directory=working_directory,
                yield_time_ms=yield_time_ms,
            ),
        )

    def patch_start(self, count: int) -> None:
        self._start_tool_group(
            f"Editing {count} file{'s' if count != 1 else ''}",
            classes=tool_group_class("apply_patch"),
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
        arguments: Any = None,
        result: Any = None,
    ) -> None:
        del diff_line_numbers, arguments, result
        if self._tool_group.function_count:
            self._tool_group.update_for_function(tool_name)
        self._append_tool_line(
            tool_name,
            format_patch_tool_item(
                path,
                operation,
                verbose=self.verbose,
                status=status_markup(success=success),
                call_id=call_id,
                detail=detail,
                diff=diff,
            ),
        )

    def function_start(self, count: int) -> None:
        self._start_tool_group(
            f"Tool call{'s' if count != 1 else ''}",
            classes="tool-group-generic",
            function_count=count,
        )

    def function_result(
        self,
        name: str,
        success: bool,
        *,
        call_id: str = "",
        arguments: Any = None,
        result: Any = None,
    ) -> None:
        self._tool_group.update_for_function(name)
        tool_name, text = route_function_result(
            name,
            verbose=self.verbose,
            bold_command=True,
            status=status_markup(success=success),
            call_id=call_id,
            arguments=arguments,
            result=result,
        )
        self._append_tool_line(tool_name, text)

    def tool_group_end(self) -> None:
        self._stop_spinner()
        if not self._tool_group.items:
            self._tool_group.reset()
            return

        label = self._tool_group.label
        style_key = self._tool_group.classes.replace("tool-group-", "")
        icon = TOOL_ICONS.get(style_key, TOOL_ICONS["generic"])
        border = TOOL_BORDER_STYLES.get(style_key, TOOL_BORDER_STYLES["generic"])

        tree = Tree(f"[bold]{icon} {escape_markup_text(label)}[/bold]")
        for item in self._tool_group.items:
            tree.add(item.text)

        self._console.print(
            Panel(tree, border_style=border, padding=(0, 1), expand=True)
        )
        self._tool_group.reset()

    def retry_notice(self, attempt: int, max_retries: int) -> None:
        self.wait_stop()
        self._console.print(f"[yellow]Retrying... ({attempt}/{max_retries})[/yellow]")

    def rate_limit_notice(
        self,
        *,
        wait_seconds: float,
        attempt: int,
        max_retries: int,
    ) -> None:
        self.wait_stop()
        self._console.print(
            "[yellow]Rate limit reached. "
            f"Retrying in {format_wait_seconds(wait_seconds)}s ({attempt}/{max_retries})[/yellow]"
        )

    def overload_notice(
        self,
        *,
        wait_seconds: float,
        attempt: int,
        max_retries: int,
    ) -> None:
        self.wait_stop()
        self._console.print(
            "[yellow]Provider overloaded. "
            f"Retrying in {format_wait_seconds(wait_seconds)}s ({attempt}/{max_retries})[/yellow]"
        )

    def error(self, message: str) -> None:
        self.wait_stop()
        self._tool_group.reset()
        self._error_console.print(f"[red]Error: {escape_markup_text(message)}[/red]")

    def debug(self, message: str) -> None:
        if self.verbose:
            self._console.print(f"[dim]{escape_markup_text(message)}[/dim]")

    def web_search_sources(self, sources: list[WebSearchSource]) -> None:
        if not sources:
            return
        self._stop_spinner()
        source_dicts = [
            {"title": s.title, "url": s.url, "snippet": s.snippet} for s in sources
        ]
        text = format_web_search_sources_item(source_dicts, verbose=self.verbose)
        icon = TOOL_ICONS.get("web-search", TOOL_ICONS["generic"])
        border = TOOL_BORDER_STYLES.get("web-search", TOOL_BORDER_STYLES["generic"])
        tree = Tree(f"[bold]{icon} web search[/bold]")
        tree.add(text)
        self._console.print(
            Panel(tree, border_style=border, padding=(0, 1), expand=True)
        )

    def replay_history(self, messages: list[MessageRecord]) -> None:
        for msg in messages:
            if msg.role == "user":
                self._console.print(
                    Panel(
                        escape_markup_text(msg.content),
                        title="[bold]You[/bold]",
                        title_align="left",
                        border_style="blue",
                        padding=(0, 1),
                    )
                )
            elif msg.role == "assistant":
                self._console.print(Markdown(msg.content))


__all__ = ["ConsoleDisplay"]

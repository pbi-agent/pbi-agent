import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";

const { highlightCodeMock } = vi.hoisted(() => ({
  highlightCodeMock:
    vi.fn<(code: string, language: string) => Promise<string | null>>(),
}));
highlightCodeMock.mockResolvedValue(null);

vi.mock("@/lib/shiki-highlighter", () => ({
  highlightCode: highlightCodeMock,
}));

import { ToolResult } from "./ToolResult";

describe("ToolResult", () => {
  it("shows a background delegation's task and agent", () => {
    render(
      <ToolResult
        text="sub_agent"
        metadata={{
          tool_name: "sub_agent",
          arguments: { agent: "reviewer", task: "Check tests", background: true },
        }}
      />,
    );
    expect(screen.getByText("Check tests")).toBeInTheDocument();
    expect(screen.getByText("Agent · reviewer · Background")).toBeInTheDocument();
  });

  describe("ShellToolResult", () => {
    it.each(["metadata", "result"])("shows a saved %s error even if marked completed", (source) => {
      const error = "'intent' must be a non-empty string.";
      const saved = source === "metadata" ? { error } : { result: { error } };
      render(<ToolResult text="shell" metadata={{ tool_name: "shell", command: "pwd", status: "completed", success: true, ...saved }} />);
      expect(screen.getByText(error)).toBeInTheDocument();
      expect(screen.getByText("Failed")).toBeInTheDocument();
      expect(screen.queryByText("Done")).not.toBeInTheDocument();
    });

    it("marks nonzero shell exits as failed without an explicit error", () => {
      render(<ToolResult text="shell" metadata={{ tool_name: "shell", command: "false", success: true, result: { exit_code: 1 } }} />);
      expect(screen.getByText("Exit 1").closest("[data-tool-result-card]")).toHaveAttribute("data-status", "failed");
    });

    it("distinguishes the completed list call from each task's status", () => {
      const tasks = [
        { task_id: "bg-one", status: "completed", exit_code: 0 },
        { task_id: "bg-two", status: "running", exit_code: null },
      ];
      render(<ToolResult text="shell" metadata={{ tool_name: "shell", command: "pbi-task list", status: "completed", result: { tasks } }} />);
      expect(screen.getByText("Done")).toBeInTheDocument();
      expect(screen.getByText(/bg-one.*completed.*exit 0.*bg-two.*running/)).toBeInTheDocument();
      expect(screen.queryByText("Stdout")).not.toBeInTheDocument();
      expect(screen.queryByText("Stderr")).not.toBeInTheDocument();
    });

    it("shows an empty task list explicitly", () => {
      render(<ToolResult text="shell" metadata={{ tool_name: "shell", command: "pbi-task list", result: { tasks: [] } }} />);
      expect(screen.getByText("No background tasks")).toBeInTheDocument();
    });

    it("omits the default directory and keeps custom parameters inline with the command", () => {
      const metadata = { tool_name: "shell", command: "pwd", intent: "Check directory" };
      const { rerender } = render(<ToolResult text="pwd" metadata={{ ...metadata, working_directory: "." }} />);
      expect(screen.queryByText(".")).not.toBeInTheDocument();
      rerender(<ToolResult text="pwd" metadata={{ ...metadata, working_directory: "webapp", async_after_ms: 0 }} />);
      const title = screen.getByText("Check directory");
      expect(title.parentElement).toContainElement(screen.getByText("webapp · background after 0ms"));
      expect(title.closest("[data-tool-header]")).toContainElement(screen.getByText("Done"));
    });

    it.each([0, 5000])("shows the background threshold of %ims", (delay) => {
      render(
        <ToolResult
          running
          text="shell"
          metadata={{
            tool_name: "shell",
            arguments: { command: "bun run lint", intent: "Check code", async_after_ms: delay },
          }}
        />,
      );
      expect(screen.getByText("Check code")).toBeInTheDocument();
      expect(screen.getByText("bun run lint")).toBeInTheDocument();
      expect(screen.getByText(`background after ${delay}ms`)).toBeInTheDocument();
    });

    it("renders the command in the header while the tool is running", () => {
      render(
        <ToolResult
          running
          text="$ bun run web:build"
          metadata={{
            tool_name: "shell",
            call_id: "call_1",
            status: "running",
            arguments: {
              command: "bun run web:build",
              working_directory: ".",
              yield_time_ms: 180000,
            },
          }}
        />,
      );

      expect(screen.getAllByText("bun run web:build")).toHaveLength(2);
      expect(screen.getByText("yield 180000ms")).toBeInTheDocument();
      expect(screen.queryByText("Summary")).not.toBeInTheDocument();
      expect(screen.queryByText("$ bun run web:build")).not.toBeInTheDocument();
      expect(screen.queryByText("<missing command>")).not.toBeInTheDocument();
    });

    it.each([true, false])(
      "renders the full multiline input before stdout and stderr (running=%s)",
      (running) => {
        const command = [
          "python3 - <<'PY'",
          `values = [${Array.from({ length: 100 }, (_, index) => index).join(", ")}]`,
          "for value in values:",
          "    print(value)",
          "PY",
          "",
        ].join("\n");
        const { container } = render(
          <ToolResult
            running={running}
            text=""
            metadata={{
              tool_name: "shell",
              status: running ? "running" : "completed",
              ...(running
                ? { arguments: { command } }
                : {
                    command,
                    exit_code: 0,
                    result: { stdout: "0\n", stderr: "", exit_code: 0 },
                  }),
            }}
          />,
        );

        expect(
          Array.from(container.querySelectorAll("[data-tool-section-label]"))
            .map((label) => label.textContent),
        ).toEqual(["Input", "Stdout", "Stderr"]);
        const inputBlock = screen.getByText("Input").closest("[data-tool-section]");
        expect(inputBlock?.querySelector("pre")?.textContent).toBe(command);
      },
    );

    it("shows a Running status label while the tool is running", () => {
      render(
        <ToolResult
          running
          text="$ ls"
          metadata={{
            tool_name: "shell",
            call_id: "call_1",
            status: "running",
            arguments: { command: "ls", working_directory: ".", yield_time_ms: 180000 },
          }}
        />,
      );

      expect(screen.getByText("Running")).toBeInTheDocument();
      expect(screen.queryByText(/Exit undefined/)).not.toBeInTheDocument();
    });

    it("offers a targeted interrupt action only while the shell is running", async () => {
      const user = userEvent.setup();
      const onInterrupt = vi.fn();
      const { rerender } = render(
        <ToolResult
          running
          text="$ sleep 30"
          metadata={{
            tool_name: "shell",
            call_id: "call-shell",
            status: "running",
            arguments: { command: "sleep 30" },
          }}
          onInterrupt={onInterrupt}
        />,
      );

      const header = screen.getByText("Running").closest("[data-tool-header]");
      expect(header).toContainElement(screen.getByRole("button", { name: "Stop running shell command" }));
      expect(
        screen.getByRole("button", { name: "Stop running shell command" }),
      ).toHaveTextContent("Stop");

      await user.click(
        screen.getByRole("button", { name: "Stop running shell command" }),
      );

      expect(onInterrupt).toHaveBeenCalledWith("call-shell");

      rerender(
        <ToolResult
          text="$ sleep 30"
          metadata={{
            tool_name: "shell",
            call_id: "call-shell",
            status: "failed",
            success: false,
            interrupted: true,
            arguments: { command: "sleep 30" },
            result: {
              stdout: "",
              stderr: "",
              exit_code: 130,
              interrupted: true,
            },
          }}
          onInterrupt={onInterrupt}
        />,
      );

      expect(
        screen.queryByRole("button", { name: "Stop running shell command" }),
      ).not.toBeInTheDocument();
      expect(screen.getByText("Interrupted")).toBeInTheDocument();
    });

    it("disables the shell interrupt action while the request is pending", () => {
      render(
        <ToolResult
          running
          interrupting
          text="$ sleep 30"
          metadata={{
            tool_name: "shell",
            call_id: "call-shell",
            status: "running",
            arguments: { command: "sleep 30" },
          }}
          onInterrupt={vi.fn()}
        />,
      );

      expect(
        screen.getByRole("button", { name: "Stop running shell command" }),
      ).toBeDisabled();
      expect(screen.getByText("Stopping…")).toBeInTheDocument();
    });

    it("renders the exit code once the shell tool completes", () => {
      render(
        <ToolResult
          text="$ ls"
          metadata={{
            tool_name: "shell",
            call_id: "call_1",
            status: "completed",
            success: true,
            arguments: { command: "ls", working_directory: ".", yield_time_ms: 180000 },
            command: "ls",
            working_directory: ".",
            yield_time_ms: 180000,
            exit_code: 0,
            timed_out: false,
            result: { stdout: "README.md\n", stderr: "", exit_code: 0 },
          }}
        />,
      );

      expect(screen.getByText("Done")).toBeInTheDocument();
    });

    it("falls back to the missing command placeholder when no command is provided", () => {
      render(
        <ToolResult
          running
          text=""
          metadata={{
            tool_name: "shell",
            call_id: "call_1",
            status: "running",
          }}
        />,
      );

      expect(screen.getAllByText("<missing command>")).toHaveLength(2);
    });

    describe("stdout highlighting", () => {
      beforeEach(() => {
        highlightCodeMock.mockReset();
        highlightCodeMock.mockResolvedValue(null);
      });

      it("highlights stdout as the language inferred from a `cat <file>` command", async () => {
        const { container } = render(
          <ToolResult
            text=""
            metadata={{
              tool_name: "shell",
              call_id: "call_cat_py",
              status: "completed",
              success: true,
              command: "cat src/main.py",
              working_directory: ".",
              exit_code: 0,
              arguments: { command: "cat src/main.py" },
              result: { stdout: "print('hi')\n", stderr: "", exit_code: 0 },
            }}
          />,
        );

        await waitFor(() => {
          expect(highlightCodeMock).toHaveBeenCalledWith(
            "print('hi')\n",
            "python",
          );
        });

        expect(
          container.querySelector('[data-language="python"]'),
        ).not.toBeNull();
      });

      it("highlights `git diff` stdout as a unified diff", async () => {
        render(
          <ToolResult
            text=""
            metadata={{
              tool_name: "shell",
              call_id: "call_git_diff",
              status: "completed",
              success: true,
              command: "git diff",
              working_directory: ".",
              exit_code: 0,
              arguments: { command: "git diff" },
              result: {
                stdout: "diff --git a/x b/x\n--- a/x\n+++ b/x\n",
                stderr: "",
                exit_code: 0,
              },
            }}
          />,
        );

        await waitFor(() => {
          expect(highlightCodeMock).toHaveBeenCalledWith(
            "diff --git a/x b/x\n--- a/x\n+++ b/x\n",
            "diff",
          );
        });
      });

      it("leaves stdout plain when the command is unrecognized", () => {
        render(
          <ToolResult
            text=""
            metadata={{
              tool_name: "shell",
              call_id: "call_ls",
              status: "completed",
              success: true,
              command: "ls -la",
              working_directory: ".",
              exit_code: 0,
              arguments: { command: "ls -la" },
              result: { stdout: "README.md\nsrc\n", stderr: "", exit_code: 0 },
            }}
          />,
        );

        expect(highlightCodeMock).not.toHaveBeenCalled();
        const stdoutPre = screen.getByText("Stdout")
          .closest("[data-tool-section]")?.querySelector("pre[data-code-block]");
        expect(stdoutPre?.textContent).toBe("README.md\nsrc\n");
        expect(stdoutPre?.getAttribute("data-highlighted")).toBe("false");
      });

      it("does not request highlighting for the (empty) placeholder", () => {
        render(
          <ToolResult
            text=""
            metadata={{
              tool_name: "shell",
              call_id: "call_cat_empty",
              status: "completed",
              success: true,
              command: "cat src/main.py",
              working_directory: ".",
              exit_code: 0,
              arguments: { command: "cat src/main.py" },
              result: { stdout: "", stderr: "", exit_code: 0 },
            }}
          />,
        );

        expect(highlightCodeMock).not.toHaveBeenCalled();
        expect(screen.getAllByText("(empty)").length).toBeGreaterThan(0);
      });
    });
  });
});

it.each([
  [{ action: "read" }, "Review todo list", "clipboard-list"],
  [{ action: "replace", items: [{ text: "Plan" }, { text: "Build" }] }, "Set todo list (2 steps)", "list-checks"],
  [{ action: "replace", items: [] }, "Clear todo list", "list-x"],
  [{ action: "update", id: 2, status: "progress" }, "Start todo step 2", "circle-dot"],
  [{ action: "update", id: 2, status: "done" }, "Complete todo step 2", "circle-check"],
  [{ action: "update", id: 2, status: "pending" }, "Mark todo step 2 as pending", "circle"],
  [{ action: "update", id: 2, status: "blocked" }, "Mark todo step 2 as blocked", "octagon-alert"],
  [{ action: "update", id: 2, status: "dropped" }, "Drop todo step 2", "circle-slash"],
])("shows Todo arguments and results for %j", (args, label, icon) => {
  const { container } = render(<ToolResult text="todo" metadata={{
    tool_name: "todo", arguments: args, result: { output: "Recorded step" },
  }} />);
  expect(screen.getByText(label)).toBeVisible();
  expect(container.querySelector(`.lucide-${icon}`)).not.toBeNull();
  expect(container).toHaveTextContent("Arguments");
  expect(container).toHaveTextContent("Recorded step");
});

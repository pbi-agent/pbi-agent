import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { GitDiffResult } from "./GitDiffResult";

describe("GitDiffResult", () => {
  it("renders changes as a structured git diff", () => {
    render(
      <GitDiffResult
        path="TODO.md"
        operation="update_file"
        diff={"-[ ] Old\n+[X] New"}
      />,
    );

    expect(screen.getAllByText("TODO.md")[0]).toBeInTheDocument();
    expect(screen.getByText("Updated")).toBeInTheDocument();
    expect(screen.getByText(/Old/).closest("code")?.textContent).toBe("[ ] Old");
    expect(screen.getByText(/New/).closest("code")?.textContent).toBe("[X] New");
  });

  it("highlights only the edited span for paired replacements", () => {
    render(
      <GitDiffResult
        path="src/config.ts"
        operation="update_file"
        diff={" const timeout = options.timeout ?? 30000;\n-const retries = oldValue;\n+const retries = newValue;\n return timeout;"}
      />,
    );

    expect(screen.getByText("1 focused change")).toBeInTheDocument();
    expect(screen.getByText("old")).toHaveAttribute("data-diff-token", "removed");
    expect(screen.getByText("new")).toHaveAttribute("data-diff-token", "added");
    expect(screen.getByText(/const timeout/)).not.toHaveAttribute(
      "data-diff-token",
    );
  });

  it("pairs equal-count multi-line replacements for intraline highlights", () => {
    render(
      <GitDiffResult
        path="webapp/src/styles/session.css"
        operation="update_file"
        diff={"-.panel { padding: 48px; }\n-.panel { gap: var(--sp-5); }\n+.panel { padding: 32px; }\n+.panel { gap: var(--sp-4); }"}
      />,
    );

    expect(screen.getByText("1 focused change")).toBeInTheDocument();
    expect(screen.getByText("48")).toHaveAttribute("data-diff-token", "removed");
    expect(screen.getByText("32")).toHaveAttribute("data-diff-token", "added");
    expect(screen.getByText("5")).toHaveAttribute("data-diff-token", "removed");
    expect(screen.getByText("4")).toHaveAttribute("data-diff-token", "added");
    expect(screen.getByText("48").closest("tr")?.nextElementSibling).toBe(
      screen.getByText("32").closest("tr"),
    );
    expect(screen.getByText("5").closest("tr")?.nextElementSibling).toBe(
      screen.getByText("4").closest("tr"),
    );
  });

  it("does not pair ambiguous multi-line delete and insert blocks", () => {
    render(
      <GitDiffResult
        path="src/config.ts"
        operation="update_file"
        diff={"-const first = oldValue;\n-const second = oldOther;\n+const inserted = newValue;"}
      />,
    );

    expect(screen.getByText(/const first/).closest("tr")).not.toHaveAttribute(
      "data-focused",
    );
    expect(screen.getByText(/const inserted/).closest("tr")).not.toHaveAttribute(
      "data-focused",
    );
    expect(screen.queryByText("old")).not.toBeInTheDocument();
    expect(screen.queryByText("new")).not.toBeInTheDocument();
  });

  it("collapses large unchanged context in diffs", () => {
    render(
      <GitDiffResult
        path="README.md"
        operation="update_file"
        diff={Array.from({ length: 8 }, (_, index) => ` line ${index + 1}`).join("\n")}
      />,
    );

    expect(screen.getByText("2 unchanged lines")).toBeInTheDocument();
  });
});

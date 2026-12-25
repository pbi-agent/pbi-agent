import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { renderWithProviders } from "../../test/render";
import { FilePathText } from "./FilePathText";
import { InteractionSurface } from "./InteractionSurface";
import { OpenWorkspaceFileLinkContext, WorkspaceRootContext } from "./workspaceFileLinks";
import { parseVisual } from "./visualSchema";

function setup(node: React.ReactNode) {
  const open = vi.fn(() => true);
  const view = renderWithProviders(
    <WorkspaceRootContext.Provider value="/home/me/app">
      <OpenWorkspaceFileLinkContext.Provider value={open}>{node}</OpenWorkspaceFileLinkContext.Provider>
    </WorkspaceRootContext.Provider>,
  );
  return { open, view };
}

it.each([
  ["src/app.py", "src/app.py", "src/app.py"],
  ["See src/app.py:42-50.", "src/app.py:42-50", "src/app.py:42-50"],
  ["Edit `webapp/src/main.tsx`, then run", "webapp/src/main.tsx", "webapp/src/main.tsx"],
  [".github/workflows/ci.yml", ".github/workflows/ci.yml", ".github/workflows/ci.yml"],
  ["/home/me/app/src/app.py", "/home/me/app/src/app.py", "/home/me/app/src/app.py"],
  ["docs/r\u00e9sum\u00e9.md", "docs/r\u00e9sum\u00e9.md", "docs/r%C3%A9sum%C3%A9.md"],
  ["[Readme](README.md:3)", "Readme", "README.md:3"],
])("opens the file in %s", async (text, name, href) => {
  const { open } = setup(<FilePathText text={text} />);
  await userEvent.click(screen.getByRole("button", { name }));
  expect(open).toHaveBeenCalledWith(href);
});

it.each([
  "Node.js", "9/10", "252 / 252", "and/or", "TCP/IP", "src/pbi_agent/", "../other/app.py", "/etc/app.conf",
  "https://example.com/docs/page.html", "example.com/docs/page.html", "[site](https://example.com/a.html)",
  "[bad](javascript:alert)", "src/**/*.ts",
])("keeps %s as plain text", text => {
  const { view } = setup(<FilePathText text={text} />);
  expect(screen.queryByRole("button")).toBeNull();
  expect(view.container).toHaveTextContent(text);
});

it("links every path without losing the text around them", () => {
  const { view } = setup(<FilePathText text="Move a/b.py to c/d.py now" />);
  expect(screen.getAllByRole("button")).toHaveLength(2);
  expect(view.container.textContent).toBe("Move a/b.py to c/d.py now");
});

it("links paths in table cells, table cards and notes", async () => {
  const form = parseVisual(JSON.stringify({ title: "Map", fields: [
    { kind: "table", label: "Files", headers: ["Area", "File"], rows: [["CLI", "src/cli.py"]] },
    { kind: "note", label: "Next", value: "Open src/next.py:7" },
  ] }))!;
  const { open } = setup(<InteractionSurface form={form} />);
  await userEvent.click(screen.getByRole("button", { name: "src/cli.py" }));
  await userEvent.click(screen.getByRole("button", { name: "src/next.py:7" }));
  await userEvent.click(screen.getByRole("button", { name: "Card view" }));
  await userEvent.click(screen.getByRole("button", { name: "src/cli.py" }));
  expect(open.mock.calls).toEqual([["src/cli.py"], ["src/next.py:7"], ["src/cli.py"]]);
});

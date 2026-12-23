import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useLocation } from "react-router-dom";
import { describe, expect, it, beforeEach } from "vitest";
import { renderWithProviders } from "../test/render";
import { useSidebarStore } from "../hooks/useSidebar";
import { AppSidebarLayout } from "./AppSidebar";

function CurrentPath() {
  return <div data-testid="path">{useLocation().pathname}</div>;
}

function renderSidebar(route: string) {
  return renderWithProviders(
    <AppSidebarLayout contextPanel={<div>Context panel</div>}>
      <CurrentPath />
    </AppSidebarLayout>,
    { route },
  );
}

describe("AppSidebar", () => {
  beforeEach(() => {
    window.localStorage.clear();
    useSidebarStore.setState({ isOpen: true });
  });

  it("remembers the current session route as the Sessions nav target", async () => {
    renderSidebar("/sessions/session-2");

    await waitFor(() => {
      expect(screen.getByRole("link", { name: "Sessions" })).toHaveAttribute(
        "href",
        "/sessions/session-2",
      );
    });
    expect(window.localStorage.getItem("pbi-agent.last-opened-session-id")).toBe("session-2");
  });

  it.each(["/sessions/session-2", "/board"])(
    "starts a new session from the collapsed sidebar on %s",
    async (route) => {
      const user = userEvent.setup();
      useSidebarStore.setState({ isOpen: false });
      renderSidebar(route);

      await user.click(screen.getByRole("button", { name: "New session" }));

      expect(screen.getByTestId("path")).toHaveTextContent(/^\/sessions$/);
      expect(useSidebarStore.getState().isOpen).toBe(false);
    },
  );

  it("leaves the New action to the session list while the sidebar is open", () => {
    renderSidebar("/board");

    expect(screen.queryByRole("button", { name: "New session" })).not.toBeInTheDocument();
  });
});

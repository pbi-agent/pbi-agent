import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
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
    useSidebarStore.setState({ isOpen: true, isPeeking: false });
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

  it("shows only the expand button while collapsed", () => {
    useSidebarStore.setState({ isOpen: false });
    renderSidebar("/board");

    const sidebar = screen.getByRole("complementary", { name: "Application sidebar" });
    expect(within(sidebar).getAllByRole("button")).toEqual([
      screen.getByRole("button", { name: "Expand sidebar" }),
    ]);
    expect(within(sidebar).queryByRole("link")).not.toBeInTheDocument();
    expect(screen.queryByText("Context panel")).not.toBeInTheDocument();
  });

  it("leaves the New action to the session list while the sidebar is open", () => {
    renderSidebar("/board");

    expect(screen.queryByRole("button", { name: "New session" })).not.toBeInTheDocument();
  });

  describe("in a narrow window", () => {
    const media = window.matchMedia("(width < 40rem)");
    beforeEach(() => void vi.spyOn(window, "matchMedia").mockReturnValue({ ...media, matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
    afterEach(() => vi.restoreAllMocks());

    it("covers the page, which cannot be used below it", async () => {
      renderSidebar("/board");
      // A page that was just opened shows itself.
      expect(useSidebarStore.getState().isOpen).toBe(false);
      expect(screen.getByTestId("path").closest("[inert]")).toBeNull();
      await userEvent.setup().keyboard("{Tab}{Enter}");
      expect(useSidebarStore.getState().isOpen).toBe(true);
      expect(screen.getByTestId("path").closest("[inert]")).not.toBeNull();
    });

    it("closes when it leads somewhere, also to the page below it", async () => {
      renderSidebar("/board");
      const user = userEvent.setup();
      for (const page of ["Kanban", "Observability"]) {
        act(() => useSidebarStore.getState().open());
        await user.click(screen.getByRole("link", { name: page }));
        expect(useSidebarStore.getState().isOpen).toBe(false);
      }
      expect(screen.getByTestId("path")).toHaveTextContent("/dashboard");
    });
  });

  it("stays next to the page when there is room for both", () => {
    renderSidebar("/board");
    expect(useSidebarStore.getState().isOpen).toBe(true);
    expect(screen.getByTestId("path").closest("[inert]")).toBeNull();
  });

  describe("hover", () => {
    const sidebar = () => screen.getByRole("complementary", { name: "Application sidebar" });

    function renderCollapsed(contextPanel = <div>Context panel</div>) {
      useSidebarStore.setState({ isOpen: false });
      const view = renderWithProviders(
        <AppSidebarLayout contextPanel={contextPanel}>
          <div>Main</div>
        </AppSidebarLayout>,
        { route: "/board" },
      );
      const bounds = view.container.querySelector('[data-sidebar-part="open-bounds"]')!;
      vi.spyOn(bounds, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 0, 280, 800));
      return view;
    }

    function hoverExpandButton(pointerType = "mouse") {
      fireEvent.pointerMove(screen.getByRole("button", { name: "Expand sidebar" }), {
        pointerType, clientX: 24, clientY: 24,
      });
    }

    const movePointer = (clientX: number) =>
      fireEvent.pointerMove(document.body, { clientX, clientY: 100 });

    it("opens from the expand button and closes when the pointer leaves", () => {
      renderCollapsed();
      hoverExpandButton();
      expect(sidebar()).toHaveAttribute("data-state", "peek");
      expect(screen.getByText("Context panel")).toBeInTheDocument();

      movePointer(200);
      expect(sidebar()).toHaveAttribute("data-state", "peek");

      movePointer(400);
      expect(sidebar()).toHaveAttribute("data-state", "collapsed");
    });

    it("keeps the same button and workspace slot when pinned, so they can animate", () => {
      const { container } = renderCollapsed();
      const button = screen.getByRole("button", { name: "Expand sidebar" });
      hoverExpandButton();
      const slot = container.querySelector('[data-sidebar-part="workspace-slot"]');
      const brand = container.querySelector('[data-sidebar-part="brand"]');
      expect(slot).toBeInTheDocument();
      expect(brand).toBeInTheDocument();

      fireEvent.click(button);
      expect(screen.getByRole("button", { name: "Collapse sidebar" })).toBe(button);
      expect(container.querySelector('[data-sidebar-part="workspace-slot"]')).toBe(slot);
      expect(container.querySelector('[data-sidebar-part="brand"]')).toBe(brand);
    });

    it("does not show a stale expand tooltip after peeking", async () => {
      const user = userEvent.setup();
      renderCollapsed();
      const expand = screen.getByRole("button", { name: "Expand sidebar" });
      await user.hover(expand);
      expect(sidebar()).toHaveAttribute("data-state", "peek");

      await user.unhover(expand);
      movePointer(400);
      expect(sidebar()).toHaveAttribute("data-state", "collapsed");
      expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();
    });

    it("closes when the pointer leaves the window", () => {
      renderCollapsed();
      hoverExpandButton();
      fireEvent.mouseLeave(document.documentElement);
      expect(sidebar()).toHaveAttribute("data-state", "collapsed");
    });

    it("does not open from the rest of the collapsed sidebar or from touch", () => {
      renderCollapsed();
      fireEvent.pointerMove(sidebar(), { pointerType: "mouse" });
      hoverExpandButton("touch");
      expect(sidebar()).toHaveAttribute("data-state", "collapsed");
    });

    it("stays open after a click on the button", () => {
      renderCollapsed();
      hoverExpandButton();
      fireEvent.click(screen.getByRole("button", { name: "Keep sidebar open" }));
      movePointer(400);
      expect(sidebar()).toHaveAttribute("data-state", "open");
    });

    it.each(["Sessions", "Kanban", "Observability"])("stays open after a click on %s", (name) => {
      renderCollapsed();
      hoverExpandButton();
      fireEvent.click(screen.getByRole("link", { name }));
      movePointer(400);
      expect(sidebar()).toHaveAttribute("data-state", "open");
    });

    it("does not stay open when a section opens in a new tab", () => {
      renderCollapsed();
      hoverExpandButton();
      // jsdom cannot follow the link itself.
      document.addEventListener("click", (event) => event.preventDefault(), { once: true });
      fireEvent.click(screen.getByRole("link", { name: "Observability" }), { metaKey: true });
      movePointer(400);
      expect(sidebar()).toHaveAttribute("data-state", "collapsed");
    });

    it.each(["menu", "dialog", "alertdialog"])("waits for an open %s before closing", (role) => {
      renderCollapsed();
      hoverExpandButton();
      // Body pointer events stay enabled when a closing menu opens a dialog.
      const layer = document.createElement("div");
      layer.setAttribute("role", role);
      layer.dataset.state = "open";
      document.body.append(layer);
      try {
        movePointer(400);
        expect(sidebar()).toHaveAttribute("data-state", "peek");
      } finally {
        layer.remove();
      }
      movePointer(400);
      expect(sidebar()).toHaveAttribute("data-state", "collapsed");
    });

    it("keeps an unsaved session title", () => {
      renderCollapsed(<div data-editing>Title form</div>);
      hoverExpandButton();
      movePointer(400);
      expect(screen.getByText("Title form")).toBeInTheDocument();
    });
  });
});

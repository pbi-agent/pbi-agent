import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { SessionActionsContext } from "./sessionActions";
import { SessionWelcome } from "./SessionWelcome";

function renderWithActions() {
  const suggest = vi.fn();
  const { container } = render(
    <SessionActionsContext.Provider value={{ suggest, reply: vi.fn() }}>
      <SessionWelcome />
    </SessionActionsContext.Provider>,
  );
  const picture = () => Array.from(container.querySelectorAll('[data-slot="dot-matrix"] rect'), (cell) =>
    cell.hasAttribute("data-lit") ? "#" : ".").join("");
  return { suggest, picture };
}

describe("SessionWelcome", () => {
  it("renders the welcome heading", () => {
    render(<SessionWelcome />);

    expect(screen.getByRole("heading", { name: /work smart/i })).toBeInTheDocument();
    expect(screen.queryByText("Type a prompt below, or start from a draft.")).not.toBeInTheDocument();
  });

  it("lists the composer keys without actions while the composer is unavailable", () => {
    render(<SessionWelcome />);

    const keys = within(screen.getByRole("list", { name: "Composer keys" })).getAllByRole("listitem");
    for (const key of keys) expect(key.querySelector("kbd")).toHaveClass("border", "bg-transparent", "font-mono");
    expect(keys.map((key) => key.textContent)).toEqual(["$Skill", "/Command", "!Shell", "@File"]);
    expect(keys.map((key) => key.querySelector("kbd")?.textContent)).toEqual(["$", "/", "!", "@"]);
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "Drafts" })).not.toBeInTheDocument();
  });

  it("shows each draft in full and suggests exactly that text", async () => {
    const user = userEvent.setup();
    const { suggest } = renderWithActions();

    const drafts = within(screen.getByRole("list", { name: "Drafts" })).getAllByRole("button");
    expect(drafts).toHaveLength(3);
    await user.click(screen.getByRole("button", { name: /Run tests/ }));

    const prompt = "Run the relevant tests and summarize any failures.";
    expect(screen.getByRole("button", { name: /Run tests/ })).toHaveTextContent(prompt);
    expect(suggest).toHaveBeenCalledExactlyOnceWith(prompt);
  });

  it("draws the hovered or focused action on the display, then the logo again", async () => {
    const user = userEvent.setup();
    const { picture } = renderWithActions();
    const logo = picture();
    const pictures = new Set([logo]);

    for (const button of screen.getAllByRole("button")) {
      await user.hover(button);
      pictures.add(picture());
      await user.unhover(button);
      expect(picture()).toBe(logo);
    }
    expect(pictures.size).toBe(8);

    await user.tab();
    expect(screen.getByRole("button", { name: /Explore workspace/ })).toHaveFocus();
    const explore = picture();
    expect(explore).not.toBe(logo);
    // The pointer wins while both apply.
    await user.hover(screen.getByRole("button", { name: /Shell/ }));
    expect(picture()).not.toBe(explore);
    await user.unhover(screen.getByRole("button", { name: /Shell/ }));
    expect(picture()).toBe(explore);
  });

  it.each(["Explore workspace", "Review changes", "Run tests"])(
    "%s animates once and shows the final frame immediately with reduced motion",
    async (label) => {
      vi.useFakeTimers();
      const media = window.matchMedia("(prefers-reduced-motion: reduce)");
      const match = vi.spyOn(window, "matchMedia");
      try {
        const { picture } = renderWithActions();
        const draft = screen.getByRole("button", { name: new RegExp(label) });
        const logo = picture();
        fireEvent.pointerEnter(draft);
        const initial = picture();
        await act(() => vi.advanceTimersByTime(419));
        expect(picture()).toBe(initial);
        await act(() => vi.advanceTimersByTime(1));
        const final = picture();
        expect(final).not.toBe(initial);
        await act(() => vi.advanceTimersByTime(1000));
        expect(picture()).toBe(final);
        fireEvent.pointerLeave(draft);
        expect(picture()).toBe(logo);
        match.mockReturnValue({ ...media, matches: true });
        fireEvent.focus(draft);
        expect(picture()).toBe(final);
        await act(() => vi.advanceTimersByTime(500));
        expect(picture()).toBe(final);
      } finally {
        match.mockRestore();
        vi.useRealTimers();
      }
    },
  );

  it("uses a polite live region so assistive tech announces it", () => {
    render(<SessionWelcome />);

    const status = screen.getByRole("status");
    expect(status).toHaveAttribute("aria-live", "polite");
  });
});

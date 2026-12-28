import { fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { renderWithProviders } from "../../test/render";
import { Composer } from "./Composer";

const NAME = "Edit suggested message: Run the tests.";

function composer(overrides: Partial<React.ComponentProps<typeof Composer>> = {}) {
  return (
    <Composer
      inputEnabled
      sessionEnded={false}
      liveSessionId="live-1"
      supportsImageInputs
      interactiveMode={false}
      isSubmitting={false}
      onSubmit={vi.fn().mockResolvedValue(undefined)}
      nextPrompt="Run the tests."
      {...overrides}
    />
  );
}

describe("ComposerSuggestion", () => {
  it.each(["Tab", "click"])("edits with %s and sends only on submission", async (method) => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    renderWithProviders(composer({ onSubmit }));
    const box = screen.getByRole("textbox");
    await user.click(box);
    await user.keyboard("{Enter}");
    expect(onSubmit).not.toHaveBeenCalled();
    expect(box).toHaveValue("");

    expect(box).not.toHaveAttribute("placeholder");
    if (method === "Tab") await user.tab();
    else await user.click(screen.getByRole("button", { name: NAME }));
    await waitFor(() => expect(box).toHaveFocus());
    expect(box).toHaveValue("Run the tests.");
    expect(screen.queryByRole("button", { name: NAME })).not.toBeInTheDocument();
    expect(onSubmit).not.toHaveBeenCalled();
    await user.keyboard("{Backspace} now.{Enter}");
    expect(onSubmit).toHaveBeenCalledExactlyOnceWith({ text: "Run the tests now.", images: [] });
  });

  it("makes way for a draft and comes back", () => {
    renderWithProviders(composer());
    const box = screen.getByRole("textbox");
    expect(fireEvent.keyDown(box, { key: "Tab", shiftKey: true })).toBe(true);
    expect(box).toHaveValue("");
    fireEvent.change(box, { target: { value: " " } });
    expect(screen.queryByRole("button", { name: NAME })).not.toBeInTheDocument();
    fireEvent.change(box, { target: { value: "My own" } });
    expect(screen.queryByRole("button", { name: NAME })).not.toBeInTheDocument();
    expect(box).toHaveValue("My own");
    fireEvent.change(box, { target: { value: "" } });
    expect(screen.getByRole("button", { name: NAME })).toBeVisible();
  });

  it.each([
    ["there is none", { nextPrompt: null }],
    ["the assistant works", { inputEnabled: false, isProcessing: true }],
    ["a message is being sent", { isSubmitting: true }],
    ["the session ended", { sessionEnded: true }],
  ])("shows nothing when %s", (_, overrides) => {
    renderWithProviders(composer(overrides));
    expect(screen.queryByRole("button", { name: /suggested message/ })).not.toBeInTheDocument();
  });

  it("says why sending failed and keeps the editable draft", async () => {
    const user = userEvent.setup();
    renderWithProviders(composer({ onSubmit: vi.fn().mockRejectedValue(new Error("Offline.")) }));
    await user.click(screen.getByRole("button", { name: NAME }));
    const box = screen.getByRole("textbox");
    await waitFor(() => expect(box).toHaveFocus());
    await user.keyboard("{Enter}");
    await waitFor(() => expect(screen.getByText("Offline.")).toBeVisible());
    expect(box).toHaveValue("Run the tests.");
  });
});

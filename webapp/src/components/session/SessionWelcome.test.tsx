import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { SessionWelcome } from "./SessionWelcome";

describe("SessionWelcome", () => {
  it("renders the welcome heading", () => {
    render(<SessionWelcome />);

    expect(screen.getByText(/work smart/i)).toBeInTheDocument();
  });

  it("lists the composer hints with their keyboard hints", () => {
    render(<SessionWelcome />);

    const tipsList = screen.getByRole("list");
    const tips = within(tipsList).getAllByRole("listitem");
    expect(tips).toHaveLength(4);

    expect(screen.getByText("Send any prompt to begin")).toBeInTheDocument();
    expect(within(tips[0]).getByText("Use a skill")).toBeInTheDocument();

    const slashTip = tips.find((tip) =>
      within(tip).queryByText("Insert a saved command"),
    );
    expect(slashTip).toBeDefined();
    expect(slashTip!.querySelector("kbd")).toHaveTextContent("/");

    const shellTip = tips.find((tip) =>
      within(tip).queryByText("Run a shell command"),
    );
    expect(shellTip).toBeDefined();
    expect(shellTip!.querySelector("kbd")).toHaveTextContent("!");

    const mentionTip = tips.find((tip) =>
      within(tip).queryByText("Reference a workspace file"),
    );
    expect(mentionTip).toBeDefined();
    expect(mentionTip!.querySelector("kbd")).toHaveTextContent("@");
  });

  it("uses a polite live region so assistive tech announces it", () => {
    render(<SessionWelcome />);

    const status = screen.getByRole("status");
    expect(status).toHaveAttribute("aria-live", "polite");
  });
});

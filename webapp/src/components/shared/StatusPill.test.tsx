import { render, screen } from "@testing-library/react";
import { StatusPill } from "./StatusPill";

const cases = [
  ["running", "running"],
  ["started", "running"],
  ["starting", "running"],
  ["waiting_for_input", "running"],
  ["interrupted", "completed"],
  ["failed", "failed"],
] as const;

describe("StatusPill", () => {
  it.each(cases)("maps %s to the %s Badge variant", (status, variant) => {
    render(<StatusPill status={status} />);

    expect(screen.getByText(status).closest('[data-slot="badge"]')).toHaveAttribute("data-variant", variant);
  });

  it("can render with shared metadata badge sizing", () => {
    render(<StatusPill status="started" size="meta" />);

    const status = screen.getByText("started").closest('[data-slot="badge"]');
    expect(status).toHaveAttribute("data-variant", "running");
    expect(status).toHaveAttribute("data-size", "meta");
  });

  it.each(["completed", "ended", "idle", "pending"])("renders %s as plain metadata", (value) => {
    render(<StatusPill status={value}>ok</StatusPill>);

    const status = screen.getByText("ok").closest('[data-slot="badge"]');
    expect(status).toBeNull();
  });
});

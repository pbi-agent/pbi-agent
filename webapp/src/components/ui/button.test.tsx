import { render, screen } from "@testing-library/react";
import { Button } from "./button";

describe("Button", () => {
  it("styles completion options only by selection, not hover", () => {
    render(<Button variant="option" role="option" aria-selected>Plan</Button>);
    const option = screen.getByRole("option");
    expect(option).toHaveClass("aria-selected:bg-secondary");
    expect(option.className).not.toContain("hover:bg-");
  });

  it("uses generous horizontal padding for default text actions", () => {
    render(<Button>Save</Button>);

    const button = screen.getByRole("button", { name: "Save" });

    expect(button).toHaveAttribute("data-size", "default");
    expect(button).toHaveClass("px-4");
  });

  it("keeps compact icon buttons square", () => {
    render(
      <Button size="icon-sm" aria-label="Close">
        ×
      </Button>,
    );

    const button = screen.getByRole("button", { name: "Close" });

    expect(button).toHaveAttribute("data-size", "icon-sm");
    expect(button).toHaveClass("size-7");
    expect(button).not.toHaveClass("px-4");
  });

  it("keeps outline colors by default and applies an opt-in tone", () => {
    const { rerender } = render(<Button variant="outline">Usage</Button>);
    const button = screen.getByRole("button", { name: "Usage" });
    expect(button).toHaveClass("border-border", "hover:text-foreground");

    rerender(<Button variant="outline" tone="danger">Usage</Button>);
    expect(button).toHaveClass("border-current/40", "text-destructive", "hover:text-destructive");
    expect(button).not.toHaveClass("border-border");
    expect(button).not.toHaveClass("hover:text-foreground");
  });

  it("keeps the ghost hover by default and applies an opt-in hover tone", () => {
    const { rerender } = render(<Button variant="ghost">Approve</Button>);
    const button = screen.getByRole("button", { name: "Approve" });
    expect(button).toHaveClass("hover:bg-hover");

    rerender(<Button variant="ghost" hoverTone="danger">Approve</Button>);
    expect(button).toHaveClass("hover:bg-destructive/30");
    expect(button).not.toHaveClass("hover:bg-hover");
  });
});

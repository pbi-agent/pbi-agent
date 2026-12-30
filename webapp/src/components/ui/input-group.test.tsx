import { render, screen } from "@testing-library/react";
import { InputGroup, InputGroupAddon, InputGroupButton, InputGroupTextarea } from "./input-group";

describe("InputGroup", () => {
  it("rounds only opted-in icon buttons", () => {
    render(<>
      <InputGroupButton size="icon-sm">Default</InputGroupButton>
      <InputGroupButton size="icon-sm" round>Round</InputGroupButton>
    </>);
    expect(screen.getByText("Default")).not.toHaveClass("rounded-full");
    expect(screen.getByText("Round")).toHaveClass("rounded-full", "size-8");
  });

  it("dims only when its control is disabled, not any descendant", () => {
    render(
      <InputGroup data-testid="group">
        <InputGroupTextarea aria-label="Message" />
        <InputGroupAddon align="inline-end">
          <InputGroupButton disabled aria-label="Mic">mic</InputGroupButton>
        </InputGroupAddon>
      </InputGroup>,
    );

    const classes = screen.getByTestId("group").className.split(/\s+/);
    expect(classes.filter((name) => /^(dark:)?has-disabled:/.test(name))).toEqual([]);
    expect(classes).toEqual(
      expect.arrayContaining([
        "has-[[data-slot=input-group-control]:disabled]:opacity-50",
        "has-[[data-slot=input-group-control]:disabled]:bg-input/50",
        "dark:has-[[data-slot=input-group-control]:disabled]:bg-input/80",
      ]),
    );
    expect(screen.getByRole("textbox", { name: "Message" })).toHaveAttribute(
      "data-slot",
      "input-group-control",
    );
  });

  it("keeps the default look unless the raised variant is requested", () => {
    render(<InputGroup data-testid="group" />);

    const group = screen.getByTestId("group");
    expect(group).toHaveAttribute("data-variant", "default");
    expect(group).toHaveClass("border-input", "has-[[data-slot=input-group-control]:focus-visible]:border-ring");
    for (const name of ["bg-card", "shadow-sm", "hover:border-foreground/70"]) {
      expect(group).not.toHaveClass(name);
    }
  });

  it("raised variant replaces the default border, focus edge and surface", () => {
    render(<InputGroup data-testid="group" variant="raised" hoverBorder />);

    const group = screen.getByTestId("group");
    expect(group).toHaveClass("rounded-2xl");
    expect(group).toHaveAttribute("data-variant", "raised");
    expect(group).toHaveClass(
      "border-foreground/50",
      "bg-card",
      "shadow-sm",
      "hover:border-foreground/70",
      "has-[[data-slot=input-group-control]:focus-visible]:border-primary",
    );
    for (const name of ["border-input", "has-[[data-slot=input-group-control]:focus-visible]:border-ring"]) {
      expect(group).not.toHaveClass(name);
    }
  });
});

import { render, screen } from "@testing-library/react";
import { ItemDescription, ItemTitle } from "./item";

it("keeps compact item text by default and allows the full permission scope to wrap", () => {
  render(<>
    <ItemTitle>Title</ItemTitle>
    <ItemDescription>Description</ItemDescription>
    <ItemTitle wrap>Question</ItemTitle>
    <ItemDescription wrap>Scope</ItemDescription>
  </>);
  expect(screen.getByText("Title")).toHaveClass("line-clamp-1");
  expect(screen.getByText("Description")).toHaveClass("line-clamp-2");
  for (const text of ["Question", "Scope"]) {
    expect(screen.getByText(text)).toHaveClass("line-clamp-none");
    expect(screen.getByText(text).className).not.toMatch(/line-clamp-[12]/);
  }
});

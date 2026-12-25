import { render } from "@testing-library/react";
import { Card, CardContent, CardFooter } from "./card";

it("drops bottom padding only for its own footer, not a nested card's", () => {
  const { container } = render(
    <Card>
      <CardContent>
        <Card><CardFooter>Actions</CardFooter></Card>
      </CardContent>
    </Card>,
  );
  const [outer, inner] = container.querySelectorAll('[data-slot="card"]');

  expect(outer.className).toContain("has-[>[data-slot=card-footer]]:pb-0");
  expect(outer.matches(":has(> [data-slot=card-footer])")).toBe(false);
  expect(inner.matches(":has(> [data-slot=card-footer])")).toBe(true);
});

import { render } from "@testing-library/react";
import { expect, it } from "vitest";
import { MiddleCrop } from "./MiddleCrop";

it("keeps the end of a long name apart, so that the middle is cropped", () => {
  const { container, rerender } = render(<MiddleCrop text="feature/checkout-with-cards" />);
  expect([...container.querySelectorAll("[data-middle-crop] > span")].map((part) => part.textContent)).toEqual(["feature/checkout-wit", "h-cards"]);
  rerender(<MiddleCrop text="main" />);
  expect(container.querySelector("[data-middle-crop]")).toBeNull();
  expect(container).toHaveTextContent("main");
});

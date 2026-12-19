import { expect, it } from "vitest";
import { usageSeries } from "./usageSeries";

it("reserves token type colors even when more models need generated colors", () => {
  const date = "2026-12-19";
  const models = ["a", "b", "c", "d", "e", "f", "g"];
  const day = {
    date,
    tokens: 7,
    input_tokens: 5,
    cached_tokens: 2,
    output_tokens: 2,
    runs: 7,
    cost: 0,
    errors: 0,
    models: models.map((model) => ({ model, tokens: 1 })),
  };
  const { types, modelSegments } = usageSeries(
    [day],
    models,
    date,
    date,
    false,
    false,
  );
  const colors = [...types, ...modelSegments].map((segment) => segment.color);
  expect(new Set(colors).size).toBe(models.length + 3);
});

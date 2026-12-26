import { act, render, screen } from "@testing-library/react";
import { Suspense } from "react";
import { preloadable } from "./preloadable";

function View({ name }: { name: string }) {
  return <p>Hello {name}</p>;
}

it("shows a preloaded view without its placeholder", async () => {
  const load = vi.fn(() => Promise.resolve(View));
  const Page = preloadable(load);
  await Page.preload();
  await Page.preload();
  render(<Suspense fallback="Loading"><Page name="you" /></Suspense>);
  expect(screen.getByText("Hello you")).toBeInTheDocument();
  expect(load).toHaveBeenCalledTimes(1);
});

it("shows the placeholder while the code of a view is on its way", async () => {
  let arrive: (component: typeof View) => void = () => undefined;
  const Page = preloadable(() => new Promise<typeof View>((resolve) => { arrive = resolve; }));
  render(<Suspense fallback="Loading"><Page name="you" /></Suspense>);
  expect(screen.getByText("Loading")).toBeInTheDocument();
  act(() => arrive(View));
  expect(await screen.findByText("Hello you")).toBeInTheDocument();
});

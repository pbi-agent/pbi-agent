import { act, renderHook } from "@testing-library/react";
import { expect, it } from "vitest";
import { usePlaceChoice } from "./useNewSessionPlace";

it("forgets the chosen worktree when the workspace changes", () => {
  const { result, rerender } = renderHook(({ workspace }) => usePlaceChoice(true, workspace), { initialProps: { workspace: "/a" } });
  act(() => result.current.choose({ kind: "existing", path: "/trees/fix", name: "Fix" }));
  rerender({ workspace: "/a" });
  expect(result.current.folder).toBe("/trees/fix");
  rerender({ workspace: "/b" });
  expect(result.current.choice).toBeNull();
  expect(result.current.folder).toBeNull();
});

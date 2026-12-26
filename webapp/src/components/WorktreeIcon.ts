import { createLucideIcon } from "lucide-react";

/** A line of work that goes on, and one that leaves it. */
export const WorktreeIcon = createLucideIcon("worktree", [
  ["path", { d: "M2 6h19.5", key: "main" }],
  ["path", { d: "m17.5 2 4 4-4 4", key: "main-head" }],
  ["path", { d: "M4.5 6c5.5 0 5 12 11.5 12h5.5", key: "side" }],
  ["path", { d: "m17.5 14 4 4-4 4", key: "side-head" }],
]);

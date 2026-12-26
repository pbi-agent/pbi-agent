import type { GitBranch, GitBranches } from "../../types";

export type BranchChoice =
  | { kind: "go"; key: string; branch: GitBranch }
  | { kind: "create"; key: string; name: string; start: "main" | "here"; from: string }
  | { kind: "move"; key: string; name: string };

/** People type names with spaces, which git does not accept. */
export function branchName(text: string): string {
  return text.trim().replace(/\s+/g, "-");
}

/** Titles such as `fix(cart): round it`, where branches are named `fix/round-it`. */
const TYPED_TITLE = /^(feat|fix|docs|chore|refactor|test|perf|build|ci|style|revert)(\([^)]*\))?!?:\s*/i;

/** A name for a branch that takes over a commit, from the title of that commit. */
export function nameFromTitle(title: string): string {
  const words = title.replace(TYPED_TITLE, "$1/").toLowerCase().normalize("NFKD").replace(/[^a-z0-9/]+/g, "-").replace(/^[-/]+|[-/]+$/g, "");
  return words.slice(0, 40).replace(/[-/]+$/, "") || "new-branch";
}

export function matchesBranch(branch: GitBranch, query: string): boolean {
  const text = `${branch.name} ${branch.title}`.toLowerCase();
  return query.trim().toLowerCase().split(/\s+/).every((word) => text.includes(word));
}

/** What the list offers for a typed text: branches to go to, then ways to start one. */
export function branchChoices({ main, branches }: GitBranches, current: string | null, query: string): BranchChoice[] {
  const name = branchName(query);
  const choices: BranchChoice[] = branches
    .filter((branch) => matchesBranch(branch, query))
    .map((branch) => ({ kind: "go", key: `go:${branch.name}`, branch }));
  if (!name || branches.some((branch) => branch.name === name)) return choices;
  if (main !== null && main !== current) choices.push({ kind: "create", key: "create:main", name, start: "main", from: main });
  choices.push({ kind: "create", key: "create:here", name, start: "here", from: current ?? "here" });
  return choices;
}

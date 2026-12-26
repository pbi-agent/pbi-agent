import { timeAgo } from "@/lib/timeAgo";
import type { GitCommit } from "../../types";

/** When a commit was made, and whether a server has it. */
export function commitDetail(commit: GitCommit, hasServer: boolean): string {
  return hasServer && commit.local ? `${timeAgo(commit.date)}, only here` : timeAgo(commit.date);
}

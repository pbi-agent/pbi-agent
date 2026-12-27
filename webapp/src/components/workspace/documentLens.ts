import { msg } from "@/i18n";
import type { GitFileStatus } from "../../types";
import { isMarkdownPath, isSvgPath, isTextPath } from "./useWorkspaceFile";

/** How a file shows: rendered, only its changes, or all of its lines. */
export type DocumentLens = "preview" | "diff" | "full";

export type LensOption = { lens: DocumentLens; label: string };

/** The ways a file can be shown, most useful first. */
export function lensOptions(path: string, { status, changed, complete }: {
  status: GitFileStatus | null;
  changed: boolean;
  complete: boolean;
}): LensOption[] {
  const rendered = isMarkdownPath(path) || !isTextPath(path) || isSvgPath(path);
  const options: LensOption[] = [];
  if (changed) options.push({ lens: "diff", label: "Diff" });
  if (status === "D") return options;
  if (isTextPath(path) && complete) options.push({ lens: "full", label: rendered ? "Source" : msg("workspace.full") });
  // Only the lines around the changes of a very long file are known, which is no page to render.
  if (rendered && (complete || !isMarkdownPath(path))) options.push({ lens: "preview", label: msg("common.previewAction") });
  return options;
}

/** Shows what was asked for if the file has it, else what suits the file. */
export function pickLens(options: readonly LensOption[], wanted: DocumentLens | null, pointsAtLines: boolean): DocumentLens {
  const has = (lens: DocumentLens) => options.some((option) => option.lens === lens);
  if (wanted && has(wanted)) return wanted;
  // Lines only have numbers in the source.
  if (pointsAtLines && has("full")) return "full";
  if (has("preview")) return "preview";
  return has("full") ? "full" : "diff";
}

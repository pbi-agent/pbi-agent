import { useContext, type ReactNode } from "react";
import { OpenWorkspaceFileLinkContext, WorkspaceRootContext, workspaceFileTargetForLink } from "./workspaceFileLinks";

// Either `[label](path)` or a bare path with a directory and a file extension.
// Bare names such as `Node.js` stay text; the surrounding checks skip URLs.
const FILE_REFERENCE = new RegExp(
  String.raw`\[([^\]\n]+)\]\(([^()\s]+)\)`
  + String.raw`|(?<![^\s([{"'\x60,;=])((?:/|\.{1,2}/)?(?:[\p{L}\p{N}_@.+-]+/)+[\p{L}\p{N}_@.+-]*\.[A-Za-z][A-Za-z0-9]{0,9}(?::\d+(?:-\d+|:\d+)?)?)(?=$|[\s)\]}"'\x60,;:!?]|\.(?:\s|$))`,
  "gu",
);
const noFiles: ReadonlySet<string> = new Set();

function hrefFor(match: RegExpMatchArray): string | null {
  const [, , target, path] = match;
  if (target) return target;
  // `example.com/page.html` is a site, not a workspace folder.
  if (/^[^./][^/]*\.[^/]*\//.test(path)) return null;
  const [, file, line] = /^(.*?)(:\d.*)?$/.exec(path)!;
  return file.split("/").map(encodeURIComponent).join("/") + (line ?? "");
}

/** Plain text whose workspace file references open the in-app preview. */
export function FilePathText({ text }: { text: string }) {
  const open = useContext(OpenWorkspaceFileLinkContext);
  const root = useContext(WorkspaceRootContext);
  if (!open) return text;
  const parts: ReactNode[] = [];
  let end = 0;
  for (const match of text.matchAll(FILE_REFERENCE)) {
    const href = hrefFor(match);
    if (!href || !workspaceFileTargetForLink(href, window.location.origin, noFiles, root)) continue;
    parts.push(text.slice(end, match.index), (
      <button key={match.index} type="button" onClick={() => open(href)}
        className="cursor-pointer text-left text-primary underline underline-offset-2 wrap-anywhere hover:text-primary/80 focus-visible:ring-2 focus-visible:ring-ring">
        {match[1] ?? match[3]}
      </button>
    ));
    end = match.index + match[0].length;
  }
  return parts.length ? <>{parts}{text.slice(end)}</> : text;
}

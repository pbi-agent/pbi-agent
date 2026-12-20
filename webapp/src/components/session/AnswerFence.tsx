import { createContext, lazy, Suspense, useContext } from "react";
import type { Components } from "react-markdown";
import { codeFenceFromPreChildren, MarkdownCodeSnippet } from "../shared/MarkdownContent";
import { ErrorBoundary } from "../shared/ErrorBoundary";
import { CopyShortcut } from "../shared/CopyShortcut";
import { Skeleton } from "../ui/skeleton";

const VisualBlock = lazy(() => import("./VisualBlock"));
export const AnswerSource = createContext({ content: "", streaming: false });

// CommonMark treats EOF as an implicit closing fence, including mid-stream.
function explicitlyClosed(block: string) {
  const marker = /^(`{3,}|~{3,})/.exec(block)?.[1];
  const last = block.slice(block.lastIndexOf("\n") + 1).replace(/^[ >\t]+/, "").trimEnd();
  return !!marker && last.startsWith(marker) && /^(`+|~+)$/.test(last);
}

export const AnswerFence: NonNullable<Components["pre"]> = ({ node, children }) => {
  const { content, streaming } = useContext(AnswerSource);
  const { language, text } = codeFenceFromPreChildren(children);
  if (language !== "visual") return <MarkdownCodeSnippet language={language} text={text} />;
  const block = content.slice(node?.position?.start.offset, node?.position?.end.offset);
  const closed = explicitlyClosed(block);
  const loading = <Skeleton className="my-3 h-24" role="status" aria-label="Preparing visual" />;
  if (!closed && streaming) return loading;
  const fallback = <VisualSource text={text} invalid />;
  if (!closed || text.length > 32768) return fallback;
  return (
    <ErrorBoundary key={text} fallback={fallback}>
      <Suspense fallback={loading}>
        <VisualBlock text={text} />
      </Suspense>
    </ErrorBoundary>
  );
};

export function VisualSource({ text, invalid = false }: { text: string; invalid?: boolean }) {
  return (
    <details className="mt-1 text-xs text-muted-foreground">
      <summary className="cursor-pointer">{invalid && "Visual unavailable · "}View source</summary>
      <CopyShortcut text={text} ariaLabel="Copy visual JSON" variant="ghost" />
      <pre className="max-h-64 overflow-auto">{text}</pre>
    </details>
  );
}

import { createContext, lazy, Suspense, useContext } from "react";
import type { Components } from "react-markdown";
import { codeFenceFromPreChildren, MarkdownCodeSnippet, MarkdownSource } from "../shared/MarkdownContent";
import { ErrorBoundary } from "../shared/ErrorBoundary";
import { CopyShortcut } from "../shared/CopyShortcut";
import { Skeleton } from "../ui/skeleton";

const VisualBlock = lazy(() => import("./VisualBlock"));
export const AnswerStreaming = createContext(false);

// A real closer occupies a source line omitted from the parsed code. Let
// CommonMark decide indentation and container prefixes rather than stripping them.
function explicitlyClosed(block: string, text: string, lineSpan: number) {
  if (!/^(`{3,}|~{3,})/.test(block) || !/(`{3}|~{3})[ \t]*$/.test(block)) return false;
  const codeLines = text ? text.split(/\r\n?|\n/).length : 0;
  return lineSpan === codeLines + 1;
}

export const AnswerFence: NonNullable<Components["pre"]> = ({ node, children }) => {
  const source = useContext(MarkdownSource);
  const streaming = useContext(AnswerStreaming);
  const { language, text } = codeFenceFromPreChildren(children);
  const block = source.slice(node?.position?.start.offset, node?.position?.end.offset);
  const position = node?.position;
  const closed = position && explicitlyClosed(block, text, position.end.line - position.start.line);
  if (language !== "visual") {
    return <MarkdownCodeSnippet language={language} text={text} streaming={streaming && !closed} liveAnswer={language === "mermaid" ? streaming : undefined} />;
  }
  const loading = <Skeleton className="my-3 h-24" role="status" aria-label="Preparing visual" />;
  if (!closed && streaming) return loading;
  const fallback = <VisualSource text={text} />;
  if (!closed || text.length > 32768) return fallback;
  return (
    <ErrorBoundary key={text} fallback={fallback}>
      <Suspense fallback={loading}>
        <VisualBlock text={text} />
      </Suspense>
    </ErrorBoundary>
  );
};

export function VisualSource({ text }: { text: string }) {
  return (
    <details className="mt-1 text-xs text-muted-foreground">
      <summary className="cursor-pointer">Visual unavailable. View source</summary>
      <CopyShortcut text={text} ariaLabel="Copy visual JSON" variant="ghost" />
      <pre className="max-h-64 overflow-auto">{text}</pre>
    </details>
  );
}

import { useTranslation } from "react-i18next";
import { msg } from "@/i18n";
import { createContext, lazy, Suspense, useCallback, useContext, useLayoutEffect, useMemo, useState } from "react";
import type { Components } from "react-markdown";
import { codeFenceFromPreChildren, MarkdownCodeSnippet, MarkdownOffset, MarkdownSource } from "../shared/MarkdownContent";
import { DiagramFinished } from "../shared/MermaidDiagram";
import { ErrorBoundary } from "../shared/ErrorBoundary";
import { CopyShortcut } from "../shared/CopyShortcut";
import { Skeleton } from "../ui/skeleton";

const VisualBlock = lazy(() => import("./VisualBlock"));
export const AnswerStreaming = createContext(false);
export function useAnswerPlayback(streaming: boolean) {
  const [live, setLive] = useState(streaming);
  if (streaming && !live) setLive(true);
  const [limit, setLimit] = useState(Infinity);
  const [played, setPlayed] = useState(0);
  const hold = useCallback((end: number) => {
    setLimit(current => Math.min(current, end));
    return () => setLimit(current => current === end ? Infinity : current);
  }, []);
  const playback = useMemo(() => live ? { hold, played, setPlayed } : null, [live, hold, played]);
  return { limit, playback };
}

export const AnswerPlayback = createContext<ReturnType<typeof useAnswerPlayback>["playback"]>(null);

function AnswerDiagram({ end, text }: { end?: number; text: string }) {
  const playback = useContext(AnswerPlayback);
  const streaming = useContext(AnswerStreaming);
  const offset = useContext(MarkdownOffset);
  const boundary = end ? offset + end : 0;
  const { hold, setPlayed, played = 0 } = playback ?? {};
  const [skip] = useState(Boolean(boundary && boundary <= played));
  const finish = useCallback(() => setPlayed?.(current => Math.max(current, boundary)), [boundary, setPlayed]);
  // Register before paint, including when one snapshot contains multiple fences.
  // The earliest boundary wins; later diagrams mount again as each hold ends.
  useLayoutEffect(() => {
    if (boundary > played) return hold?.(boundary);
  }, [boundary, played, hold]);
  return (
    <DiagramFinished value={skip ? null : playback ? finish : undefined}>
      <MarkdownCodeSnippet language="mermaid" text={text} streaming={streaming && !end} liveAnswer={!!playback} />
    </DiagramFinished>
  );
}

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
  if (language === "mermaid") {
    return <AnswerDiagram end={closed ? position.end.offset : undefined} text={text} />;
  }
  if (language !== "visual") {
    return <MarkdownCodeSnippet language={language} text={text} streaming={streaming && !closed} />;
  }
  const loading = <Skeleton className="my-3 h-24" role="status" aria-label={msg("session.preparingVisual")} />;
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
  const { t: msg } = useTranslation("ui");
  return (
    <details className="mt-1 text-xs text-muted-foreground">
      <summary className="cursor-pointer">{msg("session.visualUnavailableViewSource")}</summary>
      <CopyShortcut text={text} ariaLabel={msg("session.copyVisualJSON")} variant="ghost" />
      <pre className="max-h-64 overflow-auto">{text}</pre>
    </details>
  );
}

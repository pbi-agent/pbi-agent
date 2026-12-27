import { useTranslation } from "react-i18next";
import {
  Children,
  createContext,
  isValidElement,
  memo,
  useContext,
  useMemo,
  useRef,
  useState,
  type ReactElement,
  type ReactNode,
} from "react";
import ReactMarkdown, { defaultUrlTransform, type Components, type Options } from "react-markdown";

type PluggableList = NonNullable<Options["remarkPlugins"]>;
import remarkGfm from "remark-gfm";

import { CodeBlock } from "@/components/ui/code-block";
import { cn } from "@/lib/utils";
import { StreamingEnd, StreamingProse } from "./StreamingProse";
import { splitMarkdown } from "@/lib/markdownBlocks";
import { useMathPlugin } from "@/lib/mathPlugin";
import { extensionForLanguage } from "@/lib/code-language";
import { toCsv } from "@/lib/download";
import { DownloadShortcut } from "./DownloadShortcut";
import { DiagramActions, DiagramSkeleton, DiagramView, MermaidDiagram, useDiagram } from "./MermaidDiagram";
import { CopyShortcut } from "./CopyShortcut";
import { PlayIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  SHELL_SNIPPET_LANGUAGES,
  useTerminalStore,
} from "@/components/terminal/terminalStore";

/** Source of the block being rendered; node positions are offsets into it. */
export const MarkdownSource = createContext("");
export const MarkdownOffset = createContext(0);
const CopyableSnippetContext = createContext(false);

type ElementWithChildren = ReactElement<{ children?: ReactNode }>;
type CodeElement = ReactElement<{ className?: string; children?: ReactNode }>;

function isElementWithChildren(value: ReactNode): value is ElementWithChildren {
  return isValidElement<{ children?: ReactNode }>(value);
}

/** Intrinsic tag of a rendered markdown node, including overridden components. */
function tagOf(element: ReactElement): string | undefined {
  if (typeof element.type === "string") {
    return element.type;
  }
  const node = (element.props as { node?: { tagName?: unknown } }).node;
  return typeof node?.tagName === "string" ? node.tagName : undefined;
}

function reactNodeToText(value: ReactNode): string {
  if (value === null || value === undefined || typeof value === "boolean") {
    return "";
  }
  if (typeof value === "string" || typeof value === "number") {
    return String(value);
  }
  if (Array.isArray(value)) {
    return (value as ReactNode[]).map((child) => reactNodeToText(child)).join("");
  }
  if (isElementWithChildren(value)) {
    // KaTeX renders a formula twice; copy its TeX source once instead.
    const { className, children } = value.props as { className?: string; children?: ReactNode };
    return className === "katex" ? `$$${texSource(children)}$$` : reactNodeToText(children);
  }
  return "";
}

function texSource(value: ReactNode): string {
  if (Array.isArray(value)) return (value as ReactNode[]).map(texSource).join("");
  if (!isElementWithChildren(value)) return "";
  return tagOf(value) === "annotation" ? reactNodeToText(value.props.children) : texSource(value.props.children);
}

function stripSingleTrailingNewline(value: string): string {
  return value.endsWith("\n") ? value.slice(0, -1) : value;
}

function codeElementFromPreChildren(children: ReactNode): CodeElement | undefined {
  let codeElement: CodeElement | undefined;
  Children.forEach(children, (child) => {
    if (codeElement || !isValidElement<{ className?: string; children?: ReactNode }>(child)) {
      return;
    }
    if (tagOf(child) === "code") {
      codeElement = child;
    }
  });
  return codeElement;
}

function languageFromCodeClass(className: string | undefined): string | undefined {
  if (!className) {
    return undefined;
  }
  for (const token of className.split(/\s+/)) {
    const match = /^(?:language|lang)-(.+)$/.exec(token);
    const language = match?.[1]?.trim().toLowerCase();
    if (language) {
      return language;
    }
  }
  return undefined;
}

export function codeFenceFromPreChildren(children: ReactNode): {
  language?: string;
  text: string;
} {
  const codeElement = codeElementFromPreChildren(children);
  return {
    language: languageFromCodeClass(codeElement?.props.className),
    text: stripSingleTrailingNewline(
      reactNodeToText(codeElement?.props.children ?? children),
    ),
  };
}

function normalizeTableCell(value: ReactNode): string {
  return reactNodeToText(value).replace(/[\t\n\r ]+/g, " ").trim();
}

function collectTableCells(children: ReactNode): ReactNode[] {
  const cells: ReactNode[] = [];

  function visit(value: ReactNode): void {
    Children.forEach(value, (child) => {
      if (!isElementWithChildren(child)) {
        return;
      }
      if (tagOf(child) === "th" || tagOf(child) === "td") {
        cells.push(child.props.children);
        return;
      }
      visit(child.props.children);
    });
  }

  visit(children);
  return cells;
}

function collectTableRows(children: ReactNode): ReactNode[][] {
  const rows: ReactNode[][] = [];

  function visit(value: ReactNode): void {
    Children.forEach(value, (child) => {
      if (!isElementWithChildren(child)) {
        return;
      }
      if (tagOf(child) === "tr") {
        const cells = collectTableCells(child.props.children);
        if (cells.length > 0) {
          rows.push(cells);
        }
        return;
      }
      visit(child.props.children);
    });
  }

  visit(children);
  return rows;
}

function tableChildrenToRows(children: ReactNode): string[][] {
  return collectTableRows(children).map((row) => row.map(normalizeTableCell));
}

function collectListItems(children: ReactNode): ReactNode[] {
  const items: ReactNode[] = [];

  function visit(value: ReactNode): void {
    Children.forEach(value, (child) => {
      if (!isElementWithChildren(child)) {
        return;
      }
      if (tagOf(child) === "li") {
        items.push(child.props.children);
        return;
      }
      visit(child.props.children);
    });
  }

  visit(children);
  return items;
}

function listChildrenToText(children: ReactNode, ordered: boolean): string {
  const items = collectListItems(children);
  if (items.length === 0) {
    return reactNodeToText(children).trim();
  }
  return items
    .map((item, index) => {
      const marker = ordered ? `${index + 1}.` : "-";
      return `${marker} ${reactNodeToText(item).trim()}`.trimEnd();
    })
    .join("\n");
}

type SnippetKind = "code" | "table" | "blockquote" | "list";

const blockquoteClassName =
  "my-3 rounded-sm bg-muted px-4 py-2 text-muted-foreground";
const tableClassName = "min-w-full border-collapse text-xs";

function MarkdownTableScroll({ children }: { children: ReactNode }) {
  return (
    <div className="my-3 max-w-full min-w-0 overflow-x-auto" data-markdown-table-scroll="">
      {children}
    </div>
  );
}

function CopyableSnippet({
  children,
  kind,
  text,
  inlineCopy = false,
  actions,
}: {
  children: ReactNode;
  kind: SnippetKind;
  text: string;
  inlineCopy?: boolean;
  /** Extra controls shown next to the copy button. */
  actions?: ReactNode;
}) {
  const { t: msg } = useTranslation("ui");
  const insideCopyableSnippet = useContext(CopyableSnippetContext);
  if (insideCopyableSnippet || text.trim().length === 0) {
    return <>{children}</>;
  }

  return (
    <div
      className={cn(
        "group/snippet relative *:my-0",
        kind === "list" ? "mt-2 mb-3" : "my-3",
      )}
      data-markdown-copyable-snippet={kind}
    >
      {inlineCopy ? null : <div className={cn(
        "pointer-events-none absolute z-10 flex gap-1 opacity-0 transition-opacity group-focus-within/snippet:pointer-events-auto group-focus-within/snippet:opacity-100 group-hover/snippet:pointer-events-auto group-hover/snippet:opacity-100",
        kind === "code" ? "top-1 right-1.5" : "top-2 right-2",
      )}>
        {actions}
        <CopyShortcut
          text={text}
          ariaLabel={msg("other.copySnippet")}
          size={kind === "code" ? "icon-xs" : "icon-sm"}
        />
      </div>}
      <CopyableSnippetContext.Provider value>
        {children}
      </CopyableSnippetContext.Provider>
    </div>
  );
}

function RunInTerminalButton({ command }: { command: string }) {
  const { t: msg } = useTranslation("ui");
  const runCommand = useTerminalStore((state) => state.runCommand);
  return (
    <Button
      type="button"
      variant="outline"
      size="xs"
      aria-label={msg("other.runSnippetInTerminal")}
      title={msg("other.runInTerminal")}
      data-run-in-terminal=""
      onClick={() => runCommand(command)}
    >
      <PlayIcon data-icon="inline-start" aria-hidden="true" />
      {msg("other.run")}
    </Button>
  );
}

function useSnippetDiagram(language: string | undefined, text: string, streaming: boolean) {
  const mermaid = language === "mermaid";
  const svg = useDiagram(mermaid && !streaming ? text : null);
  return mermaid ? svg : null;
}

export function MarkdownCodeSnippet({
  language,
  text,
  streaming = false,
  liveAnswer = streaming,
}: {
  language?: string;
  text: string;
  liveAnswer?: boolean;
  streaming?: boolean;
}) {
  const { t: msg } = useTranslation("ui");
  // Streamed code keeps its live rendering once complete, so it never flashes.
  const [live, setLive] = useState(liveAnswer);
  if (streaming && !live) setLive(true);
  const source = <CodeBlock value={text} language={language} live={live} variant="markdown" />;
  const languageLabel = language ?? "text";
  const runnable = language !== undefined && SHELL_SNIPPET_LANGUAGES.has(language);
  const diagram = useSnippetDiagram(language, text, streaming);
  const inlineActions = runnable || !!diagram;
  const diagramRef = useRef<HTMLDivElement>(null);
  if (diagram === undefined) return <DiagramSkeleton />;
  const actions = streaming ? null : diagram ? <DiagramActions text={text} svg={diagram} container={diagramRef} /> : (
    <DownloadShortcut
      ariaLabel={msg("other.downloadSnippet")}
      size="icon-xs"
      file={() => ({ name: `snippet.${extensionForLanguage(language)}`, content: `${text}\n`, type: "text/plain" })}
    />
  );
  return (
    <CopyableSnippet kind="code" text={text} inlineCopy={inlineActions} actions={actions}>
      <div
        className="overflow-hidden rounded-md border border-border bg-muted"
        data-markdown-code-snippet
        data-language={languageLabel}
      >
        <div
          className={cn(
            "flex min-h-8 items-center gap-2 border-b border-border py-1 pl-3",
            inlineActions ? "pr-1.5" : "pr-16",
          )}
        >
          <span className="font-mono text-xs text-muted-foreground" data-markdown-code-language>{languageLabel}</span>
          {diagram ? <div className="ml-auto flex items-center gap-1">{actions}</div> : null}
          {runnable ? (
            <div className="ml-auto flex items-center gap-1">
              <div className="pointer-events-none flex gap-1 opacity-0 transition-opacity group-focus-within/snippet:pointer-events-auto group-focus-within/snippet:opacity-100 group-hover/snippet:pointer-events-auto group-hover/snippet:opacity-100">
                {actions}
                <CopyShortcut text={text} ariaLabel={msg("other.copySnippet")} size="icon-xs" />
              </div>
              <RunInTerminalButton command={text} />
            </div>
          ) : null}
        </div>
        {diagram ? <DiagramView expand={live} ref={diagramRef} svg={diagram} /> : source}
      </div>
    </CopyableSnippet>
  );
}

// `README.md:42` parses as scheme `readme.md:`, which the default transform
// blanks. Keep these file-with-line links (the name must contain a dot and the
// rest is only digits, so no executable scheme can pass) for the timeline's
// workspace-file click handler.
const FILE_LINE_HREF = /^[^/:?#\s]*\.[^/:?#\s]*:\d+(?:-\d+|:\d+)?(?:[?#].*)?$/;

function markdownUrlTransform(url: string): string {
  return FILE_LINE_HREF.test(url) ? url : defaultUrlTransform(url);
}

export function MarkdownLink({ children, href, title }: { children?: ReactNode; href?: string; title?: string }) {
  const external = href !== undefined && /^(?:https?:)?\/\//i.test(href);
  return (
    <a href={href} title={title} target={external ? "_blank" : undefined}
      rel={external ? "noopener noreferrer" : undefined}
      className="text-primary underline underline-offset-2 transition-colors hover:text-primary/80">
      {children}
    </a>
  );
}

const baseMarkdownComponents: Components = {
  p({ children, node }) {
    return <p className="mb-3 leading-relaxed last:mb-0">
      <StreamingProse end={node?.position?.end.offset}>{children}</StreamingProse>
    </p>;
  },
  h1({ children }) {
    return <h1 className="mt-4 mb-2 text-xl font-semibold first:mt-0">{children}</h1>;
  },
  h2({ children }) {
    return <h2 className="mt-4 mb-2 text-lg font-semibold first:mt-0">{children}</h2>;
  },
  h3({ children }) {
    return <h3 className="mt-4 mb-2 text-base font-semibold first:mt-0">{children}</h3>;
  },
  h4({ children }) {
    return <h4 className="mt-4 mb-2 text-sm font-semibold first:mt-0">{children}</h4>;
  },
  a: MarkdownLink,
  ul({ children }) {
    return <ul className="mt-2 mb-3 list-disc pl-5">{children}</ul>;
  },
  ol({ children }) {
    return <ol className="mt-2 mb-3 list-decimal pl-5">{children}</ol>;
  },
  li({ children, node }) {
    return <li className="mb-1 leading-relaxed last:mb-0">
      <StreamingProse end={node?.position?.end.offset}>{children}</StreamingProse>
    </li>;
  },
  blockquote({ children }) {
    return <blockquote className={blockquoteClassName}>{children}</blockquote>;
  },
  code({ children, className }) {
    // Fenced blocks keep their language class; `pre` renders their text itself.
    if (className) {
      return <code className={className}>{children}</code>;
    }
    return (
      <code className="rounded-sm border border-border bg-muted px-1 py-0.5 font-mono text-xs text-primary">
        {children}
      </code>
    );
  },
  pre({ children }) {
    const { language, text } = codeFenceFromPreChildren(children);
    const source = (
      <pre className="my-3 overflow-x-auto rounded-md border border-border bg-muted p-4 font-mono text-xs leading-relaxed">
        <code>{text}</code>
      </pre>
    );
    return language === "mermaid" ? <MermaidDiagram text={text}>{source}</MermaidDiagram> : source;
  },
  table({ children }) {
    return (
      <MarkdownTableScroll>
        <table className={tableClassName}>{children}</table>
      </MarkdownTableScroll>
    );
  },
  th({ children }) {
    return (
      <th className="border-b border-border px-3 py-2 text-left align-top font-medium whitespace-nowrap text-muted-foreground">
        {children}
      </th>
    );
  },
  td({ children }) {
    return (
      <td className="border-b border-border/60 px-3 py-2 text-left align-top whitespace-nowrap">
        {children}
      </td>
    );
  },
  hr() {
    return <hr className="my-4 border-0 border-t border-border" />;
  },
  strong({ children }) {
    return <strong className="font-semibold">{children}</strong>;
  },
  em({ children }) {
    return <em className="text-muted-foreground italic">{children}</em>;
  },
};

function CopyableTable({ children }: { children?: ReactNode }) {
  const { t: msg } = useTranslation("ui");
  const rows = tableChildrenToRows(children);
  const text = rows.map(row => row.join("\t")).join("\n");
  return (
    <CopyableSnippet kind="table" text={text} inlineCopy>
      <div>
        <div className="max-w-full min-w-0 overflow-x-auto" data-markdown-table-scroll="">
          <table className={tableClassName}>{children}</table>
        </div>
        <div className="mt-1 flex justify-end gap-1">
          <DownloadShortcut
            ariaLabel={msg("other.downloadTableAsCSV")}
            size="icon-xs"
            file={() => ({ name: "table.csv", content: toCsv(rows), type: "text/csv" })}
          />
          <CopyShortcut text={text} ariaLabel={msg("other.copySnippet")} size="icon-xs" />
        </div>
      </div>
    </CopyableSnippet>
  );
}

const copyableMarkdownComponents: Components = {
  ...baseMarkdownComponents,
  pre({ children }) {
    const { language, text } = codeFenceFromPreChildren(children);
    return <MarkdownCodeSnippet language={language} text={text} />;
  },
  table: CopyableTable,
  blockquote({ children }) {
    return (
      <CopyableSnippet kind="blockquote" text={reactNodeToText(children).trim()}>
        <blockquote className={blockquoteClassName}>{children}</blockquote>
      </CopyableSnippet>
    );
  },
  ul({ children }) {
    return (
      <CopyableSnippet kind="list" text={listChildrenToText(children, false)}>
        <ul className="mt-2 mb-3 list-disc pl-5">{children}</ul>
      </CopyableSnippet>
    );
  },
  ol({ children }) {
    return (
      <CopyableSnippet kind="list" text={listChildrenToText(children, true)}>
        <ol className="mt-2 mb-3 list-decimal pl-5">{children}</ol>
      </CopyableSnippet>
    );
  },
};

const GFM_PLUGINS: PluggableList = [remarkGfm];

const MarkdownBlock = memo(function MarkdownBlock({ text, streaming, plugins, components }: {
  text: string;
  streaming: boolean;
  plugins: PluggableList;
  components: Components;
}) {
  const math = useMathPlugin(text);
  const remarkPlugins = useMemo(() => (math ? [...plugins, math.remarkPlugin] : plugins), [math, plugins]);
  const rehypePlugins = useMemo(() => (math ? [math.rehypePlugin] : undefined), [math]);
  return (
    <MarkdownSource value={text}>
      <StreamingEnd value={streaming ? text.trimEnd().length : undefined}>
        <ReactMarkdown
          remarkPlugins={remarkPlugins}
          rehypePlugins={rehypePlugins}
          components={components}
          urlTransform={markdownUrlTransform}
        >
          {text}
        </ReactMarkdown>
      </StreamingEnd>
    </MarkdownSource>
  );
});

export const MarkdownContent = memo(function MarkdownContent({
  content,
  copyable = false,
  streaming = false,
  incremental = false,
  remarkPlugins,
  components,
}: {
  content: string;
  copyable?: boolean;
  streaming?: boolean;
  /** Render block by block, so appended text leaves finished blocks alone. */
  incremental?: boolean;
  /** Extra remark plugins, run after GFM. */
  remarkPlugins?: PluggableList;
  /** Element overrides layered on top of the default renderers. */
  components?: Components;
}) {
  const defaults = copyable ? copyableMarkdownComponents : baseMarkdownComponents;
  const plugins = useMemo(
    () => (remarkPlugins ? [...GFM_PLUGINS, ...remarkPlugins] : GFM_PLUGINS),
    [remarkPlugins],
  );
  const mergedComponents = useMemo(
    () => (components ? { ...defaults, ...components } : defaults),
    [components, defaults],
  );
  const blocks = useMemo(
    () => (incremental ? splitMarkdown(content).blocks : [content]),
    [content, incremental],
  );
  const rendered = [];
  let offset = 0;
  for (const [index, text] of blocks.entries()) {
    rendered.push(
      <MarkdownOffset key={index} value={offset}>
        {index > 0 ? "\n" : null}
        <MarkdownBlock
          text={text}
          streaming={streaming && index === blocks.length - 1}
          plugins={plugins}
          components={mergedComponents}
        />
      </MarkdownOffset>,
    );
    offset += text.length;
  }
  return rendered;
});

import {
  CheckCircle2Icon,
  FileCode2Icon,
  MinusIcon,
  PlusIcon,
} from "lucide-react";
import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  type ReactElement,
  type ReactNode,
  type RefObject,
  type UIEvent,
} from "react";
import { cn } from "@/lib/utils";
import { Badge } from "../ui/badge";
import {
  Card,
  CardAction,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "../ui/card";

type DiffLineKind = "added" | "removed" | "context" | "hunk" | "meta" | "empty";
export type GitDiffLayout = "stacked" | "split";

const FILE_ICON_CLASSES =
  "inline-flex size-8 shrink-0 items-center justify-center rounded-md bg-primary/10 text-primary *:size-4";
const TABLE_CLASSES = "border-collapse font-mono text-xs leading-normal";
const CELL_BASE_CLASSES = "border-b border-border/50 py-0.5 align-top";
const GUTTER_CLASSES = cn(
  CELL_BASE_CLASSES,
  "w-12 min-w-12 bg-muted/60 px-2 text-right text-muted-foreground select-none",
);
const MARKER_CLASSES = cn(
  CELL_BASE_CLASSES,
  "w-9 min-w-9 px-2 text-center text-muted-foreground select-none",
);
const CODE_CLASSES = cn(CELL_BASE_CLASSES, "min-w-0 px-3 whitespace-pre text-muted-foreground");
const SPANNING_CLASSES = cn(CELL_BASE_CLASSES, "px-3 whitespace-pre text-muted-foreground");
const SPANNING_MARKER_CLASSES =
  "inline-block w-12 pr-2 text-right text-muted-foreground select-none";

function lineRowClasses(kind: DiffLineKind | "collapsed", focused: boolean): string {
  if (kind === "added") return focused ? "bg-primary/15" : "bg-primary/10";
  if (kind === "removed") return focused ? "bg-destructive/15" : "bg-destructive/10";
  if (kind === "hunk" || kind === "meta") return "bg-accent text-accent-foreground";
  if (kind === "collapsed") return "bg-muted/70 text-muted-foreground";
  return "bg-transparent";
}

function toneTextClasses(kind: DiffLineKind): string | undefined {
  if (kind === "added") return "text-primary";
  if (kind === "removed") return "text-destructive";
  if (kind === "hunk" || kind === "meta") return "text-accent-foreground";
  return undefined;
}

function splitCellClasses(kind: DiffLineKind): string | undefined {
  if (kind === "added") return "bg-primary/10 text-primary in-data-[focused=true]:bg-primary/15";
  if (kind === "removed") {
    return "bg-destructive/10 text-destructive in-data-[focused=true]:bg-destructive/15";
  }
  if (kind === "empty") return "bg-muted/40 text-transparent";
  return undefined;
}

function tokenClasses(kind: DiffLineKind): string {
  return cn(
    "rounded-sm px-0.5 font-semibold box-decoration-clone ring-1 ring-inset",
    kind === "added" && "bg-primary/25 text-primary ring-primary/30",
    kind === "removed" && "bg-destructive/25 text-destructive ring-destructive/30",
  );
}

const EMPTY_DIFF_MESSAGE = "No diff content was provided for this operation.";
const CONTEXT_EDGE_LINES = 3;

type DiffLine = {
  key: string;
  kind: DiffLineKind;
  text: string;
  oldNumber: number | null;
  newNumber: number | null;
};

type ParsedDiff = {
  lines: DiffLine[];
  blocks: DiffBlock[];
  added: number;
  removed: number;
  hunks: number;
  changes: number;
};

type DiffBlock =
  | { key: string; kind: "context"; lines: DiffLine[]; collapsed?: number }
  | { key: string; kind: "change"; removed: DiffLine[]; added: DiffLine[] }
  | { key: string; kind: "meta" | "empty"; lines: DiffLine[] };

type SplitDiffRow =
  | {
      key: string;
      kind: "pair";
      oldLine: DiffLine | null;
      newLine: DiffLine | null;
      oldInlineParts?: InlinePart[];
      newInlineParts?: InlinePart[];
      focused?: boolean;
      showTopRadius?: boolean;
    }
  | {
      key: string;
      kind: "spanning";
      line: DiffLine;
      showTopRadius?: boolean;
    }
  | { key: string; kind: "collapsed"; count: number };

type InlinePart = {
  key: string;
  text: string;
  changed: boolean;
};

const OPERATION_LABELS: Record<string, string> = {
  create_file: "Created",
  update_file: "Updated",
  move_file: "Moved",
};

export function GitDiffResult({
  path,
  diff,
  operation,
  layout = "stacked",
}: {
  path: string;
  diff: string;
  operation: string;
  layout?: GitDiffLayout;
}) {
  const oldSplitScrollRef = useRef<HTMLDivElement | null>(null);
  const newSplitScrollRef = useRef<HTMLDivElement | null>(null);
  const oldSplitTableRef = useRef<HTMLTableElement | null>(null);
  const newSplitTableRef = useRef<HTMLTableElement | null>(null);
  const syncingSplitScrollRef = useRef(false);
  const handleSplitPaneScroll = useCallback((event: UIEvent<HTMLDivElement>) => {
    if (syncingSplitScrollRef.current) return;
    const source = event.currentTarget;
    const target =
      source === oldSplitScrollRef.current
        ? newSplitScrollRef.current
        : oldSplitScrollRef.current;
    if (!target) return;

    const maxSourceLeft = Math.max(0, source.scrollWidth - source.clientWidth);
    const maxTargetLeft = Math.max(0, target.scrollWidth - target.clientWidth);
    const leftRatio = maxSourceLeft > 0 ? source.scrollLeft / maxSourceLeft : null;
    const maxSourceTop = Math.max(0, source.scrollHeight - source.clientHeight);
    const maxTargetTop = Math.max(0, target.scrollHeight - target.clientHeight);
    const topRatio = maxSourceTop > 0 ? source.scrollTop / maxSourceTop : null;

    syncingSplitScrollRef.current = true;
    target.scrollLeft = leftRatio === null ? source.scrollLeft : maxTargetLeft * leftRatio;
    target.scrollTop = topRatio === null ? source.scrollTop : maxTargetTop * topRatio;
    window.requestAnimationFrame(() => {
      syncingSplitScrollRef.current = false;
    });
  }, []);

  useLayoutEffect(() => {
    if (layout !== "split") return;
    const measureSplitPaneWidth = () => {
      const tables = [oldSplitTableRef.current, newSplitTableRef.current].filter(
        (table): table is HTMLTableElement => table !== null,
      );
      for (const table of tables) {
        table.style.minWidth = "100%";
      }
      const oldWidth = oldSplitTableRef.current?.scrollWidth ?? 0;
      const newWidth = newSplitTableRef.current?.scrollWidth ?? 0;
      const nextWidth = Math.max(oldWidth, newWidth);
      for (const table of tables) {
        table.style.minWidth = nextWidth > 0 ? `${nextWidth}px` : "100%";
      }
    };

    measureSplitPaneWidth();
    window.addEventListener("resize", measureSplitPaneWidth);
    return () => {
      window.removeEventListener("resize", measureSplitPaneWidth);
    };
  }, [layout, diff, path]);

  useEffect(() => {
    if (layout !== "split") return;
    syncingSplitScrollRef.current = false;
    if (oldSplitScrollRef.current) {
      oldSplitScrollRef.current.scrollLeft = 0;
      oldSplitScrollRef.current.scrollTop = 0;
    }
    if (newSplitScrollRef.current) {
      newSplitScrollRef.current.scrollLeft = 0;
      newSplitScrollRef.current.scrollTop = 0;
    }
  }, [layout, diff, path]);

  const parsed = parseGitDiff(diff);
  const contentBlocks = stripDiffHeaderBlocks(parsed.blocks);
  const visibleBlocks =
    contentBlocks.length > 0
      ? compactContextBlocks(contentBlocks)
      : groupDiffLines(emptyStateLines());
  const footerLabel = footerSummary(parsed);
  const splitRows = layout === "split" ? buildSplitRows(visibleBlocks) : [];

  return (
    <Card
      size="sm"
      data-git-diff-result
      data-status="done"
      data-layout={layout}
    >
      <CardHeader className="items-center">
        <div className="flex min-w-0 items-center gap-3">
          <span className={FILE_ICON_CLASSES} aria-hidden="true">
            <FileCode2Icon />
          </span>
          <div className="flex min-w-0 flex-col gap-0.5">
            <div className="truncate font-mono" data-git-diff-title>
              <CardTitle>{path}</CardTitle>
            </div>
            <CardDescription>{OPERATION_LABELS[operation]}</CardDescription>
          </div>
        </div>
        <CardAction>
          <div className="flex items-center justify-end gap-2 font-mono">
            <Badge variant="secondary" size="meta">
              <CheckCircle2Icon data-icon="inline-start" />
              Done
            </Badge>
            <div className="flex items-center gap-2" aria-label="Diff summary">
              <span className="text-primary" data-diff-stat="added">
                <Badge variant="outline" size="meta">
                  <PlusIcon data-icon="inline-start" />
                  {parsed.added}
                </Badge>
              </span>
              <span className="text-destructive" data-diff-stat="removed">
                <Badge variant="outline" size="meta">
                  <MinusIcon data-icon="inline-start" />
                  {parsed.removed}
                </Badge>
              </span>
            </div>
          </div>
        </CardAction>
      </CardHeader>

      <CardContent>
        <div className="flex flex-col gap-2">
        <div
          className={cn(
            "max-h-140 rounded-md border border-border bg-background",
            layout === "split" ? "flex overflow-hidden" : "overflow-auto",
          )}
          role="region"
          aria-label={`Diff for ${path}`}
        >
          {layout === "split" ? (
            <div
              className="grid min-h-0 w-full min-w-0 flex-auto grid-cols-2"
              role="group"
              aria-label="Split diff panes"
            >
              <div
                ref={oldSplitScrollRef}
                className="min-h-0 min-w-0 overflow-auto overscroll-x-contain"
                data-split-pane="old"
                onScroll={handleSplitPaneScroll}
              >
                {renderSplitPaneTable("old", splitRows, {
                  ref: oldSplitTableRef,
                })}
              </div>
              <div
                ref={newSplitScrollRef}
                className="min-h-0 min-w-0 overflow-auto overscroll-x-contain border-l border-border"
                data-split-pane="new"
                onScroll={handleSplitPaneScroll}
              >
                {renderSplitPaneTable("new", splitRows, {
                  ref: newSplitTableRef,
                })}
              </div>
            </div>
          ) : (
            <table className={cn(TABLE_CLASSES, "w-full min-w-160")} data-diff-table="stacked">
              <tbody>{visibleBlocks.flatMap((block) => renderBlock(block))}</tbody>
            </table>
          )}
        </div>
        <div className="flex items-center justify-between gap-3 px-3 py-2 text-xs text-muted-foreground">
          <span>{footerLabel}</span>
        </div>
        </div>
      </CardContent>
    </Card>
  );
}

function parseGitDiff(diff: string): ParsedDiff {
  const lines = diff.replace(/\r\n/g, "\n").replace(/\r/g, "\n").split("\n");
  if (lines.length > 0 && lines.at(-1) === "") {
    lines.pop();
  }

  let oldNumber = 1;
  let newNumber = 1;
  let added = 0;
  let removed = 0;
  let hunks = 0;

  const parsedLines: DiffLine[] = lines.map((rawLine, index) => {
    const key = `${index}-${rawLine}`;
    if (rawLine.startsWith("@@")) {
      hunks += 1;
      const hunkMatch = rawLine.match(/^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@(.*)$/);
      if (hunkMatch) {
        oldNumber = Number(hunkMatch[1]);
        newNumber = Number(hunkMatch[2]);
      }
      const anchor = rawLine.slice(2).trim();
      return {
        key,
        kind: "hunk",
        text: anchor || "Section",
        oldNumber: null,
        newNumber: null,
      };
    }
    if (
      rawLine.startsWith("***")
      || rawLine.startsWith("diff --git ")
      || rawLine.startsWith("index ")
      || rawLine.startsWith("new file mode ")
      || rawLine.startsWith("deleted file mode ")
      || rawLine.startsWith("similarity index ")
      || rawLine.startsWith("rename from ")
      || rawLine.startsWith("rename to ")
      || rawLine.startsWith("Binary files ")
      || rawLine.startsWith("--- ")
      || rawLine.startsWith("+++ ")
    ) {
      return {
        key,
        kind: "meta",
        text: rawLine,
        oldNumber: null,
        newNumber: null,
      };
    }
    if (rawLine.startsWith("+")) {
      added += 1;
      const line: DiffLine = {
        key,
        kind: "added",
        text: rawLine.slice(1),
        oldNumber: null,
        newNumber: newNumber > 0 ? newNumber : null,
      };
      newNumber += 1;
      return line;
    }
    if (rawLine.startsWith("-")) {
      removed += 1;
      const line: DiffLine = {
        key,
        kind: "removed",
        text: rawLine.slice(1),
        oldNumber: oldNumber,
        newNumber: null,
      };
      oldNumber += 1;
      return line;
    }
    if (rawLine.startsWith(" ")) {
      const line: DiffLine = {
        key,
        kind: "context",
        text: rawLine.slice(1),
        oldNumber: oldNumber,
        newNumber: newNumber > 0 ? newNumber : null,
      };
      oldNumber += 1;
      newNumber += 1;
      return line;
    }
    return {
      key,
      kind: "empty",
      text: rawLine,
      oldNumber: null,
      newNumber: null,
    };
  });

  const blocks = groupDiffLines(parsedLines);
  const changes = blocks.filter((block) => block.kind === "change").length;

  return { lines: parsedLines, blocks, added, removed, hunks, changes };
}

function groupDiffLines(lines: DiffLine[]): DiffBlock[] {
  const blocks: DiffBlock[] = [];
  let contextLines: DiffLine[] = [];
  let metaLines: DiffLine[] = [];
  let removedLines: DiffLine[] = [];
  let addedLines: DiffLine[] = [];

  const flushContext = () => {
    if (contextLines.length === 0) return;
    blocks.push({
      key: `context-${blocks.length}-${contextLines[0]?.key ?? "line"}`,
      kind: "context",
      lines: contextLines,
    });
    contextLines = [];
  };
  const flushMeta = () => {
    if (metaLines.length === 0) return;
    blocks.push({
      key: `meta-${blocks.length}-${metaLines[0]?.key ?? "line"}`,
      kind: metaLines.some((line) => line.kind === "empty") ? "empty" : "meta",
      lines: metaLines,
    });
    metaLines = [];
  };
  const flushChange = () => {
    if (removedLines.length === 0 && addedLines.length === 0) return;
    blocks.push({
      key: `change-${blocks.length}-${removedLines[0]?.key ?? addedLines[0]?.key ?? "line"}`,
      kind: "change",
      removed: removedLines,
      added: addedLines,
    });
    removedLines = [];
    addedLines = [];
  };

  for (const line of lines) {
    if (line.kind === "removed") {
      flushContext();
      flushMeta();
      removedLines.push(line);
      continue;
    }
    if (line.kind === "added") {
      flushContext();
      flushMeta();
      addedLines.push(line);
      continue;
    }
    flushChange();
    if (line.kind === "context") {
      flushMeta();
      contextLines.push(line);
      continue;
    }
    flushContext();
    metaLines.push(line);
  }

  flushChange();
  flushContext();
  flushMeta();

  return blocks;
}

function compactContextBlocks(blocks: DiffBlock[]): DiffBlock[] {
  return blocks.map((block) => {
    if (block.kind !== "context" || block.lines.length <= CONTEXT_EDGE_LINES * 2 + 1) {
      return block;
    }
    const head = block.lines.slice(0, CONTEXT_EDGE_LINES);
    const tail = block.lines.slice(-CONTEXT_EDGE_LINES);
    return {
      ...block,
      lines: [...head, ...tail],
      collapsed: block.lines.length - head.length - tail.length,
    };
  });
}

function stripDiffHeaderBlocks(blocks: DiffBlock[]): DiffBlock[] {
  return blocks.flatMap((block): DiffBlock[] => {
    if (block.kind === "change" || block.kind === "context") {
      return [block];
    }
    const lines = block.lines.filter(
      (line) => line.kind !== "meta" && line.kind !== "hunk",
    );
    if (lines.length === 0) {
      return [];
    }
    return [
      {
        ...block,
        kind: lines.some((line) => line.kind === "empty") ? "empty" : "meta",
        lines,
      },
    ];
  });
}

function renderBlock(block: DiffBlock): ReactElement[] {
  if (block.kind === "change") {
    return renderChangeBlock(block);
  }
  const rows: ReactElement[] = block.lines.map((line, index) =>
    renderLine(line, { key: `${block.key}-${line.key}`, showTopRadius: index === 0 }),
  );
  if (block.kind === "context" && block.collapsed && block.collapsed > 0) {
    rows.splice(
      CONTEXT_EDGE_LINES,
      0,
      renderCollapsedRow(`${block.key}-collapsed`, block.collapsed),
    );
  }
  return rows;
}

function renderChangeBlock(block: Extract<DiffBlock, { kind: "change" }>): ReactElement[] {
  if (isPairableReplacementBlock(block)) {
    return block.removed.flatMap((removed, index) => {
      const added = block.added[index];
      const inline = diffInline(removed.text, added.text);
      return [
        renderLine(removed, {
          key: `${block.key}-removed-${removed.key}`,
          inlineParts: inline.oldParts,
        }),
        renderLine(added, {
          key: `${block.key}-added-${added.key}`,
          inlineParts: inline.newParts,
        }),
      ];
    });
  }

  const rows: ReactElement[] = [];
  for (const removed of block.removed) {
    rows.push(renderLine(removed, { key: `${block.key}-removed-${removed.key}` }));
  }
  for (const added of block.added) {
    rows.push(renderLine(added, { key: `${block.key}-added-${added.key}` }));
  }

  return rows;
}

function buildSplitRows(blocks: DiffBlock[]): SplitDiffRow[] {
  return blocks.flatMap((block) => splitRowsForBlock(block));
}

function splitRowsForBlock(block: DiffBlock): SplitDiffRow[] {
  if (block.kind === "change") {
    return splitRowsForChangeBlock(block);
  }
  const rows: SplitDiffRow[] = block.lines.map((line, index) => {
    if (line.kind === "context") {
      return {
        key: `${block.key}-split-${line.key}`,
        kind: "pair",
        oldLine: line,
        newLine: line,
        showTopRadius: index === 0,
      };
    }
    return {
      key: `${block.key}-split-${line.key}`,
      kind: "spanning",
      line,
      showTopRadius: index === 0,
    };
  });
  if (block.kind === "context" && block.collapsed && block.collapsed > 0) {
    rows.splice(CONTEXT_EDGE_LINES, 0, {
      key: `${block.key}-split-collapsed`,
      kind: "collapsed",
      count: block.collapsed,
    });
  }
  return rows;
}

function splitRowsForChangeBlock(
  block: Extract<DiffBlock, { kind: "change" }>,
): SplitDiffRow[] {
  const rowCount = Math.max(block.removed.length, block.added.length);
  const pairable = isPairableReplacementBlock(block);
  const rows: SplitDiffRow[] = [];
  for (let index = 0; index < rowCount; index += 1) {
    const removed = block.removed[index] ?? null;
    const added = block.added[index] ?? null;
    let oldInlineParts: InlinePart[] | undefined;
    let newInlineParts: InlinePart[] | undefined;
    if (pairable && removed && added) {
      const inline = diffInline(removed.text, added.text);
      oldInlineParts = inline.oldParts;
      newInlineParts = inline.newParts;
    }
    rows.push({
      key: `${block.key}-split-${index}-${removed?.key ?? "empty"}-${added?.key ?? "empty"}`,
      kind: "pair",
      oldLine: removed,
      newLine: added,
      oldInlineParts,
      newInlineParts,
      focused:
        oldInlineParts?.some((part) => part.changed)
        || newInlineParts?.some((part) => part.changed)
        || false,
    });
  }
  return rows;
}

function isPairableReplacementBlock(block: Extract<DiffBlock, { kind: "change" }>): boolean {
  return block.removed.length > 0 && block.removed.length === block.added.length;
}

function renderLine(
  line: DiffLine,
  options: { key: string; inlineParts?: InlinePart[]; showTopRadius?: boolean },
): ReactElement {
  return (
    <tr
      key={options.key}
      className={lineRowClasses(line.kind, Boolean(options.inlineParts?.some((part) => part.changed)))}
      data-diff-line={line.kind}
      data-focused={options.inlineParts?.some((part) => part.changed) ? "true" : undefined}
      data-group-start={options.showTopRadius ? "true" : undefined}
    >
      <td className={GUTTER_CLASSES}>
        {line.oldNumber ?? ""}
      </td>
      <td className={GUTTER_CLASSES}>
        {line.newNumber ?? ""}
      </td>
      <td className={cn(MARKER_CLASSES, toneTextClasses(line.kind))}>{markerForLine(line.kind)}</td>
      <td className={cn(CODE_CLASSES, toneTextClasses(line.kind))} data-diff-code>
        <code>{renderCode(line, options.inlineParts)}</code>
      </td>
    </tr>
  );
}

function renderCode(line: DiffLine, inlineParts: InlinePart[] | undefined): ReactNode {
  if (!inlineParts || inlineParts.length === 0) {
    return line.text || " ";
  }
  return inlineParts.map((part) => (
    <span
      key={part.key}
      className={part.changed ? tokenClasses(line.kind) : undefined}
      data-diff-token={part.changed ? line.kind : undefined}
    >
      {part.text || " "}
    </span>
  ));
}

function renderSplitPaneTable(
  side: "old" | "new",
  rows: SplitDiffRow[],
  options: {
    ref: RefObject<HTMLTableElement | null>;
  },
): ReactElement {
  return (
    <table
      ref={options.ref}
      className={cn(TABLE_CLASSES, "w-max min-w-full")}
      data-diff-table={side}
    >
      <colgroup>
        <col className="w-12" />
        <col className="w-8" />
        <col className="w-auto" />
      </colgroup>
      <tbody>{rows.map((row) => renderSplitPaneRow(side, row))}</tbody>
    </table>
  );
}

function renderSplitPaneRow(
  side: "old" | "new",
  row: SplitDiffRow,
): ReactElement {
  if (row.kind === "pair") {
    const line = side === "old" ? row.oldLine : row.newLine;
    const inlineParts =
      side === "old" ? row.oldInlineParts : row.newInlineParts;
    return (
      <tr
        key={`${side}-${row.key}`}
        data-diff-line="split"
        data-focused={row.focused ? "true" : undefined}
        data-group-start={row.showTopRadius ? "true" : undefined}
      >
        {renderSplitSideCells(side, line, inlineParts)}
      </tr>
    );
  }

  if (row.kind === "collapsed") {
    const renderCollapsedContent = side === "old";
    return (
      <tr
        key={`${side}-${row.key}`}
        className={lineRowClasses("collapsed", false)}
        data-diff-line="collapsed"
        aria-hidden={renderCollapsedContent ? undefined : "true"}
      >
        <td className={SPANNING_CLASSES} colSpan={3}>
          {renderCollapsedContent ? (
            <>
              <span className={SPANNING_MARKER_CLASSES}>⋯</span>
              <code>{row.count} unchanged lines</code>
            </>
          ) : (
            <span>
              &nbsp;
            </span>
          )}
        </td>
      </tr>
    );
  }

  const renderSpanningContent = side === "old";
  return (
    <tr
      key={`${side}-${row.key}`}
      className={lineRowClasses(row.line.kind, false)}
      data-diff-line={row.line.kind}
      data-group-start={row.showTopRadius ? "true" : undefined}
      aria-hidden={renderSpanningContent ? undefined : "true"}
    >
      <td className={cn(SPANNING_CLASSES, toneTextClasses(row.line.kind))} colSpan={3}>
        {renderSpanningContent ? (
          <>
            <span className={SPANNING_MARKER_CLASSES}>
              {markerForLine(row.line.kind)}
            </span>
            <code>{row.line.text || " "}</code>
          </>
        ) : (
          <span>
            &nbsp;
          </span>
        )}
      </td>
    </tr>
  );
}

function renderSplitSideCells(
  side: "old" | "new",
  line: DiffLine | null,
  inlineParts: InlinePart[] | undefined,
): ReactElement[] {
  const kind = line?.kind ?? "empty";
  const number = line ? (side === "old" ? line.oldNumber : line.newNumber) : null;
  const cellClass = splitCellClasses(kind);
  return [
    <td
      key={`${side}-gutter`}
      className={cn(GUTTER_CLASSES, cellClass)}
      data-split-cell={kind}
    >
      {number ?? ""}
    </td>,
    <td key={`${side}-marker`} className={cn(MARKER_CLASSES, cellClass)}>
      {line ? markerForLine(line.kind) : ""}
    </td>,
    <td key={`${side}-code`} className={cn(CODE_CLASSES, cellClass)} data-diff-code>
      <code>{line ? renderCode(line, inlineParts) : " "}</code>
    </td>,
  ];
}

function renderCollapsedRow(key: string, count: number): ReactElement {
  return (
    <tr key={key} className={lineRowClasses("collapsed", false)} data-diff-line="collapsed">
      <td className={GUTTER_CLASSES} />
      <td className={GUTTER_CLASSES} />
      <td className={MARKER_CLASSES}>⋯</td>
      <td className={CODE_CLASSES} data-diff-code>
        <code>{count} unchanged lines</code>
      </td>
    </tr>
  );
}

function diffInline(oldText: string, newText: string): { oldParts: InlinePart[]; newParts: InlinePart[] } {
  if (oldText === newText) {
    return {
      oldParts: [{ key: "old-same", text: oldText, changed: false }],
      newParts: [{ key: "new-same", text: newText, changed: false }],
    };
  }

  let prefixLength = 0;
  const shortestLength = Math.min(oldText.length, newText.length);
  while (prefixLength < shortestLength && oldText[prefixLength] === newText[prefixLength]) {
    prefixLength += 1;
  }

  let suffixLength = 0;
  while (
    suffixLength < shortestLength - prefixLength &&
    oldText[oldText.length - 1 - suffixLength] === newText[newText.length - 1 - suffixLength]
  ) {
    suffixLength += 1;
  }

  const oldMiddleEnd = oldText.length - suffixLength;
  const newMiddleEnd = newText.length - suffixLength;

  return {
    oldParts: buildInlineParts("old", oldText, prefixLength, oldMiddleEnd),
    newParts: buildInlineParts("new", newText, prefixLength, newMiddleEnd),
  };
}

function buildInlineParts(
  prefix: string,
  text: string,
  changeStart: number,
  changeEnd: number,
): InlinePart[] {
  const parts: InlinePart[] = [];
  const leading = text.slice(0, changeStart);
  const changed = text.slice(changeStart, changeEnd);
  const trailing = text.slice(changeEnd);
  if (leading) parts.push({ key: `${prefix}-before`, text: leading, changed: false });
  if (changed) parts.push({ key: `${prefix}-changed`, text: changed, changed: true });
  if (trailing) parts.push({ key: `${prefix}-after`, text: trailing, changed: false });
  if (parts.length === 0) parts.push({ key: `${prefix}-empty`, text: " ", changed: true });
  return parts;
}

function footerSummary(parsed: ParsedDiff): string {
  if (parsed.changes > 0) {
    return `${parsed.changes} focused change${parsed.changes === 1 ? "" : "s"}`;
  }
  if (parsed.hunks > 0) {
    return `${parsed.hunks} hunk${parsed.hunks === 1 ? "" : "s"}`;
  }
  if (parsed.lines.length > 0) {
    return "Diff parsed";
  }
  return "No diff content";
}

function emptyStateLines(): DiffLine[] {
  return [
    {
      key: "empty",
      kind: "empty",
      text: EMPTY_DIFF_MESSAGE,
      oldNumber: null,
      newNumber: null,
    },
  ];
}

function markerForLine(kind: DiffLineKind): string {
  if (kind === "added") return "+";
  if (kind === "removed") return "-";
  if (kind === "hunk") return "@@";
  return "";
}

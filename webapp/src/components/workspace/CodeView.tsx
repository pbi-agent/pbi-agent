import { useTranslation } from "react-i18next";
import { countLabel } from "@/i18n/format";
import { msg } from "@/i18n";
import { UnfoldVerticalIcon } from "lucide-react";
import { memo, useCallback, useMemo, useRef, useState, type CSSProperties, type RefCallback } from "react";
import { isOnScreen } from "@/lib/nearViewport";
import { Reveal } from "../ui/reveal";
import { CodeColumns, CodeLines, CodeSides, type LineRange, type LinesProps } from "./CodeLines";
import {
  changeTone, enclosingLine, foldSame, sideRows, type ChangeBlock, type CodeLine, type FileDiff, type SameBlock,
} from "./diffModel";
import { growsUpwards } from "./holdInPlace";
import { QUOTE_ATTRIBUTE } from "./quoteLines";
import { useCodeTokens, type CodeTokens } from "./useCodeTokens";
import { useElementWidth } from "./useElementWidth";

/** `diff` keeps the lines around each change in view, `full` the whole file. */
export type CodeLens = "diff" | "full";

const CHARACTER_WIDTH = 7.3;
/** A new or deleted file is one long change; more than this folds away. */
const LONG_CHANGE = 60;
const LONG_CHANGE_HEAD = 40;

type BlockProps = {
  tokens: CodeTokens;
  lens: CodeLens;
  split: boolean;
  target: LineRange | null;
  open: boolean;
  onToggle: (key: string) => void;
};

/** Unchanged lines, in one column or on both sides. */
function PlainLines({ lines, split, ...rest }: LinesProps & { lines: CodeLine[]; split: boolean }) {
  const rows = useMemo(() => (split ? lines.map((line) => ({ left: line, right: line })) : []), [lines, split]);
  if (!lines.length) return null;
  return split ? <CodeSides rows={rows} {...rest} /> : <CodeLines lines={lines} {...rest} />;
}

type Growth = { from: "start" | "end"; edge: "start" | "end" | null };

/** How a fold opens and closes: away from what is being read. Measured before the first frame moves. */
function useGrowth(shown: boolean): [ref: RefCallback<HTMLElement>, growth: Growth] {
  const [growth, setGrowth] = useState<Growth>({ from: "start", edge: null });
  const added = useRef(false);
  const ref = useCallback((element: HTMLElement | null) => {
    if (!element) return;
    // Nothing moves when the page appears, only when a fold changes.
    if (added.current) {
      const from = growsUpwards(element) ? "end" : "start";
      setGrowth({ from, edge: shown && isOnScreen(element) ? from : null });
    }
    added.current = true;
  }, [shown]);
  return [ref, growth];
}

/** A strip in place of hidden lines. The code around the next line tells where the file continues. */
function Fold({ label, context, onOpen }: { label: string; context?: string | null; onOpen: () => void }) {
  const { t: msg } = useTranslation("ui");
  return (
    <button type="button" data-slot="code-fold" aria-label={msg("workspace.showNamed", { value0: label })} onClick={onOpen}>
      <UnfoldVerticalIcon aria-hidden="true" />
      <span>{label}</span>
      {context ? <code>{context}</code> : null}
    </button>
  );
}

const SameLines = memo(function SameLines({ block, first, last, newLines, markdown, open, onToggle, lens, ...lines }: BlockProps & {
  block: SameBlock;
  first: boolean;
  last: boolean;
  newLines: string[];
  markdown: boolean;
}) {
  useTranslation("ui");
  const { head, hidden, tail } = useMemo(() => foldSame(block.lines, { first, last }), [block, first, last]);
  const next = tail[0]?.index;
  const context = useMemo(
    () => (next === undefined ? null : enclosingLine(newLines, next, markdown)),
    [markdown, newLines, next],
  );
  const shown = lens === "full" || open;
  const [foldRef, { from, edge }] = useGrowth(shown);
  return (
    <>
      <PlainLines lines={head} {...lines} />
      {hidden.length ? (
        <div ref={foldRef}>
          <Reveal open={!shown}>
            <Fold label={countLabel(hidden.length, "unchangedLine")} context={context} onOpen={() => onToggle(block.key)} />
          </Reveal>
          <Reveal open={shown} from={from}>
            <PlainLines lines={hidden} edge={edge} {...lines} />
          </Reveal>
        </div>
      ) : null}
      <PlainLines lines={tail} {...lines} />
    </>
  );
});

function changeLabel({ removed, added }: ChangeBlock): string {
  const line = added[0]?.now ?? removed[0]?.old ?? 1;
  const counts = [added.length ? msg("workspace.added", { value0: added.length }) : null, removed.length ? msg("workspace.removed", { value0: removed.length }) : null];
  return msg("workspace.changeAtLine", { value0: line, value1: counts.filter(Boolean).join(", ") });
}

/** A new or deleted file: every line changed, so only its length matters. */
function WholeChange({ block, lens, open, onToggle, tokens, target }: BlockProps & { block: ChangeBlock }) {
  const lines = block.added.length ? block.added : block.removed;
  const { head, rest } = useMemo(() => {
    const cut = lines.length > LONG_CHANGE ? LONG_CHANGE_HEAD : lines.length;
    return { head: lines.slice(0, cut), rest: lines.slice(cut) };
  }, [lines]);
  const shown = lens === "full" || open;
  return (
    <div role="group" data-change={changeTone(block)} data-whole="" data-stop="" aria-label={changeLabel(block)}>
      <CodeLines lines={head} tokens={tokens} target={target} />
      {rest.length ? (
        <>
          <Reveal open={!shown}>
            <Fold label={countLabel(rest.length, "moreLine")} onOpen={() => onToggle(block.key)} />
          </Reveal>
          <Reveal open={shown}><CodeLines lines={rest} tokens={tokens} target={target} /></Reveal>
        </>
      ) : null}
    </div>
  );
}

const ChangedLines = memo(function ChangedLines({ block, lens, split, open, onToggle, tokens, target }: BlockProps & { block: ChangeBlock }) {
  const { t: msg } = useTranslation("ui");
  const rows = useMemo(() => (split ? sideRows(block) : []), [block, split]);
  // The whole file reads as it is now. What was removed waits behind the mark next to the change.
  const removedShown = lens === "diff" || open;
  return (
    <div role="group" data-change={changeTone(block)} data-stop="" aria-label={changeLabel(block)}>
      {split ? <CodeSides rows={rows} tokens={tokens} target={target} /> : (
        <>
          {block.removed.length ? (
            <>
              {lens === "full" ? (
                <button
                  type="button"
                  data-slot="change-mark"
                  aria-expanded={open}
                  aria-label={`${open ? msg("workspace.hide") : msg("workspace.show")} ${countLabel(block.removed.length, "removedLine")}`}
                  onClick={() => onToggle(block.key)}
                />
              ) : null}
              <Reveal open={removedShown}><CodeLines lines={block.removed} tokens={tokens} target={null} /></Reveal>
            </>
          ) : null}
          <CodeLines lines={block.added} tokens={tokens} target={target} />
        </>
      )}
    </div>
  );
});

function useOpenBlocks(lens: CodeLens) {
  const [state, setState] = useState<{ lens: CodeLens; open: ReadonlySet<string> }>({ lens, open: new Set() });
  // Switching between the changes and the whole file starts over.
  if (state.lens !== lens) setState({ lens, open: new Set() });
  const toggle = useCallback((key: string) => {
    setState((current) => {
      const open = new Set(current.open);
      if (!open.delete(key)) open.add(key);
      return { ...current, open };
    });
  }, []);
  return [state.open, toggle] as const;
}

/**
 * One file as a single document. Its unchanged lines fold away and come back in
 * place, so the changes and the whole file are two zoom levels of the same page.
 */
export function CodeView({ path, diff, lens, split = false, language, target = null }: {
  path: string;
  diff: FileDiff;
  lens: CodeLens;
  split?: boolean;
  language?: string;
  /** Lines of the current file to point at. */
  target?: LineRange | null;
}) {
  const { t: msg } = useTranslation("ui");
  const ref = useRef<HTMLDivElement>(null);
  const width = useElementWidth(ref);
  const tokens = useCodeTokens(diff, language);
  const [open, toggle] = useOpenBlocks(lens);
  const digits = String(highestNumber(diff)).length;
  const whole = diff.blocks.length === 1 && diff.blocks[0].kind === "change"
    && changeTone(diff.blocks[0]) !== "edited" ? diff.blocks[0] : null;
  return (
    <CodeColumns value={Math.floor((width - (digits + 5) * CHARACTER_WIDTH) / CHARACTER_WIDTH)}>
      <div
        ref={ref}
        data-slot="code-view"
        {...{ [QUOTE_ATTRIBUTE]: path }}
        data-lens={lens}
        data-layout={split && !whole ? "split" : "unified"}
        style={{ "--digits": Math.max(3, digits) } as CSSProperties}
      >
        {whole ? (
          <WholeChange block={whole} lens={lens} split={false} open={open.has(whole.key)} onToggle={toggle} tokens={tokens} target={target} />
        ) : diff.blocks.map((block, index) => {
          if (block.kind === "gap") {
            return <div key={block.key} data-slot="code-gap">{countLabel(block.count, "unchangedLine")} {msg("workspace.notShown")}</div>;
          }
          const shared = { lens, split, tokens, target, open: open.has(block.key), onToggle: toggle };
          return block.kind === "change" ? <ChangedLines key={block.key} block={block} {...shared} /> : (
            <SameLines
              key={block.key}
              block={block}
              first={index === 0}
              last={index === diff.blocks.length - 1}
              newLines={diff.newLines}
              markdown={language === "markdown"}
              {...shared}
            />
          );
        })}
      </div>
    </CodeColumns>
  );
}

/** The largest line number, which decides how wide the numbers are. */
function highestNumber({ blocks }: FileDiff): number {
  const last = blocks.at(-1);
  if (!last || last.kind === "gap") return 0;
  const lines = last.kind === "same" ? last.lines : [...last.removed.slice(-1), ...last.added.slice(-1)];
  return Math.max(...lines.slice(-2).map((line) => Math.max(line.old ?? 0, line.now ?? 0)));
}

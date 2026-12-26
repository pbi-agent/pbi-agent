import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "@/lib/utils";
import { Button } from "../ui/button";
import { Tooltip, TooltipContent, TooltipTrigger } from "../ui/tooltip";

/** Title of one visual, with its controls at the end of the line. */
export function VisualHeader({ as: Tag = "div", label, note, children }: {
  as?: "div" | "figcaption";
  label: ReactNode;
  note?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <Tag className="flex min-h-7 min-w-0 items-center gap-3 text-sm">
      <span className="min-w-0 font-medium">{label}</span>
      {note ? <span className="shrink-0 text-xs text-muted-foreground tabular-nums">{note}</span> : null}
      {children ? <span className="ml-auto flex shrink-0 items-center gap-1">{children}</span> : null}
    </Tag>
  );
}

export function VisualAction({ icon: Icon, label, disabled, onClick }: {
  icon: LucideIcon;
  label: string;
  disabled?: boolean;
  onClick: () => void;
}) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Button type="button" variant="ghost" size="icon-sm" aria-label={label} disabled={disabled} onClick={onClick}>
          <span className="text-muted-foreground"><Icon aria-hidden="true" /></span>
        </Button>
      </TooltipTrigger>
      <TooltipContent side="top">{label}</TooltipContent>
    </Tooltip>
  );
}

/** Colored key next to a name. Text itself never takes the color of its series. */
export function SeriesKey({ color, shape = "dot" }: { color: string; shape?: "dot" | "line" | "square" }) {
  return (
    <span
      aria-hidden="true"
      className={cn(
        "inline-block shrink-0 bg-(--key)",
        shape === "line" ? "h-0.5 w-3 rounded-full" : shape === "square" ? "size-2 rounded-xs" : "size-2 rounded-full",
      )}
      style={{ "--key": color } as React.CSSProperties}
    />
  );
}

const NUMBER = /^[+\-−]?\p{Sc}?\s?\d[\d\s.,]*\p{Sc}?\s?(?:%|[KMB]|ms|s|x|px|MB|GB|KB|fps)?$/u;

/** Columns that hold only numbers read best when their digits line up on the right. */
export function numericColumns(rows: readonly (readonly string[])[], columns: number): boolean[] {
  return Array.from({ length: columns }, (_, column) => {
    const cells = rows.map((row) => row[column]?.trim()).filter((cell) => cell && !/^[-–—]$/.test(cell));
    return cells.length > 0 && cells.every((cell) => NUMBER.test(cell));
  });
}

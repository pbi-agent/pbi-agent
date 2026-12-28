import type * as React from "react";
import { ChevronRightIcon, PlusIcon } from "lucide-react";
import { Alert, AlertDescription } from "../ui/alert";
import { Button } from "../ui/button";

/** Vertical stack wrapping one settings tab. */
export function SettingsSection({ title, children }: { title?: string; children: React.ReactNode }) {
  return (
    <section className="flex min-w-0 flex-col gap-6">
      {title && <h2 className="text-lg font-semibold">{title}</h2>}
      {children}
    </section>
  );
}

/** Flat sections share the settings frame rather than nesting cards. */
export function SettingsPanel({
  title,
  path,
  description,
  actions,
  children,
  ...props
}: {
  title: React.ReactNode;
  path?: string;
  description?: React.ReactNode;
  actions?: React.ReactNode;
  children?: React.ReactNode;
} & Omit<React.ComponentProps<"div">, "title" | "children">) {
  return (
    <div {...props} data-panel className="flex min-w-0 flex-col gap-4 [&+[data-panel]]:border-t [&+[data-panel]]:pt-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex min-w-0 flex-wrap items-baseline gap-x-3 gap-y-1">
          <h2 className="text-base font-semibold">{title}</h2>
          {path && <span className="text-sm text-muted-foreground">{path}</span>}
        </div>
        {actions && <div className="flex min-w-0 flex-wrap items-center gap-2 max-sm:has-[[role=combobox]]:w-full">{actions}</div>}
        {description && <div className="w-full text-sm text-muted-foreground">{description}</div>}
      </div>
      {children && <div className="flex min-w-0 flex-col gap-3 empty:hidden">{children}</div>}
    </div>
  );
}

/** Informational callout used at the top of settings tabs. */
export function SettingsNote({ children }: { children: React.ReactNode }) {
  return (
    <Alert>
      <AlertDescription>{children}</AlertDescription>
    </Alert>
  );
}

/** Add action for a list panel: in the header, or as the main button of its empty state. */
export function SettingsAddButton({ empty, onClick, children }: {
  empty: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <Button type="button" variant={empty ? "default" : "ghost"} size={empty ? "default" : "sm"} onClick={onClick}>
      <PlusIcon data-icon="inline-start" />
      {children}
    </Button>
  );
}

/** List row that opens from anywhere on it. Actions stay clickable on top. */
export function SettingsRow({ title, openLabel, onOpen, disabled, actions, children, ...props }: {
  title: string;
  openLabel: string;
  onOpen: () => void;
  disabled?: boolean;
  actions?: React.ReactNode;
  children?: React.ReactNode;
} & Omit<React.ComponentProps<"div">, "title" | "children" | "className">) {
  return (
    <div
      {...props}
      className="relative flex min-w-0 items-center justify-between gap-2 border-b px-1 py-2.5 transition-colors hover:bg-hover/60"
    >
      <div className="flex min-w-0 flex-1 flex-col gap-0.5">
        <button
          type="button"
          onClick={onOpen}
          disabled={disabled}
          aria-label={openLabel}
          className="text-left text-sm font-medium wrap-anywhere outline-none after:absolute after:inset-0 after:cursor-pointer after:rounded-sm focus-visible:after:ring-2 focus-visible:after:ring-ring focus-visible:after:ring-inset"
        >
          {title}
        </button>
        {children}
      </div>
      {actions ? <div className="relative flex shrink-0 items-center gap-2">{actions}</div> : null}
      <ChevronRightIcon aria-hidden="true" className="size-4 shrink-0 text-muted-foreground" />
    </div>
  );
}

/** Secondary facts under a row title, spaced instead of separated by characters. */
export function SettingsRowDetails({ items }: { items: string[] }) {
  return (
    <div className="flex flex-wrap gap-x-4 gap-y-0.5 text-xs wrap-anywhere text-muted-foreground">
      {items.map((item, index) => <span key={index}>{item}</span>)}
    </div>
  );
}

/** Row container for item lists inside a panel. */
export function SettingsList({ children }: { children: React.ReactNode }) {
  return <div className="flex min-w-0 flex-col border-t">{children}</div>;
}

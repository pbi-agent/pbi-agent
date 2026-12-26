import type { ReactNode } from "react";

/** Page title bar, level with the sidebar header and its bottom line. */
export function PageHeader({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <header className="flex h-12 shrink-0 items-center justify-between gap-4 border-b px-4 sm:px-6">
      {/* Collapsed, the title starts after the floating sidebar button, and moves in step with it. */}
      <h2 className="min-w-0 truncate font-heading text-lg font-medium transition-all duration-300 ease-out motion-reduce:transition-none in-data-[sidebar-state=collapsed]:pl-8">
        {title}
      </h2>
      {children ? <div className="flex shrink-0 items-center gap-2">{children}</div> : null}
    </header>
  );
}

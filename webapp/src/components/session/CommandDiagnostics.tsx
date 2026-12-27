import { useTranslation } from "react-i18next";
import { useContext, useMemo } from "react";
import { ChevronRightIcon, FlaskConicalIcon, ListTreeIcon } from "lucide-react";
import { commandDiagnostics } from "./parseCommandDiagnostics";
import { OpenWorkspaceFileLinkContext, WorkspaceRootContext } from "./workspaceFileLinks";
import { cn } from "@/lib/utils";

export function CommandDiagnostics({ output, cwd = ".", failed }: { output: string; cwd?: string; failed: boolean }) {
  const { t: msg } = useTranslation("ui");
  const open = useContext(OpenWorkspaceFileLinkContext);
  const root = useContext(WorkspaceRootContext);
  const { tests, frames } = useMemo(() => commandDiagnostics(output, cwd, failed, root), [output, cwd, failed, root]);
  if (!tests && !frames.length) return null;
  return (
    <div className="flex min-w-0 flex-col gap-2 text-xs">
      {tests && (
        <section aria-label={msg("session.testResults")} className="flex flex-col gap-1">
          <div className="flex flex-wrap items-center gap-2 tabular-nums">
            <FlaskConicalIcon aria-hidden="true" className="size-4" />
            <span className="font-medium">{tests.runner}</span>
            {[...tests.counts].map(([key, count]) => (
              <span key={key} className={cn("text-muted-foreground", key === "passed" && "text-usage-emerald",
                count > 0 && /^(failed|errors?)$/.test(key) && "text-destructive")}>{count} {key}</span>
            ))}
          </div>
          {tests.suites.length > 0 && (
            <details className="text-muted-foreground">
              <summary className="cursor-pointer py-1">{msg("session.testFiles")}{tests.suites.length})</summary>
              <ul className="max-h-48 overflow-auto font-mono wrap-anywhere">
                {tests.suites.map(row => <li key={row}>{row}</li>)}
              </ul>
            </details>
          )}
          {tests.failures.length > 0 && (
            <ul className="max-h-32 overflow-auto font-mono wrap-anywhere text-destructive">
              {tests.failures.map(label => <li key={label}>{label}</li>)}
            </ul>
          )}
        </section>
      )}
      {frames.length > 0 && (
        <details className="group/frames">
          <summary className="flex cursor-pointer list-none items-center gap-2">
            <ListTreeIcon aria-hidden="true" className="size-4" />{msg("session.stackTrace")}{frames.length})
            <ChevronRightIcon className="size-3 transition-transform group-open/frames:rotate-90" />
          </summary>
          <ol className="mt-1 max-h-48 overflow-auto font-mono wrap-anywhere">
            {frames.map(({ label, path, line }) => (
              <li key={label}>{open ? (
                <button type="button" className="cursor-pointer py-1 text-left text-usage-blue hover:underline"
                  onClick={() => open(`${path.split("/").map(encodeURIComponent).join("/")}:${line}`)}>{label}</button>
              ) : label}</li>
            ))}
          </ol>
        </details>
      )}
    </div>
  );
}

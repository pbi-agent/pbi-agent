import { useTranslation } from "react-i18next";
import { countLabel } from "@/i18n/format";
import { Kbd } from "../ui/kbd";
import { Separator } from "../ui/separator";
import { StatusLine, StatusLineGroup, StatusLineItem } from "../ui/status-line";
import { Tooltip, TooltipContent, TooltipTrigger } from "../ui/tooltip";
import { BasePicker } from "./BasePicker";
import { PlacePicker, WorktreeMark } from "./PlacePicker";
import { fitRow } from "./fitRow";
import { ProfileSelector } from "./ProfileSelector";
import { RunHistory } from "./RunHistory";
import { BranchSwitcher } from "../workspace/BranchSwitcher";
import { panelShortcut } from "../workspace/panelViews";
import { WorkspacePicker } from "./WorkspacePicker";
import type { NewSessionPlace } from "./useNewSessionPlace";
import type { useSessionDisplay } from "./useSessionDisplay";
import type { useSessionPanels } from "./useSessionPanels";
import type { useSessionPreferences } from "./useSessionPreferences";
import type { useSessionProfile } from "./useSessionProfile";
import type { SessionRoute } from "./useSessionRoute";
import type { useSessionWorkspace } from "./useSessionWorkspace";

type SessionStatusLineProps = {
  route: SessionRoute;
  panels: ReturnType<typeof useSessionPanels>;
  /** Where the next session works. */
  place: NewSessionPlace;
  preferences: ReturnType<typeof useSessionPreferences>;
  profile: ReturnType<typeof useSessionProfile>;
  workspace: ReturnType<typeof useSessionWorkspace>;
  display: ReturnType<typeof useSessionDisplay>;
  focusComposer: () => void;
};

/** Number of changed files. Opens them all in one scroll. */
function ChangesToggle({ count, panels }: { count: number; panels: SessionStatusLineProps["panels"] }) {
  if (!count) return null;
  const open = panels.view === "changes";
  const shortcut = panelShortcut("changes");
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <StatusLineItem
          data-status-control="changes"
          aria-label={countLabel(count, "changedFile")}
          aria-controls="workspace-panel"
          aria-pressed={open}
          aria-keyshortcuts={shortcut.keys}
          onClick={() => panels.toggle("changes")}
        >
          <span className="text-usage-amber tabular-nums">±{count}</span>
        </StatusLineItem>
      </TooltipTrigger>
      <TooltipContent side="top">
        <span>{countLabel(count, "review")}</span>
        <Kbd>{shortcut.hint}</Kbd>
      </TooltipContent>
    </Tooltip>
  );
}

/** Which folder and branch the agent works on, and what is changed there. */
function WorkPlace({ place: work, workspace, panels, focusComposer }: Pick<SessionStatusLineProps, "place" | "workspace" | "panels" | "focusComposer">) {
  const { available, place } = work;
  const picker = available ? <PlacePicker place={work} projectKey={workspace.projectKey} onDone={focusComposer} /> : null;
  // The branch and the changes of the project folder stay out of a new worktree.
  if (place.kind === "new") {
    return <>{picker}<div data-crop="branch" className="flex min-w-0"><BasePicker place={work} base={place.base} workspace={workspace} onDone={focusComposer} /></div></>;
  }
  return (
    <>
      {picker ?? (workspace.worktree ? <WorktreeMark path={workspace.worktree} /> : null)}
      <div data-crop="branch" className="flex min-w-0 empty:hidden"><BranchSwitcher workspace={workspace} place="chat" /></div>
      <ChangesToggle count={workspace.changedFiles.length} panels={panels} />
    </>
  );
}

/**
 * The line under the prompt: where the agent works, the panels of that
 * workspace, and how the next turn runs.
 */
export function SessionStatusLine({
  route, panels, place, preferences, profile, workspace, display, focusComposer,
}: SessionStatusLineProps) {
  const { t: msg } = useTranslation("ui");
  const { routeSessionId, isSubAgentRoute, sessionState } = route;
  return (
    <StatusLine ref={fitRow} data-session-status-line="" data-fit-row="" density="compact" className="mt-1.5">
      <StatusLineGroup aria-label={msg("common.workspace")}>
        <WorkspacePicker onDone={focusComposer} />
        <WorkPlace place={place} workspace={workspace} panels={panels} focusComposer={focusComposer} />
      </StatusLineGroup>
      <StatusLineGroup aria-label={msg("session.runSettings")} className="ml-auto">
        <Separator orientation="vertical" className="mx-1 h-3.5 data-vertical:self-center" />
        <RunHistory
          key={isSubAgentRoute ? "sub-agent" : routeSessionId}
          sessionId={isSubAgentRoute ? null : routeSessionId ?? null}
          compactThreshold={sessionState?.runtime?.compact_threshold ?? null}
          usage={display.displayedUsage}
        />
        <ProfileSelector
          selectedProfileId={profile.selectedProfileId}
          modelProfiles={profile.modelProfiles}
          isLoading={profile.isLoading}
          disabled={profile.profileSelectorDisabled}
          onChange={(id) => {
            void profile.handleProfileChange(id);
          }}
          behavior={isSubAgentRoute ? undefined : preferences}
        />
      </StatusLineGroup>
    </StatusLine>
  );
}

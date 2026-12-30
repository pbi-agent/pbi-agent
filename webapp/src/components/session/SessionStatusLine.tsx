import { useTranslation } from "react-i18next";
import { countLabel } from "@/i18n/format";
import { Kbd } from "../ui/kbd";
import { StatusLine, StatusLineGroup, StatusLineItem } from "../ui/status-line";
import { Tooltip, TooltipContent, TooltipTrigger } from "../ui/tooltip";
import { CreatingWorktree, PlacePicker, WorktreeMark } from "./PlacePicker";
import { fitRow } from "./fitRow";
import { ProfileSelector } from "./ProfileSelector";
import { RunHistory } from "./RunHistory";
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
  if (work.creating) return <CreatingWorktree />;
  return (
    <>
      {!work.available && workspace.worktree ? <WorktreeMark path={workspace.worktree} /> : null}
      <div data-crop="branch" className="flex min-w-0 empty:hidden">
        <PlacePicker place={work} workspace={workspace} onDone={focusComposer} />
      </div>
      {work.place.kind === "new" ? null : <ChangesToggle count={workspace.changedFiles.length} panels={panels} />}
    </>
  );
}

export function SessionStatusLine({
  route, panels, place, workspace, focusComposer,
}: Pick<SessionStatusLineProps, "route" | "panels" | "place" | "workspace" | "focusComposer">) {
  const { t: msg } = useTranslation("ui");
  return (
    // The deck supplies 4px above; the focused input ring occupies 3px below.
    <StatusLine ref={fitRow} data-session-status-line="" data-fit-row="" density="compact" className="mt-0.5 mb-2.25">
      <StatusLineGroup aria-label={msg("common.workspace")}>
        <WorkspacePicker onDone={route.isSubAgentRoute ? undefined : focusComposer} />
        <WorkPlace place={place} workspace={workspace} panels={panels} focusComposer={focusComposer} />
      </StatusLineGroup>
    </StatusLine>
  );
}

export function SessionRunSettings({
  route, preferences, profile, display,
}: Pick<SessionStatusLineProps, "route" | "preferences" | "profile" | "display">) {
  const { t: msg } = useTranslation("ui");
  const { routeSessionId, isSubAgentRoute, sessionState } = route;
  return (
    <StatusLine ref={fitRow} data-fit-row="" density="compact" className="flex-1">
      <StatusLineGroup aria-label={msg("session.runSettings")}>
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
      <div className="ml-auto flex">
        <RunHistory
          key={isSubAgentRoute ? "sub-agent" : routeSessionId}
          sessionId={isSubAgentRoute ? null : routeSessionId ?? null}
          compactThreshold={sessionState?.runtime?.compact_threshold ?? null}
          usage={display.displayedUsage}
        />
      </div>
    </StatusLine>
  );
}
